import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import av
from PIL import Image

from camlink import lan
from camlink.picture import orient


class Orientation(unittest.TestCase):
    def setUp(self):
        self.image = Image.new("RGB", (1280, 720), "red")
        self.image.paste("blue", (640, 0, 1280, 720))
        self.frame = av.VideoFrame.from_image(self.image)

    def test_pocket_portrait_with_fixed_landscape_stream(self):
        image, shape = orient(self.frame, {}, True)
        self.assertEqual((shape, image.size), ("Portrait", (1280, 720)))
        self.assertEqual(image.getpixel((0, 0)), (0, 0, 0))
        self.assertEqual(image.getpixel((640, 100)), (255, 0, 0))
        self.assertEqual(image.getpixel((640, 600)), (0, 0, 255))

    def test_upright_portrait_never_rotates_twice(self):
        frame = av.VideoFrame.from_image(self.image.transpose(Image.Transpose.ROTATE_270))
        self.assertEqual(orient(frame, {}, True)[1], "Portrait")
        self.assertEqual(orient(frame, {"mode": "landscape"}, True)[1], "Landscape")

    def test_metadata_and_manual_override(self):
        frame = SimpleNamespace(rotation=90, to_image=lambda: self.image)
        image, shape = orient(frame, {}, True)
        self.assertEqual(shape, "Portrait")
        self.assertEqual(image.getpixel((640, 100)), (0, 0, 255))
        image, shape = orient(frame, {"mode": "landscape", "mirror": True}, True)
        self.assertEqual(shape, "Landscape")
        self.assertEqual(image.getpixel((0, 0)), (0, 0, 255))

    def test_manual_turns(self):
        self.assertEqual(orient(self.frame, {"turns": -1}, None)[1], "Portrait")
        self.assertEqual(orient(self.frame, {"turns": 4}, None)[1], "Landscape")


class Network(unittest.IsolatedAsyncioTestCase):
    @patch.object(lan, "interfaces", return_value={"192.168.1.20": 16})
    def test_local_and_bounded(self, _):
        hosts = lan.candidates("192.168.1.20", "", "192.168.1.42", {"192.168.1.33"})
        self.assertEqual(hosts[0], "192.168.1.42")
        self.assertNotIn("192.168.1.20", hosts)
        self.assertNotIn("192.168.1.33", hosts)
        self.assertEqual(len(hosts), 252)
        self.assertEqual(lan.candidates("192.168.1.20", "192.168.2.44", "", set()), ["192.168.2.44"])
        for invalid in ["127.0.0.1", "1.1.1.1", "192.168.1.20", "bad"]:
            with self.assertRaises(ValueError):
                lan.candidates("192.168.1.20", invalid, "", set())

    async def test_check_identity_before_stream(self):
        with patch.object(lan, "reachable", AsyncMock(side_effect=[False, True, True])), \
             patch.object(lan, "matches", AsyncMock(side_effect=[False, True])) as check:
            self.assertEqual(await lan.discover(["a", "b", "c"], "Osmo", "pocket"), "c")
            self.assertEqual(check.await_count, 2)

    async def test_reconnect_and_release_bluetooth(self):
        link = Mock(ssid="Pocket", advert={"model_id": 0x20}, connect=AsyncMock(),
                    close=AsyncMock(), join_network=AsyncMock(return_value=False))
        link.disconnected.is_set.return_value = False
        options = dict(address="ABC", interface="192.168.1.2", host="", ssid="home", password="example")
        remember = Mock()
        with patch.object(lan.ble, "BleLink", return_value=link), \
             patch.object(lan, "CameraRegistry", return_value=Mock(station_hosts=lambda _: set())), \
             patch.object(lan, "interfaces", return_value={"192.168.1.2": 24}), \
             patch.object(lan, "discover", AsyncMock(return_value="192.168.1.8")), \
             patch.object(lan, "stream", AsyncMock(side_effect=[None, asyncio.CancelledError])) as stream, \
             patch.object(lan.asyncio, "sleep", AsyncMock()):
            with self.assertRaises(asyncio.CancelledError):
                await lan.connect(options, Mock(), Mock(), Mock(), remember)
            link.close.assert_awaited_once()
            remember.assert_called_once_with("192.168.1.8")
            self.assertEqual(stream.await_count, 2)
            self.assertEqual(stream.await_args.args[:2], ("192.168.1.8", "pocket"))


class VideoOutput(unittest.TestCase):
    def test_preview_and_camera_share_oriented_canvas(self):
        import base64
        import io
        import json
        import struct
        import engine

        wire = io.BytesIO()
        output = engine.Output()
        output.picture = {"mode": "portrait"}
        output.virtual = True
        with patch.object(engine, "PROTOCOL", wire):
            output.frame(av.VideoFrame.from_image(Image.new("RGB", (1280, 720), "red")), 0)
        wire.seek(0)

        def read():
            size, = struct.unpack("<I", wire.read(4))
            return wire.read(size)

        camera = read()
        self.assertEqual(len(camera), 1280 * 720 * 4)
        self.assertEqual(camera[:4], bytes([0, 0, 0, 255]))
        self.assertEqual(camera[640 * 4:641 * 4], bytes([0, 0, 255, 255]))
        preview = json.loads(read())
        self.assertEqual(preview["shape"], "Portrait")
        image = Image.open(io.BytesIO(base64.b64decode(preview["preview"])))
        self.assertLess(image.getpixel((0, 0))[0], 10)
        self.assertGreater(image.getpixel((400, 225))[0], 240)

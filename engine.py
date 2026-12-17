"""OsmoCam desktop sidecar. Private stdin commands and length-prefixed stdout events."""
import asyncio
import base64
import contextlib
import io
import json
import struct
import sys
import threading
import time

import keyring

from camlink import ble, lan, wifi
from camlink.picture import orient
from camlink.util import data_dir
from camlink.video import VideoDecoder

PROTOCOL = sys.stdout.buffer
WRITE_LOCK = threading.Lock()
SERVICE = "dev.gildot.osmocam"


def packet(body):
    with WRITE_LOCK:
        PROTOCOL.write(struct.pack("<I", len(body)))
        PROTOCOL.write(body)
        PROTOCOL.flush()


def event(**fields):
    packet(json.dumps(fields).encode())


def status(message):
    event(status=message)


class Output:
    def __init__(self):
        self.picture = {}
        self.portrait = None
        self.virtual = False
        self.lock = threading.Lock()
        self.next_preview = 0

    def frame(self, frame, _timestamp):
        now = time.monotonic()
        if not self.virtual and now < self.next_preview:
            return
        image, shape = orient(frame, self.picture, self.portrait)
        with self.lock:
            if self.virtual:
                packet(image.convert("RGBA").tobytes("raw", "BGRA"))
        if now >= self.next_preview:
            self.next_preview = now + .1
            image.thumbnail((800, 450))
            jpeg = io.BytesIO()
            image.save(jpeg, "JPEG", quality=80)
            event(preview=base64.b64encode(jpeg.getvalue()).decode(), shape=shape)


async def main():
    output = Output()
    path = data_dir() / "desktop.json"
    try:
        prefs = json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        prefs = {}
    address = None
    active = None

    def save():
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(prefs))
        temp.replace(path)

    async def run(cmd):
        stop = threading.Event()
        decoder = VideoDecoder(output.frame, stop)
        try:
            if cmd["action"] == "scan":
                status("Looking for nearby cameras")
                cameras = await ble.scan(5)
                event(cameras=[c for c in cameras.values() if not c["unsupported"]])
                status("Select a camera" if cameras else "No camera found · Check Bluetooth and camera power")
                return
            entry = prefs.setdefault(address, {})
            if not cmd["password"] and cmd["remember"]:
                cmd["password"] = keyring.get_password(SERVICE, cmd["ssid"]) or ""
            cmd["cached"] = entry.get("host")
            cmd["excluded"] = {p["host"] for key, p in prefs.items()
                               if key != address and p.get("ssid") == cmd["ssid"] and p.get("host")}

            def remember(host):
                entry.update(host=host, ssid=cmd["ssid"], remember=cmd["remember"])
                if cmd["remember"]:
                    try:
                        keyring.set_password(SERVICE, cmd["ssid"], cmd["password"])
                    except keyring.errors.KeyringError:
                        entry["remember"] = False
                        event(warning="Could not save Wi-Fi password in Keychain.")
                save()

            decoder.start()
            await lan.connect(cmd, decoder, output, status, remember)
        except Exception as e:
            event(error=str(e) or type(e).__name__)
        finally:
            stop.set()
            if decoder.is_alive():
                await asyncio.to_thread(decoder.join)
            cmd.pop("password", None)
            event(busy=False)

    commands = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def read():
        for line in sys.stdin.buffer.raw:
            loop.call_soon_threadsafe(commands.put_nowait, json.loads(line))
        loop.call_soon_threadsafe(commands.put_nowait, {"action": "quit"})

    threading.Thread(target=read, daemon=True).start()
    while True:
        cmd = await commands.get()
        action = cmd["action"]
        if action == "refresh":
            event(interfaces=list(lan.interfaces()))
        elif action == "init":
            event(interfaces=list(lan.interfaces()))
            try:
                ssid = await asyncio.wait_for(asyncio.to_thread(wifi.current_network), 3)
                if ssid:
                    event(ssid=ssid)
            except TimeoutError:
                pass
        elif action in ("stop", "quit"):
            if active and not active.done():
                active.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await active
            if action == "quit":
                return
            status("Disconnected")
        elif action == "picture":
            output.picture = cmd["picture"]
            if address:
                prefs.setdefault(address, {})["picture"] = output.picture
                save()
        elif action == "virtual":
            with output.lock:
                output.virtual = cmd["enabled"]
                event(virtual=output.virtual)
        elif (not active or active.done()) and action in ("scan", "connect"):
            if action == "connect":
                address = cmd["address"]
            event(busy=True)
            active = asyncio.create_task(run(cmd))
        elif action == "select":
            address = cmd["address"]
            entry = prefs.get(address, {})
            output.picture = entry.get("picture", {})
            event(selected=entry)


if __name__ == "__main__":
    if sys.platform == "darwin":
        from keyring.backends.macOS import Keyring
        keyring.set_keyring(Keyring())
    with contextlib.redirect_stdout(sys.stderr):
        asyncio.run(main())

"""Bluetooth provisioning and verified local-network live view. Never changes host Wi-Fi."""
import asyncio
import contextlib
import ipaddress
import time

import ifaddr

from . import ble, datalink, models
from .protocol import ADDR_WIFI, POKE_PORT
from .registry import CameraRegistry


def interfaces():
    return {ip.ip: ip.network_prefix for adapter in ifaddr.get_adapters()
            for ip in adapter.ips if ip.is_IPv4 and local(ip.ip)
            and not adapter.name.startswith(("utun", "awdl", "llw", "bridge", "docker"))}


def local(host):
    ip = ipaddress.IPv4Address(host)
    return ip.is_private and not (ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_unspecified)


def candidates(address, manual, cached, excluded):
    prefix = interfaces().get(address)
    if prefix is None:
        raise ValueError("Choose an active local IPv4 interface.")
    network = ipaddress.IPv4Network((address, prefix), strict=False)
    if manual:
        ip = ipaddress.IPv4Address(manual)
        if (not local(manual) or ip not in network or manual in excluded | {address}
                or ip in (network.network_address, network.broadcast_address)):
            raise ValueError("Choose an unused camera address on the selected local network.")
        return [manual]
    # Bound discovery even on large networks. Other parts of the LAN require an explicit IP.
    block = ipaddress.IPv4Network((address, max(prefix, 24)), strict=False)
    hosts = [str(ip) for ip in block.hosts() if str(ip) not in excluded | {address}]
    if cached in hosts:
        hosts.remove(cached)
        hosts.insert(0, cached)
    return hosts


async def reachable(host):
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(host, POKE_PORT), .45)
        writer.close()
        await writer.wait_closed()
        return True
    except (TimeoutError, OSError):
        return False


@contextlib.asynccontextmanager
async def running(session):
    task = asyncio.create_task(asyncio.to_thread(session.run))
    try:
        yield task
    finally:
        session.stop()
        with contextlib.suppress(OSError, RuntimeError):
            await task


async def matches(host, ssid, mode):
    loop = asyncio.get_running_loop()
    answer = loop.create_future()

    def received(message):
        data = message.payload
        if (message.is_reply and message.sender == ADDR_WIFI and message.command == (7, 7)
                and len(data) >= 2 and data[0] == 0 and 0 < data[1] <= len(data) - 2):
            name = data[2:2 + data[1]].decode("ascii", "replace")
            loop.call_soon_threadsafe(lambda: answer.done() or answer.set_result(name))

    await asyncio.to_thread(datalink.poke, host)
    session = datalink.Datalink(host=host, on_message=received, start_live_view=False, liveview=mode)
    async with running(session) as task:
        if not await asyncio.to_thread(session.ready.wait, 5) or task.done():
            return False
        session.send(7, 7, receiver=ADDR_WIFI)
        try:
            return await asyncio.wait_for(answer, 2) == ssid
        except TimeoutError:
            return False


async def discover(hosts, ssid, mode):
    for offset in range(0, len(hosts), 24):
        group = hosts[offset:offset + 24]
        for host, open_port in zip(group, await asyncio.gather(*map(reachable, group))):
            if open_port and await matches(host, ssid, mode):
                return host
    return None


async def stream(host, mode, decoder, output, status):
    await asyncio.to_thread(datalink.poke, host)
    decoder.reset()
    output.portrait = None

    def received(message):
        if (mode == "pocket" and message.is_reply and message.command == (2, 0x19)
                and message.payload[:1] == b"\x00" and len(message.payload) >= 2):
            output.portrait = message.payload[1] in (0x42, 0x43, 0x6C)

    session = datalink.Datalink(host=host, liveview=mode, on_video=decoder.feed, on_message=received)
    start = time.monotonic()
    frames = decoder.frames
    last = start
    async with running(session) as task:
        while not task.done():
            await asyncio.sleep(1)
            if session.ready.is_set() and mode == "pocket":
                session.send(2, 0x19)
            now = time.monotonic()
            if decoder.frames != frames:
                if last == start:
                    status("Streaming · " + host)
                frames, last = decoder.frames, now
            if now - last > (12 if last == start else 4):
                break


async def connect(options, decoder, output, status, remember):
    registry = CameraRegistry()
    address = options["address"]
    excluded = registry.station_hosts(address) | options.get("excluded", set())
    cached = options.get("cached")
    connected = False
    while True:
        link = ble.BleLink()
        try:
            status("Pairing · Approve OSMO on the camera")
            await link.connect(address)
            mode = models.liveview_mode((link.advert or {}).get("model_id"))
            hosts = candidates(options["interface"], options["host"], cached, excluded)
            await link.join_network(options["ssid"], options["password"], status)
            misses = 0
            while misses < 3:
                status("Finding the camera on your network")
                host = await discover(hosts, link.ssid, mode)
                if not host:
                    if connected and link.disconnected.is_set():
                        break
                    misses += 1
                    await asyncio.sleep(2)
                    continue
                cached = host
                hosts.remove(host)
                hosts.insert(0, host)
                if not connected or options.get("cached") != host:
                    remember(host)
                    options["cached"] = host
                connected = True
                misses = 0
                status("Starting live view")
                await stream(host, mode, decoder, output, status)
                status("Video interrupted · Reconnecting")
                await asyncio.sleep(2)
            if not connected:
                raise RuntimeError("Camera not found. Check Local Network permission, client isolation and camera IP.")
        except (ble.JoinRefused, ValueError):
            raise
        except Exception:
            if not connected:
                raise
        finally:
            with contextlib.suppress(Exception):
                await link.close()
        status("Reconnecting over Bluetooth")
        await asyncio.sleep(4)

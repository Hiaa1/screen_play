#!/usr/bin/env python3
"""
7.5" 800x480 3-color (Black/White/Red) BLOZI TLSR8359 + UC8179 e-paper BLE driver.

Provides the pure hardware writer interface (no app/business logic):
  - Device discovery & live battery telemetry (`scan_devices`, `read_battery`)
  - Multi-screen targeting by hardware MAC (`A4:C1:38:XX:XX:XX`), short MAC, BLE name, or OS UUID
  - 3-color BWR quantization & PackBits RLE framing (`quantize_bwr`, `chunk_rle_packets`)
  - BLE v2 image streaming (`push_planes`, `push_image`)
"""

from __future__ import annotations

import asyncio
import os
import struct
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, List, Optional, Sequence, Tuple, Union

from PIL import Image, ImageDraw, ImageFont, ImageOps

EPD_WIDTH = 800
EPD_HEIGHT = 480
PLANE_BYTES = (EPD_WIDTH // 8) * EPD_HEIGHT  # 48,000 bytes per plane

WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
RED = (210, 30, 30)

EPD_CHAR_UUID = "4b646063-6264-f3a7-8941-e65356ea82fe"
ENV_SVC_UUID = "0000181a-0000-1000-8000-00805f9b34fb"
BAT_LEVEL_CHAR_UUID = "00002a19-0000-1000-8000-00805f9b34fb"

CMD_BEGIN_FRAME = 0x30
CMD_WRITE_RLE = 0x31
CMD_SWITCH_RED = 0x32
CMD_COMMIT_REFRESH = 0x33
CMD_ABORT = 0x34
CMD_WRITE_RAW = 0x35


@dataclass(frozen=True)
class EpdDeviceInfo:
    """Discovered 7.5" BLE e-paper device metadata."""

    name: str
    address: str
    mac: str = ""
    rssi: Optional[int] = None
    battery_pct: Optional[int] = None
    battery_mv: Optional[int] = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def label(self) -> str:
        parts = [self.name or "(unnamed)"]
        if self.mac:
            parts.append(f"MAC={self.mac}")
        parts.append(f"addr={self.address}")
        if self.battery_pct is not None and self.battery_mv is not None:
            parts.append(f"bat={self.battery_pct}% ({self.battery_mv}mV)")
        return " | ".join(parts)


@dataclass(frozen=True)
class PushResult:
    """Result summary returned after a successful BLE image push."""

    device: EpdDeviceInfo
    bw_wire_bytes: int
    red_wire_bytes: int
    bw_packets: int
    red_packets: int
    transfer_seconds: float
    total_seconds: float
    status_bw: int
    status_red: int
    status_err: int
    protocol_version: int


def normalize_hex_id(value: str) -> str:
    """Strip common separators (: - _) and uppercase for MAC / short-ID matching."""
    return "".join(ch for ch in value.strip().upper() if ch in "0123456789ABCDEF")


def parse_181a_telemetry(raw: bytes) -> Tuple[str, Optional[int], Optional[int]]:
    """Parse ATC 181A advertisement service data: MAC[6], temp[2], humi[1], bat_pct[1], bat_mv[2]."""
    if not raw or len(raw) < 6:
        return "", None, None
    mac = ":".join(f"{b:02X}" for b in raw[:6])
    if len(raw) >= 12:
        bat_pct = int(raw[9])
        bat_mv = int(struct.unpack(">H", raw[10:12])[0])
        return mac, bat_pct, bat_mv
    return mac, None, None


def is_supported_epd_adv(name: str, service_data: dict[str, bytes]) -> bool:
    """Identify BLOZI 7.5" ATC_Paper firmware by BLE name or 181A OUI (A4:C1:38)."""
    if name.startswith("B75_") or name == "ESL":
        return True
    raw = service_data.get(ENV_SVC_UUID)
    if raw and len(raw) >= 6 and raw[:3] == b"\xa4\xc1\x38":
        return True
    return False


def matches_target(info: EpdDeviceInfo, target: str) -> bool:
    """Match a device by OS BLE address/UUID, BLE name, full MAC, or last-6 MAC hex."""
    needle = target.strip()
    if not needle:
        return True
    lower = needle.lower()
    if info.address.lower() == lower or (info.name and info.name.lower() == lower):
        return True
    if info.mac:
        if info.mac.lower() == lower:
            return True
        mac_hex = normalize_hex_id(info.mac)
        target_hex = normalize_hex_id(needle)
        if target_hex and (target_hex == mac_hex or (len(target_hex) == 6 and mac_hex.endswith(target_hex))):
            return True
    return False


def select_device(devices: Sequence[EpdDeviceInfo], target: Optional[str]) -> EpdDeviceInfo:
    """Pick the intended device safely; refuses ambiguity when multiple screens are present."""
    if not devices:
        raise RuntimeError(
            "未扫描到 7.5 寸墨水屏（B75_* / 181A）。请确认屏幕已装电池并靠近本机蓝牙。"
        )
    if target and target.strip():
        matched = [d for d in devices if matches_target(d, target)]
        if len(matched) == 1:
            return matched[0]
        if len(matched) > 1:
            listing = "\n  - ".join(d.label() for d in matched)
            raise RuntimeError(
                f"目标 '{target}' 匹配到多块屏幕，请改用完整 MAC 或地址：\n  - {listing}"
            )
        listing = "\n  - ".join(d.label() for d in devices)
        raise RuntimeError(
            f"未找到匹配 '{target}' 的屏幕。当前附近扫描到的屏幕：\n  - {listing}"
        )

    if len(devices) == 1:
        return devices[0]

    listing = "\n  - ".join(d.label() for d in devices)
    raise RuntimeError(
        "附近同时检测到多块墨水屏，为避免误刷别人或另一块屏幕，请通过 --address（或 ASSISTANT_EINK_ADDRESS）指定 MAC / UUID：\n"
        f"  - {listing}"
    )


def quantize_bwr(img: Image.Image, dither: bool = False) -> Tuple[bytes, bytes]:
    """Convert an 800x480 RGB image into (bw_plane, red_plane) for UC8179.

    UC8179 bit mapping (MSB-first):
      - White: BW=1, RED=0
      - Black: BW=0, RED=0
      - Red:   BW=1, RED=1
    """
    rgb = img.convert("RGB")
    if rgb.size != (EPD_WIDTH, EPD_HEIGHT):
        raise ValueError(f"Expected {EPD_WIDTH}x{EPD_HEIGHT}, got {rgb.size}")

    pal_img = Image.new("P", (1, 1))
    palette = [255, 255, 255, 0, 0, 0, 210, 30, 30] + [0] * (256 * 3 - 9)
    pal_img.putpalette(palette)

    if dither:
        indexed = rgb.quantize(palette=pal_img, dither=Image.Dither.FLOYDSTEINBERG)
        pixels = indexed.tobytes()
    else:
        raw = rgb.tobytes()
        out = bytearray(EPD_WIDTH * EPD_HEIGHT)
        for idx in range(EPD_WIDTH * EPD_HEIGHT):
            r = raw[idx * 3]
            g = raw[idx * 3 + 1]
            b = raw[idx * 3 + 2]
            if r >= 130 and (r - g) >= 55 and (r - b) >= 55:
                out[idx] = 2  # Red
            elif (r * 299 + g * 587 + b * 114) < 140_000:
                out[idx] = 1  # Black
            else:
                out[idx] = 0  # White
        pixels = bytes(out)

    bw = bytearray(PLANE_BYTES)
    red = bytearray(PLANE_BYTES)
    for byte_idx in range(PLANE_BYTES):
        base = byte_idx * 8
        bw_b = 0
        red_b = 0
        for bit in range(8):
            c = pixels[base + bit]
            mask = 0x80 >> bit
            if c == 0:  # White
                bw_b |= mask
            elif c == 1:  # Black
                pass
            else:  # Red
                bw_b |= mask
                red_b |= mask
        bw[byte_idx] = bw_b
        red[byte_idx] = red_b
    return bytes(bw), bytes(red)


def planes_to_preview(bw_plane: bytes, red_plane: bytes) -> Image.Image:
    """Reconstruct an exact 3-color RGB preview PNG from UC8179 (bw_plane, red_plane)."""
    if len(bw_plane) != PLANE_BYTES or len(red_plane) != PLANE_BYTES:
        raise ValueError(
            f"Expected {PLANE_BYTES}-byte planes, got bw={len(bw_plane)}, red={len(red_plane)}"
        )
    prev = Image.new("RGB", (EPD_WIDTH, EPD_HEIGHT), WHITE)
    px = prev.load()
    row_bytes = EPD_WIDTH // 8
    for y in range(EPD_HEIGHT):
        row_off = y * row_bytes
        for xb in range(row_bytes):
            b_val = bw_plane[row_off + xb]
            r_val = red_plane[row_off + xb]
            x0 = xb * 8
            for bit in range(8):
                m = 0x80 >> bit
                if r_val & m:
                    px[x0 + bit, y] = RED
                elif not (b_val & m):
                    px[x0 + bit, y] = BLACK
    return prev


def packbits_encode_tokens(data: bytes) -> List[Tuple[bytes, int]]:
    """Encode bytes into PackBits RLE tokens matching firmware/src/epd_ble_service.c:
      - hdr in 0..127   -> literal run of (hdr + 1) bytes
      - hdr in 128..255 -> repeat next byte (257 - hdr) times (2..129)
    """
    tokens: List[Tuple[bytes, int]] = []
    n = len(data)
    i = 0
    while i < n:
        run_len = 1
        while i + run_len < n and data[i + run_len] == data[i] and run_len < 129:
            run_len += 1
        if run_len >= 3:
            hdr = 257 - run_len
            tokens.append((bytes([hdr, data[i]]), run_len))
            i += run_len
        else:
            lit_start = i
            lit_len = 0
            while i < n and lit_len < 128:
                if i + 2 < n and data[i] == data[i + 1] == data[i + 2]:
                    break
                i += 1
                lit_len += 1
            if lit_len == 0:
                lit_len = 1
                i += 1
            tokens.append((bytes([lit_len - 1]) + data[lit_start : lit_start + lit_len], lit_len))
    return tokens


def packbits_decode(encoded: bytes) -> bytes:
    """Decode PackBits RLE payload (inverse of packbits_encode_tokens / firmware decoder)."""
    out = bytearray()
    i = 0
    n = len(encoded)
    while i < n:
        hdr = encoded[i]
        i += 1
        if hdr <= 127:
            count = hdr + 1
            if i + count > n:
                raise ValueError("Truncated PackBits literal run")
            out.extend(encoded[i : i + count])
            i += count
        else:
            count = 257 - hdr
            if i >= n:
                raise ValueError("Truncated PackBits repeat run")
            out.extend(bytes([encoded[i]]) * count)
            i += 1
    return bytes(out)


def chunk_rle_packets(
    data: bytes, max_payload: int = 180, max_decoded_per_pkt: int = 2048
) -> List[bytes]:
    """Pack RLE tokens into BLE CMD_WRITE_RLE packets bounded in both wire & decoded size."""
    tokens = packbits_encode_tokens(data)
    packets: List[bytes] = []
    cur = bytearray([CMD_WRITE_RLE])
    cur_dec = 0
    for tok, dec_len in tokens:
        if len(cur) > 1 and (
            len(cur) + len(tok) > max_payload or cur_dec + dec_len > max_decoded_per_pkt
        ):
            packets.append(bytes(cur))
            cur = bytearray([CMD_WRITE_RLE])
            cur_dec = 0
        cur.extend(tok)
        cur_dec += dec_len
    if len(cur) > 1:
        packets.append(bytes(cur))
    return packets


def load_cjk_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = [
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc" if bold else "/System/Library/Fonts/STHeiti Light.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
        if bold
        else "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/System/Library/Fonts/Helvetica.ttc",
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def build_demo_image(label: str = "") -> Image.Image:
    """Build a crisp 800x480 landscape BWR test card to verify orientation & 3-color quality."""
    img = Image.new("RGB", (EPD_WIDTH, EPD_HEIGHT), WHITE)
    draw = ImageDraw.Draw(img)

    draw.rectangle([12, 12, EPD_WIDTH - 13, EPD_HEIGHT - 13], outline=BLACK, width=3)

    f_title = load_cjk_font(42, bold=True)
    f_big = load_cjk_font(120, bold=True)
    f_sub = load_cjk_font(28, bold=False)
    f_small = load_cjk_font(22, bold=False)

    draw.text((40, 32), '7.5" E-Ink Wireless Push OK', fill=BLACK, font=f_title)
    draw.rounded_rectangle([620, 32, 760, 84], radius=10, fill=RED)
    draw.text((646, 42), "BLE v2", fill=WHITE, font=f_sub)
    draw.line([(36, 102), (EPD_WIDTH - 36, 102)], fill=BLACK, width=2)

    now = time.localtime()
    draw.text((44, 130), f"{now.tm_mon:02d}/{now.tm_mday:02d}", fill=RED, font=f_big)
    weekdays = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
    draw.text(
        (50, 285),
        f"{now.tm_year}年{now.tm_mon}月{now.tm_mday}日  {weekdays[now.tm_wday]}",
        fill=BLACK,
        font=f_sub,
    )
    draw.text(
        (50, 340),
        "方向确认：本行文字正向水平 = 横屏方向正确",
        fill=BLACK,
        font=f_small,
    )
    draw.text(
        (50, 380),
        "如果上下颠倒，推图时加 --rotate 180 即可",
        fill=RED,
        font=f_small,
    )

    draw.line([(470, 120), (470, 440)], fill=BLACK, width=2)
    draw.text((500, 135), "硬件参数", fill=RED, font=f_sub)
    specs = [
        "MCU: TLSR8359 (BLE)",
        "EPD: UC8179 800x480",
        "色彩: 黑 / 白 / 红",
        "传输: PackBits RLE",
        f"标识: {label}" if label else "协议: v2 (48KB x 2)",
    ]
    y = 185
    for line in specs:
        draw.text((500, y), line, fill=BLACK, font=f_small)
        y += 42

    draw.text((40, 430), "TL: (0,0) ->", fill=BLACK, font=f_small)
    draw.text((610, 430), "BR: (800,480)", fill=RED, font=f_small)
    return img


def prepare_image(
    source: Union[str, Path, Image.Image],
    *,
    rotate: int = 0,
    fit: str = "contain",
) -> Image.Image:
    """Load/resize/rotate an image to exact 800x480 RGB."""
    if isinstance(source, Image.Image):
        img = source.convert("RGB")
    else:
        img = Image.open(source).convert("RGB")

    if img.size != (EPD_WIDTH, EPD_HEIGHT):
        if fit == "cover":
            img = ImageOps.fit(img, (EPD_WIDTH, EPD_HEIGHT), method=Image.Resampling.LANCZOS)
        elif fit == "stretch":
            img = img.resize((EPD_WIDTH, EPD_HEIGHT), resample=Image.Resampling.LANCZOS)
        else:  # contain
            img = ImageOps.pad(
                img, (EPD_WIDTH, EPD_HEIGHT), method=Image.Resampling.LANCZOS, color=WHITE
            )

    if rotate:
        img = img.rotate(rotate, expand=False)
    return img


def merge_device_info(prev: Optional[EpdDeviceInfo], new: EpdDeviceInfo) -> EpdDeviceInfo:
    """Merge multiple BLE advertisement / scan-response packets for the same OS address."""
    if prev is None:
        return new
    return EpdDeviceInfo(
        name=new.name or prev.name,
        address=new.address or prev.address,
        mac=new.mac or prev.mac,
        rssi=new.rssi if new.rssi is not None else prev.rssi,
        battery_pct=new.battery_pct if new.battery_pct is not None else prev.battery_pct,
        battery_mv=new.battery_mv if new.battery_mv is not None else prev.battery_mv,
    )


async def _scan_raw(timeout: float = 6.0) -> List[Tuple[EpdDeviceInfo, Any]]:
    """Scan for nearby 7.5" EPD screens, merging split adv / scan-response packets."""
    from bleak import BleakScanner

    seen: dict[str, Tuple[EpdDeviceInfo, Any]] = {}

    def on_detect(dev, ad) -> None:
        name = dev.name or ad.local_name or ""
        sd = ad.service_data or {}
        if not is_supported_epd_adv(name, sd):
            return
        raw = sd.get(ENV_SVC_UUID) or b""
        mac, bat_pct, bat_mv = parse_181a_telemetry(raw)
        incoming = EpdDeviceInfo(
            name=name,
            address=dev.address,
            mac=mac,
            rssi=getattr(ad, "rssi", None),
            battery_pct=bat_pct,
            battery_mv=bat_mv,
        )
        prev = seen[dev.address][0] if dev.address in seen else None
        seen[dev.address] = (merge_device_info(prev, incoming), dev)

    async with BleakScanner(detection_callback=on_detect):
        await asyncio.sleep(timeout)

    results = list(seen.values())
    results.sort(key=lambda item: (item[0].mac or item[0].address))
    return results


async def find_target_device(
    address: Optional[str] = None,
    *,
    timeout: float = 12.0,
    require_telemetry: bool = True,
) -> Tuple[EpdDeviceInfo, Any]:
    """Scan once with packet merging and early exit once the target screen is ready.

    - When `address` is given: returns as soon as the matching screen has been observed
      (and carries 181A battery telemetry when `require_telemetry=True`), typically 0.5-2.5s,
      while tolerating up to `timeout` seconds for deep-sleep adv delays.
    - When `address` is omitted: waits at least `min(timeout, 4.0)s` so nearby duplicate
      screens are still detected and rejected safely by `select_device()`.
    """
    from bleak import BleakScanner

    target = (address or "").strip()
    seen: dict[str, Tuple[EpdDeviceInfo, Any]] = {}
    ready = asyncio.Event()
    t0 = time.monotonic()
    min_open_scan = 0.0 if target else min(timeout, 4.0)

    def _is_ready() -> bool:
        if target:
            for info, _ in seen.values():
                if matches_target(info, target) and (
                    not require_telemetry or info.battery_pct is not None
                ):
                    return True
            return False
        if not seen or (time.monotonic() - t0) < min_open_scan:
            return False
        if len(seen) > 1:
            return True
        only_info = next(iter(seen.values()))[0]
        return (not require_telemetry) or (only_info.battery_pct is not None)

    def on_detect(dev, ad) -> None:
        name = dev.name or ad.local_name or ""
        sd = ad.service_data or {}
        if not is_supported_epd_adv(name, sd):
            return
        raw = sd.get(ENV_SVC_UUID) or b""
        mac, bat_pct, bat_mv = parse_181a_telemetry(raw)
        incoming = EpdDeviceInfo(
            name=name,
            address=dev.address,
            mac=mac,
            rssi=getattr(ad, "rssi", None),
            battery_pct=bat_pct,
            battery_mv=bat_mv,
        )
        prev = seen[dev.address][0] if dev.address in seen else None
        seen[dev.address] = (merge_device_info(prev, incoming), dev)
        if _is_ready():
            ready.set()

    async with BleakScanner(detection_callback=on_detect):
        deadline = t0 + timeout
        while not ready.is_set():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            wait_step = min(remaining, 0.5) if not target else remaining
            try:
                await asyncio.wait_for(ready.wait(), timeout=wait_step)
            except asyncio.TimeoutError:
                if _is_ready():
                    break

    pairs = list(seen.values())
    pairs.sort(key=lambda item: (item[0].mac or item[0].address))
    chosen = select_device([info for info, _ in pairs], target or None)
    dev = next(d for info, d in pairs if info.address == chosen.address)
    return chosen, dev


async def read_gatt_battery_pct(dev: Any, timeout: float = 15.0) -> Optional[int]:
    """Fallback: connect and read standard BLE Battery Level (0x2A19) characteristic."""
    from bleak import BleakClient

    try:
        async with BleakClient(dev, timeout=timeout) as client:
            raw = await client.read_gatt_char(BAT_LEVEL_CHAR_UUID)
            if raw:
                return int(raw[0])
    except Exception:
        return None
    return None


async def scan_devices(timeout: float = 6.0) -> List[EpdDeviceInfo]:
    """Scan nearby 7.5" BLOZI e-paper screens and return their metadata & battery."""
    pairs = await _scan_raw(timeout=timeout)
    return [info for info, _ in pairs]


async def read_battery(
    address: Optional[str] = None,
    timeout: float = 12.0,
    *,
    gatt_fallback: bool = True,
) -> Tuple[Optional[int], Optional[int]]:
    """Read live (battery_pct, battery_mv) via 181A advertisement with GATT 0x2A19 fallback."""
    try:
        chosen, dev = await find_target_device(
            address, timeout=timeout, require_telemetry=True
        )
    except RuntimeError:
        return None, None
    if chosen.battery_pct is not None:
        return chosen.battery_pct, chosen.battery_mv
    if gatt_fallback:
        pct = await read_gatt_battery_pct(dev)
        if pct is not None:
            return pct, None
    return None, None


# Backwards-compatible alias for legacy callers
scan_battery_telemetry = read_battery


async def push_planes(
    bw_plane: bytes,
    red_plane: bytes,
    address: Optional[str] = None,
    init_mode: int = 0,
    fast: bool = True,
    wait_done: bool = False,
    timeout: float = 12.0,
    resolved: Optional[Tuple[EpdDeviceInfo, Any]] = None,
) -> PushResult:
    """Stream raw 48,000B BW + 48,000B RED planes to the target 7.5" EPD over BLE v2."""
    from bleak import BleakClient

    if len(bw_plane) != PLANE_BYTES or len(red_plane) != PLANE_BYTES:
        raise ValueError(
            f"Planes must be {PLANE_BYTES} bytes each (got BW={len(bw_plane)}, RED={len(red_plane)})"
        )

    bw_pkts = chunk_rle_packets(bw_plane)
    red_pkts = chunk_rle_packets(red_plane)
    bw_wire = sum(len(p) for p in bw_pkts)
    red_wire = sum(len(p) for p in red_pkts)
    print(
        f"[encode] BW: {PLANE_BYTES}B -> {bw_wire}B ({len(bw_pkts)} pkts) | "
        f"RED: {PLANE_BYTES}B -> {red_wire}B ({len(red_pkts)} pkts)"
    )

    if resolved is not None:
        chosen_info, dev = resolved
    else:
        print('[ble] Scanning for 7.5" EPD...')
        chosen_info, dev = await find_target_device(
            address, timeout=timeout, require_telemetry=False
        )
    print(f"[ble] Target: {chosen_info.label()} -> connecting...")

    t0 = time.monotonic()
    async with BleakClient(dev, timeout=20.0) as client:
        st = await client.read_gatt_char(EPD_CHAR_UUID)
        if len(st) >= 8:
            stream_st, upd_st, bw_c, red_c, err, ver = struct.unpack("<BBHHBB", st[:8])
            print(f"[ble] Status before push: proto=v{ver} stream={stream_st} refreshing={upd_st}")
            if upd_st != 0:
                print("[ble] Display is currently refreshing, waiting until idle...")
                for _ in range(45):
                    await asyncio.sleep(1.0)
                    st = await client.read_gatt_char(EPD_CHAR_UUID)
                    if st[1] == 0:
                        break

        await client.write_gatt_char(
            EPD_CHAR_UUID, bytes([CMD_BEGIN_FRAME, init_mode & 0xFF]), response=True
        )

        t_tx = time.monotonic()
        for idx, pkt in enumerate(bw_pkts):
            use_resp = (not fast) or (idx % 8 == 7) or (idx == len(bw_pkts) - 1)
            await client.write_gatt_char(EPD_CHAR_UUID, pkt, response=use_resp)

        await client.write_gatt_char(EPD_CHAR_UUID, bytes([CMD_SWITCH_RED]), response=True)

        for idx, pkt in enumerate(red_pkts):
            use_resp = (not fast) or (idx % 8 == 7) or (idx == len(red_pkts) - 1)
            await client.write_gatt_char(EPD_CHAR_UUID, pkt, response=use_resp)

        st = await client.read_gatt_char(EPD_CHAR_UUID)
        stream_st, upd_st, bw_c, red_c, err, ver = struct.unpack("<BBHHBB", st[:8])
        tx_sec = time.monotonic() - t_tx
        print(f"[ble] Transfer done in {tx_sec:.2f}s | device counts: BW={bw_c} RED={red_c} err={err}")
        if err != 0 or bw_c != PLANE_BYTES or red_c != PLANE_BYTES:
            await client.write_gatt_char(EPD_CHAR_UUID, bytes([CMD_ABORT]), response=True)
            raise RuntimeError(f"Integrity check failed: BW={bw_c}, RED={red_c}, err={err}")

        await client.write_gatt_char(EPD_CHAR_UUID, bytes([CMD_COMMIT_REFRESH]), response=True)
        total_sec = time.monotonic() - t0
        print(f"[ble] Refresh triggered! (total BLE time: {total_sec:.2f}s)")

        if wait_done:
            print("[ble] Waiting for e-paper refresh to finish (~15-25s)...")
            for _ in range(45):
                await asyncio.sleep(1.0)
                st = await client.read_gatt_char(EPD_CHAR_UUID)
                if st[1] == 0:
                    print("[ble] Refresh complete & panel asleep!")
                    break

    return PushResult(
        device=chosen_info,
        bw_wire_bytes=bw_wire,
        red_wire_bytes=red_wire,
        bw_packets=len(bw_pkts),
        red_packets=len(red_pkts),
        transfer_seconds=tx_sec,
        total_seconds=total_sec,
        status_bw=bw_c,
        status_red=red_c,
        status_err=err,
        protocol_version=ver,
    )


async def push_image(
    source: Union[str, Path, Image.Image],
    *,
    address: Optional[str] = None,
    dither: bool = False,
    fit: str = "contain",
    rotate: int = 0,
    init_mode: int = 0,
    fast: bool = True,
    wait_done: bool = False,
    save_preview: Optional[Union[str, Path]] = None,
    dry_run: bool = False,
    timeout: float = 10.0,
) -> Optional[PushResult]:
    """High-level helper: load/fit/rotate -> quantize 3-color -> optional preview -> BLE push."""
    img = prepare_image(source, rotate=rotate, fit=fit)
    bw, red = quantize_bwr(img, dither=dither)

    if save_preview:
        prev = planes_to_preview(bw, red)
        out_path = Path(save_preview)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        prev.save(out_path)
        print(f"[preview] Saved {out_path}")

    if dry_run:
        return None

    return await push_planes(
        bw,
        red,
        address=address,
        init_mode=init_mode,
        fast=fast,
        wait_done=wait_done,
        timeout=timeout,
    )

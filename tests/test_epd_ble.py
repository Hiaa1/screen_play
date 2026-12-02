from __future__ import annotations

import os
import sys
import unittest

from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "host"))
from epd_ble import (  # noqa: E402
    BLACK,
    CMD_WRITE_RLE,
    EPD_HEIGHT,
    EPD_WIDTH,
    PLANE_BYTES,
    RED,
    WHITE,
    EpdDeviceInfo,
    build_demo_image,
    chunk_rle_packets,
    matches_target,
    merge_device_info,
    packbits_decode,
    packbits_encode_tokens,
    parse_181a_telemetry,
    planes_to_preview,
    prepare_image,
    quantize_bwr,
    select_device,
)


class TestEpdBle(unittest.TestCase):
    def test_packbits_roundtrip_and_chunking(self):
        samples = [
            b"\xff" * 500,
            b"\x00" * 500,
            bytes(range(256)) * 4,
            b"\xaa\xbb\xaa\xbb\x00\x00\x00\x00\xff\x12\x34\x55\x55\x55\x55\x55",
            (b"\xff" * 40 + b"\x00\x55\xaa" + b"\x00" * 17) * 800,
        ]
        for raw in samples:
            tokens = packbits_encode_tokens(raw)
            encoded = b"".join(tok for tok, _ in tokens)
            self.assertEqual(packbits_decode(encoded), raw)

            pkts = chunk_rle_packets(raw, max_payload=180, max_decoded_per_pkt=2048)
            reconstructed = bytearray()
            for pkt in pkts:
                self.assertEqual(pkt[0], CMD_WRITE_RLE)
                self.assertLessEqual(len(pkt), 180)
                dec = packbits_decode(pkt[1:])
                self.assertLessEqual(len(dec), 2048)
                reconstructed.extend(dec)
            self.assertEqual(bytes(reconstructed), raw)

    def test_quantize_bwr_and_preview_exact_three_colors(self):
        img = Image.new("RGB", (EPD_WIDTH, EPD_HEIGHT), WHITE)
        px = img.load()
        for y in range(20):
            for x in range(20):
                px[x, y] = BLACK
                px[x + 40, y] = RED

        bw, red = quantize_bwr(img, dither=False)
        self.assertEqual(len(bw), PLANE_BYTES)
        self.assertEqual(len(red), PLANE_BYTES)

        prev = planes_to_preview(bw, red)
        self.assertEqual(prev.size, (EPD_WIDTH, EPD_HEIGHT))
        self.assertEqual(prev.getpixel((5, 5)), BLACK)
        self.assertEqual(prev.getpixel((45, 5)), RED)
        self.assertEqual(prev.getpixel((200, 200)), WHITE)
        colors = {rgb for _, rgb in prev.getcolors()}
        self.assertTrue(colors.issubset({WHITE, BLACK, RED}))

    def test_parse_181a_telemetry(self):
        # MAC A4:C1:38:11:22:33, temp=23.5C (0x00EB), humi=50 (0x32), bat=85% (0x55), mv=2966 (0x0B96)
        raw = bytes([0xA4, 0xC1, 0x38, 0x11, 0x22, 0x33, 0x00, 0xEB, 0x32, 0x55, 0x0B, 0x96, 0x01])
        mac, pct, mv = parse_181a_telemetry(raw)
        self.assertEqual(mac, "A4:C1:38:11:22:33")
        self.assertEqual(pct, 85)
        self.assertEqual(mv, 2966)

    def test_multi_device_targeting_and_safety(self):
        d1 = EpdDeviceInfo(
            name="B75_112233",
            address="00000000-1111-2222-3333-444444444444",
            mac="A4:C1:38:11:22:33",
            battery_pct=85,
            battery_mv=2966,
        )
        d2 = EpdDeviceInfo(
            name="B75_AABBCC",
            address="11111111-2222-3333-4444-555555555555",
            mac="A4:C1:38:AA:BB:CC",
            battery_pct=92,
            battery_mv=3010,
        )

        # Single device auto-select works without target
        self.assertEqual(select_device([d1], None), d1)

        # Multiple devices WITHOUT target MUST raise to avoid overwriting wrong screen
        with self.assertRaises(RuntimeError) as ctx:
            select_device([d1, d2], None)
        self.assertIn("A4:C1:38:11:22:33", str(ctx.exception))
        self.assertIn("A4:C1:38:AA:BB:CC", str(ctx.exception))

        # Targeting by full MAC, colonless MAC, last-6 hex, BLE name, or OS UUID all select accurately
        for selector in (
            "A4:C1:38:AA:BB:CC",
            "a4:c1:38:aa:bb:cc",
            "a4c138aabbcc",
            "AABBCC",
            "B75_AABBCC",
            "11111111-2222-3333-4444-555555555555",
        ):
            self.assertTrue(matches_target(d2, selector), selector)
            self.assertEqual(select_device([d1, d2], selector), d2)

        with self.assertRaises(RuntimeError):
            select_device([d1, d2], "DEADBEEF")

    def test_merge_device_info_preserves_telemetry_across_split_packets(self):
        # Packet 1: scan response with name only (no 181A telemetry)
        p1 = EpdDeviceInfo(
            name="ESL",
            address="00000000-1111-2222-3333-444444444444",
            mac="",
            rssi=-52,
            battery_pct=None,
            battery_mv=None,
        )
        # Packet 2: advertising data with 181A MAC + battery (no local name)
        p2 = EpdDeviceInfo(
            name="",
            address="00000000-1111-2222-3333-444444444444",
            mac="A4:C1:38:11:22:33",
            rssi=-48,
            battery_pct=85,
            battery_mv=2966,
        )
        merged = merge_device_info(p1, p2)
        self.assertEqual(merged.name, "ESL")
        self.assertEqual(merged.mac, "A4:C1:38:11:22:33")
        self.assertEqual(merged.battery_pct, 85)
        self.assertEqual(merged.battery_mv, 2966)
        self.assertEqual(merged.rssi, -48)

        # Packet 3: later scan response without telemetry must NOT wipe battery
        merged2 = merge_device_info(merged, p1)
        self.assertEqual(merged2.mac, "A4:C1:38:11:22:33")
        self.assertEqual(merged2.battery_pct, 85)
        self.assertEqual(merged2.battery_mv, 2966)

    def test_demo_image_and_prepare_resize(self):
        demo = build_demo_image(label="DESK-1")
        self.assertEqual(demo.size, (EPD_WIDTH, EPD_HEIGHT))
        bw, red = quantize_bwr(demo, dither=False)
        self.assertEqual(len(bw), PLANE_BYTES)
        self.assertEqual(len(red), PLANE_BYTES)

        small = Image.new("RGB", (200, 100), RED)
        fitted = prepare_image(small, rotate=180, fit="contain")
        self.assertEqual(fitted.size, (EPD_WIDTH, EPD_HEIGHT))


if __name__ == "__main__":
    unittest.main()

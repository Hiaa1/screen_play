#!/usr/bin/env python3
"""
Backwards-compatible entry point for pushing images to the 7.5" 3-color BLOZI EPD.

New scripts should import `epd_ble` or invoke `host/epd_cli.py` (`scan` / `battery` / `push` / `demo`).
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from epd_ble import (  # noqa: E402, F401
    BLACK,
    CMD_ABORT,
    CMD_BEGIN_FRAME,
    CMD_COMMIT_REFRESH,
    CMD_SWITCH_RED,
    CMD_WRITE_RAW,
    CMD_WRITE_RLE,
    ENV_SVC_UUID,
    EPD_CHAR_UUID,
    EPD_HEIGHT,
    EPD_WIDTH,
    PLANE_BYTES,
    RED,
    WHITE,
    build_demo_image,
    chunk_rle_packets,
    load_cjk_font,
    packbits_encode_tokens,
    planes_to_preview,
    prepare_image,
    push_image,
    push_planes,
    quantize_bwr,
    read_battery,
    scan_battery_telemetry,
    scan_devices,
)


def main() -> None:
    ap = argparse.ArgumentParser(
        description='Push an image to the 7.5" 3-color BLOZI EPD over BLE (legacy wrapper for epd_cli.py).'
    )
    ap.add_argument("image", nargs="?", help="Input image path (PNG/JPG/BMP)")
    ap.add_argument("--demo", action="store_true", help="Generate and push a built-in landscape demo card")
    ap.add_argument("--dither", action="store_true", help="Use Floyd-Steinberg 3-color dithering")
    ap.add_argument("--fit", choices=["contain", "cover", "stretch"], default="contain", help="Resize mode")
    ap.add_argument("--rotate", type=int, choices=[0, 90, 180, 270], default=0, help="Rotate degrees CCW")
    ap.add_argument("--mode", type=int, default=0, help="EPD init mode (0=golden Test C, 1=pure OTP)")
    ap.add_argument("--address", help="Optional BLE MAC / short-ID / OS UUID override")
    ap.add_argument("--fast", action="store_true", help="Use write-without-response with sync every 8 packets")
    ap.add_argument("--wait", action="store_true", help="Stay connected until refresh finishes")
    ap.add_argument("--save-preview", help="Optional path to save quantized 3-color PNG preview")
    ap.add_argument("--dry-run", action="store_true", help="Quantize/preview only without BLE push")
    args = ap.parse_args()

    source = build_demo_image() if args.demo else args.image
    if source is None:
        ap.error("Provide an image path or --demo")

    asyncio.run(
        push_image(
            source,
            address=args.address,
            dither=args.dither,
            fit=args.fit,
            rotate=args.rotate,
            init_mode=args.mode,
            fast=args.fast,
            wait_done=args.wait,
            save_preview=args.save_preview,
            dry_run=args.dry_run,
        )
    )


if __name__ == "__main__":
    main()

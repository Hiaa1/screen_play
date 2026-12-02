#!/usr/bin/env python3
"""
Unified CLI writer for the 7.5" 800x480 3-color (BWR) BLOZI TLSR8359 e-paper display.

Subcommands:
  scan     Discover all nearby 7.5" screens (MAC, OS address/UUID, battery)
  battery  Read live battery % and voltage (mV) from one screen
  push     Quantize and push any PNG/JPG/BMP image over BLE
  demo     Generate and push the built-in orientation & 3-color verification card
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from epd_ble import (  # noqa: E402
    build_demo_image,
    push_image,
    read_battery,
    scan_devices,
)


def cmd_scan(args: argparse.Namespace) -> int:
    devices = asyncio.run(scan_devices(timeout=args.timeout))
    if args.json:
        print(json.dumps([d.to_dict() for d in devices], ensure_ascii=False, indent=2))
        return 0
    if not devices:
        print("未发现 7.5 寸墨水屏（请确认已通电/装电池并在蓝牙范围内）。")
        return 1
    print(f"发现 {len(devices)} 块 7.5 寸墨水屏：")
    for idx, dev in enumerate(devices, 1):
        print(f"  {idx}. {dev.label()}")
    if len(devices) > 1:
        print("提示：多块屏幕同时存在时，推送请传 --address <MAC 或 addr>。")
    return 0


def cmd_battery(args: argparse.Namespace) -> int:
    pct, mv = asyncio.run(read_battery(address=args.address or None, timeout=args.timeout))
    if args.json:
        print(json.dumps({"battery_pct": pct, "battery_mv": mv}, ensure_ascii=False))
        return 0 if pct is not None else 1
    if pct is None:
        print("未能读取电量（未扫描到目标设备或广播未包含 181A 遥测）。")
        return 1
    print(f"{pct}% ({mv} mV)")
    return 0


def cmd_push(args: argparse.Namespace) -> int:
    asyncio.run(
        push_image(
            args.image,
            address=args.address or None,
            dither=args.dither,
            fit=args.fit,
            rotate=args.rotate,
            init_mode=args.mode,
            fast=not args.safe,
            wait_done=args.wait,
            save_preview=args.save_preview,
            dry_run=args.dry_run,
            timeout=args.timeout,
        )
    )
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    img = build_demo_image(label=args.label or "")
    asyncio.run(
        push_image(
            img,
            address=args.address or None,
            dither=False,
            fit="contain",
            rotate=args.rotate,
            init_mode=args.mode,
            fast=not args.safe,
            wait_done=args.wait,
            save_preview=args.save_preview,
            dry_run=args.dry_run,
            timeout=args.timeout,
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="epd_cli.py",
        description='7.5" 800x480 3-color BLOZI e-paper BLE writer interface.',
    )
    sub = ap.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="Scan nearby 7.5\" screens and print MAC/UUID/battery")
    p_scan.add_argument("--timeout", type=float, default=6.0, help="BLE scan duration in seconds")
    p_scan.add_argument("--json", action="store_true", help="Output JSON array for scripts")
    p_scan.set_defaults(func=cmd_scan)

    p_bat = sub.add_parser("battery", help="Read battery percentage & mV from a screen")
    p_bat.add_argument("--address", default="", help="Target MAC (A4:C1:38:...), last-6 hex, name, or OS UUID")
    p_bat.add_argument("--timeout", type=float, default=6.0, help="BLE scan duration in seconds")
    p_bat.add_argument("--json", action="store_true", help="Output JSON object")
    p_bat.set_defaults(func=cmd_battery)

    p_push = sub.add_parser("push", help="Push any PNG/JPG/BMP image to the e-paper screen")
    p_push.add_argument("image", help="Input image path (PNG/JPG/BMP)")
    p_push.add_argument("--address", default="", help="Target MAC (A4:C1:38:...), last-6 hex, name, or OS UUID")
    p_push.add_argument("--dither", action="store_true", help="Floyd-Steinberg 3-color dithering (photos)")
    p_push.add_argument("--fit", choices=["contain", "cover", "stretch"], default="contain", help="Resize mode")
    p_push.add_argument("--rotate", type=int, choices=[0, 90, 180, 270], default=0, help="Rotate degrees CCW")
    p_push.add_argument("--mode", type=int, default=0, help="EPD init mode (0=calibrated default, 1=pure OTP)")
    p_push.add_argument("--safe", action="store_true", help="Write-with-response every packet (slower)")
    p_push.add_argument("--wait", action="store_true", help="Wait until panel refresh finishes (~15-25s)")
    p_push.add_argument("--save-preview", help="Save quantized 3-color PNG preview to this path")
    p_push.add_argument("--dry-run", action="store_true", help="Quantize & save preview only, no BLE")
    p_push.add_argument("--timeout", type=float, default=10.0, help="BLE scan timeout in seconds")
    p_push.set_defaults(func=cmd_push)

    p_demo = sub.add_parser("demo", help="Push built-in orientation & 3-color test card")
    p_demo.add_argument("--address", default="", help="Target MAC (A4:C1:38:...), last-6 hex, name, or OS UUID")
    p_demo.add_argument("--label", default="", help="Optional short tag printed on the test card")
    p_demo.add_argument("--rotate", type=int, choices=[0, 90, 180, 270], default=0, help="Rotate degrees CCW")
    p_demo.add_argument("--mode", type=int, default=0, help="EPD init mode (0=calibrated default)")
    p_demo.add_argument("--safe", action="store_true", help="Write-with-response every packet (slower)")
    p_demo.add_argument("--wait", action="store_true", help="Wait until panel refresh finishes")
    p_demo.add_argument("--save-preview", help="Save quantized 3-color PNG preview to this path")
    p_demo.add_argument("--dry-run", action="store_true", help="Render & save preview only, no BLE")
    p_demo.add_argument("--timeout", type=float, default=10.0, help="BLE scan timeout in seconds")
    p_demo.set_defaults(func=cmd_demo)

    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())

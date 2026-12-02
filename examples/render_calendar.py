#!/usr/bin/env python3
"""
Render a minimalist 800x480 landscape 3-color (Black/White/Red) desktop e-ink
calendar with live BLE battery telemetry in the top-right corner, and push it
wirelessly to the 7.5" BLOZI TLSR8359 display.

Usage:
    .venv/bin/python host/render_calendar.py
    .venv/bin/python host/render_calendar.py --dry-run --out host/calendar_preview.png
    .venv/bin/python host/render_calendar.py --rotate 180
    .venv/bin/python host/render_calendar.py --note "写论文 / 调机械臂"
"""
import argparse
import asyncio
import calendar
import datetime
import os
import struct
import sys
from typing import Optional, Tuple

from bleak import BleakScanner
from lunardate import LunarDate
from PIL import Image, ImageDraw

# Allow importing epd_ble driver from ../host
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "host"))
from epd_ble import (
    ENV_SVC_UUID,
    EPD_HEIGHT,
    EPD_WIDTH,
    load_cjk_font,
    push_planes,
    quantize_bwr,
    read_battery as scan_battery_telemetry,
)

WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
RED = (210, 30, 30)

CN_WEEKDAYS = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
EN_WEEKDAYS = ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"]
EN_MONTHS = [
    "", "JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE",
    "JULY", "AUGUST", "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER",
]
LUNAR_MONTHS = ["", "正", "二", "三", "四", "五", "六", "七", "八", "九", "十", "冬", "腊"]
LUNAR_DAYS = [
    "", "初一", "初二", "初三", "初四", "初五", "初六", "初七", "初八", "初九", "初十",
    "十一", "十二", "十三", "十四", "十五", "十六", "十七", "十八", "十九", "二十",
    "廿一", "廿二", "廿三", "廿四", "廿五", "廿六", "廿七", "廿八", "廿九", "三十",
]
LUNAR_FESTIVALS = {
    (1, 1): "春节",
    (1, 15): "元宵",
    (5, 5): "端午",
    (7, 7): "七夕",
    (8, 15): "中秋",
    (9, 9): "重阳",
    (12, 8): "腊八",
}
SOLAR_FESTIVALS = {
    (1, 1): "元旦",
    (5, 1): "劳动",
    (10, 1): "国庆",
    (12, 25): "圣诞",
}


def lunar_short_label(d: datetime.date) -> Tuple[str, bool]:
    """Return (short_label, is_highlight) for a calendar cell."""
    if (d.month, d.day) in SOLAR_FESTIVALS:
        return SOLAR_FESTIVALS[(d.month, d.day)], True
    ld = LunarDate.from_solar_date(d.year, d.month, d.day)
    if not ld.isLeapMonth and (ld.month, ld.day) in LUNAR_FESTIVALS:
        return LUNAR_FESTIVALS[(ld.month, ld.day)], True
    if ld.day == 1:
        prefix = "闰" if ld.isLeapMonth else ""
        return f"{prefix}{LUNAR_MONTHS[ld.month]}月", True
    return LUNAR_DAYS[ld.day], False


def lunar_full_text(d: datetime.date) -> str:
    ld = LunarDate.from_solar_date(d.year, d.month, d.day)
    prefix = "闰" if ld.isLeapMonth else ""
    return f"农历{prefix}{LUNAR_MONTHS[ld.month]}月{LUNAR_DAYS[ld.day]}"


def draw_battery_widget(
    draw: ImageDraw.ImageDraw,
    right_x: int,
    center_y: int,
    bat_pct: Optional[int],
    bat_mv: Optional[int],
):
    """Draw a crisp e-ink battery icon + percentage & voltage aligned to right_x."""
    f_bat = load_cjk_font(18, bold=False)
    is_low = bat_pct is not None and bat_pct <= 20
    accent = RED if is_low else BLACK

    # Battery body: 38x18 px + 3x8 tip on right
    bw, bh = 38, 18
    tip_w, tip_h = 3, 8
    bx2 = right_x - tip_w
    bx1 = bx2 - bw
    by1 = center_y - bh // 2
    by2 = by1 + bh

    draw.rounded_rectangle([bx1, by1, bx2, by2], radius=3, outline=accent, width=2, fill=WHITE)
    draw.rectangle([bx2, center_y - tip_h // 2, right_x, center_y + tip_h // 2], fill=accent)

    # Inner fill bar
    pct = 0 if bat_pct is None else max(0, min(100, bat_pct))
    inner_max = bw - 8
    fill_w = int(round(inner_max * pct / 100.0))
    if fill_w > 0:
        draw.rectangle([bx1 + 4, by1 + 4, bx1 + 4 + fill_w, by2 - 4], fill=accent)

    # Text to the left of the battery icon
    if bat_pct is not None and bat_mv is not None:
        label = f"{bat_pct}%  {bat_mv / 1000.0:.2f}V"
    elif bat_pct is not None:
        label = f"{bat_pct}%"
    else:
        label = "--%"

    bbox = draw.textbbox((0, 0), label, font=f_bat)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    draw.text((bx1 - 10 - tw, center_y - th // 2 - bbox[1]), label, fill=accent, font=f_bat)


def draw_centered_text(draw: ImageDraw.ImageDraw, cx: float, cy: float, text: str, font, fill):
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    draw.text((cx - tw / 2 - bbox[0], cy - th / 2 - bbox[1]), text, fill=fill, font=font)


def render_calendar_image(
    today: datetime.date,
    bat_pct: Optional[int],
    bat_mv: Optional[int],
    note: Optional[str] = None,
) -> Image.Image:
    img = Image.new("RGB", (EPD_WIDTH, EPD_HEIGHT), WHITE)
    draw = ImageDraw.Draw(img)

    # --- Fonts ---
    f_hdr_cn = load_cjk_font(30, bold=True)
    f_hdr_en = load_cjk_font(20, bold=False)
    f_day_big = load_cjk_font(148, bold=True)
    f_wk_cn = load_cjk_font(30, bold=True)
    f_wk_en = load_cjk_font(16, bold=False)
    f_lunar_big = load_cjk_font(22, bold=False)
    f_meta = load_cjk_font(17, bold=False)
    f_note = load_cjk_font(18, bold=False)
    f_dow = load_cjk_font(20, bold=True)
    f_cell_num = load_cjk_font(26, bold=True)
    f_cell_sub = load_cjk_font(13, bold=False)

    # --- Top Bar (y = 14..62) ---
    draw.text((28, 18), f"{today.year}年{today.month}月", fill=BLACK, font=f_hdr_cn)
    ym_bbox = draw.textbbox((28, 18), f"{today.year}年{today.month}月", font=f_hdr_cn)
    draw.text((ym_bbox[2] + 16, 28), EN_MONTHS[today.month], fill=RED, font=f_hdr_en)

    # Top-right live battery indicator
    draw_battery_widget(draw, right_x=EPD_WIDTH - 28, center_y=36, bat_pct=bat_pct, bat_mv=bat_mv)

    # Clean horizontal divider under top bar
    draw.line([(24, 66), (EPD_WIDTH - 24, 66)], fill=BLACK, width=2)

    # --- Left Hero Panel (x = 24..286, y = 78..456) ---
    left_cx = 155
    is_weekend = today.weekday() >= 5
    day_color = RED if is_weekend else BLACK

    # Big Day Number
    draw_centered_text(draw, left_cx, 164, f"{today.day:02d}", f_day_big, day_color)

    # Weekday CN + EN
    draw_centered_text(draw, left_cx, 268, CN_WEEKDAYS[today.weekday()], f_wk_cn, day_color)
    draw_centered_text(draw, left_cx, 298, EN_WEEKDAYS[today.weekday()], f_wk_en, BLACK)

    # Lunar date badge (subtle outline pill)
    lunar_str = lunar_full_text(today)
    draw.rounded_rectangle([54, 322, 256, 358], radius=16, outline=RED, width=2, fill=WHITE)
    draw_centered_text(draw, left_cx, 340, lunar_str, f_lunar_big, RED)

    # Bottom info: year progress bar + optional user note
    day_of_year = today.timetuple().tm_yday
    total_days = 366 if calendar.isleap(today.year) else 365
    iso_week = today.isocalendar().week
    pct_year = day_of_year * 100.0 / total_days

    draw.line([(36, 380), (274, 380)], fill=BLACK, width=1)
    if note:
        # Show up to 2 lines of custom note
        lines = [ln.strip() for ln in note.splitlines() if ln.strip()][:2]
        ny = 394
        for ln in lines:
            draw.text((38, ny), ln[:16], fill=BLACK, font=f_note)
            ny += 28
    else:
        draw.text((38, 392), f"第 {iso_week} 周  ·  今年已过 {pct_year:.0f}%", fill=BLACK, font=f_meta)
        # Progress bar
        bar_x1, bar_x2, bar_y1, bar_y2 = 38, 272, 424, 434
        draw.rounded_rectangle([bar_x1, bar_y1, bar_x2, bar_y2], radius=4, outline=BLACK, width=1, fill=WHITE)
        fill_x = bar_x1 + int((bar_x2 - bar_x1) * day_of_year / total_days)
        draw.rounded_rectangle([bar_x1, bar_y1, max(bar_x1 + 6, fill_x), bar_y2], radius=4, fill=RED)
        draw.text((38, 442), f"Day {day_of_year} / {total_days}", fill=BLACK, font=f_cell_sub)

    # Vertical divider between Left Hero and Right Month Grid
    draw.line([(296, 82), (296, EPD_HEIGHT - 22)], fill=BLACK, width=2)

    # --- Right Month Calendar Grid (x = 312..776, y = 78..460) ---
    grid_x1, grid_x2 = 312, EPD_WIDTH - 24
    col_w = (grid_x2 - grid_x1) / 7.0
    dow_labels = ["一", "二", "三", "四", "五", "六", "日"]
    for col, lbl in enumerate(dow_labels):
        cx = grid_x1 + col * col_w + col_w / 2.0
        draw_centered_text(draw, cx, 94, lbl, f_dow, RED if col >= 5 else BLACK)
    draw.line([(grid_x1, 114), (grid_x2, 114)], fill=BLACK, width=1)

    cal = calendar.Calendar(firstweekday=0)
    weeks = cal.monthdatescalendar(today.year, today.month)
    num_rows = len(weeks)
    grid_y1, grid_y2 = 120, EPD_HEIGHT - 20
    row_h = (grid_y2 - grid_y1) / float(num_rows)

    for r_idx, week in enumerate(weeks):
        ry = grid_y1 + r_idx * row_h
        for c_idx, cell_date in enumerate(week):
            if cell_date.month != today.month:
                continue  # Keep out-of-month cells clean & uncluttered
            cx = grid_x1 + c_idx * col_w + col_w / 2.0
            is_today = cell_date == today
            is_wknd = c_idx >= 5
            sub_text, is_fest = lunar_short_label(cell_date)

            if is_today:
                # Crisp crimson rounded card for Today
                pad_x = 5
                pad_y = 3
                draw.rounded_rectangle(
                    [
                        grid_x1 + c_idx * col_w + pad_x,
                        ry + pad_y,
                        grid_x1 + (c_idx + 1) * col_w - pad_x,
                        ry + row_h - pad_y,
                    ],
                    radius=10,
                    fill=RED,
                )
                draw_centered_text(draw, cx, ry + row_h * 0.38, str(cell_date.day), f_cell_num, WHITE)
                draw_centered_text(draw, cx, ry + row_h * 0.76, sub_text, f_cell_sub, WHITE)
            else:
                num_color = RED if is_wknd else BLACK
                sub_color = RED if (is_fest or is_wknd) else BLACK
                draw_centered_text(draw, cx, ry + row_h * 0.38, str(cell_date.day), f_cell_num, num_color)
                draw_centered_text(draw, cx, ry + row_h * 0.76, sub_text, f_cell_sub, sub_color)

    return img


async def scan_battery_telemetry(address: Optional[str] = None, timeout: float = 6.0) -> Tuple[Optional[int], Optional[int]]:
    """Read live battery percentage & mV from the tag's 181A BLE advertisement."""
    devs = await BleakScanner.discover(timeout=timeout, return_adv=True)
    for addr, (d, ad) in devs.items():
        if address and addr.lower() != address.lower():
            continue
        sd = ad.service_data or {}
        raw = sd.get(ENV_SVC_UUID)
        if raw and len(raw) >= 12 and raw[:3] == b"\xa4\xc1\x38":
            bat_pct = raw[9]
            bat_mv = struct.unpack(">H", raw[10:12])[0]
            return bat_pct, bat_mv
    return None, None


def main():
    ap = argparse.ArgumentParser(description="Render and wirelessly push the 7.5\" e-ink desktop calendar.")
    ap.add_argument("--date", help="Override date YYYY-MM-DD (default: today)")
    ap.add_argument("--note", help="Optional custom note for bottom-left area")
    ap.add_argument("--notes-file", default=os.path.join(os.path.dirname(__file__), "notes.txt"), help="Optional notes text file")
    ap.add_argument("--rotate", type=int, choices=[0, 90, 180, 270], default=0, help="Rotate degrees CCW")
    ap.add_argument("--address", help="Optional BLE address/UUID")
    ap.add_argument("--mode", type=int, default=0, help="EPD init mode (0=golden Test C)")
    ap.add_argument("--fast", action="store_true", help="Faster write-without-response transfer")
    ap.add_argument("--wait", action="store_true", help="Wait until panel refresh finishes")
    ap.add_argument("--dry-run", action="store_true", help="Render PNG locally without pushing over BLE")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "last_calendar.png"), help="Preview PNG path")
    ap.add_argument("--battery-mv", type=int, help="Manual battery mV override for --dry-run")
    args = ap.parse_args()

    today = datetime.date.fromisoformat(args.date) if args.date else datetime.date.today()

    note = args.note
    if not note and args.notes_file and os.path.exists(args.notes_file):
        with open(args.notes_file, "r", encoding="utf-8") as f:
            txt = f.read().strip()
            if txt:
                note = txt

    bat_pct: Optional[int] = None
    bat_mv: Optional[int] = args.battery_mv
    if bat_mv is not None:
        bat_pct = max(0, min(100, (bat_mv - 2200) // 9))
    elif not args.dry_run:
        print("[ble] Reading live battery telemetry...")
        bat_pct, bat_mv = asyncio.run(scan_battery_telemetry(args.address))
        if bat_pct is not None:
            print(f"[ble] Live battery: {bat_pct}% ({bat_mv} mV)")
        else:
            print("[ble] Telemetry not seen in adv, rendering with '--%'")

    img = render_calendar_image(today, bat_pct, bat_mv, note=note)
    if args.rotate:
        img = img.rotate(args.rotate, expand=False)
    if args.out:
        img.save(args.out)
        print(f"[render] Saved preview: {args.out}")

    if args.dry_run:
        return

    bw, red = quantize_bwr(img, dither=False)
    asyncio.run(push_planes(bw, red, args.address, args.mode, args.fast, args.wait))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
TX-SWS-only flasher for Telink TLSR8359 / TLSR825x (3-wire: GND, 3.3V, TX -> SWS).
Exact Python port of ATC_TLSR_Paper_UART_Flasher.html (pvvx / atc1441).
"""

import argparse
import struct
import sys
import time
import serial


def sws_wr_addr(addr: int, data: bytes) -> bytes:
    out = bytearray()
    header = bytes([0x5A, (addr >> 16) & 0xFF, (addr >> 8) & 0xFF, addr & 0xFF, 0x00])

    # First byte uses start bit = 1 (0x80), subsequent bytes use start bit = 0 (0xFE)
    start_bit = 0x80
    for el in header:
        out.append(start_bit)
        for shift in range(7, -1, -1):
            out.append(0x80 if (el & (1 << shift)) else 0xFE)
        out.append(0xFE)  # stop bit = 0
        start_bit = 0xFE

    for el in data:
        out.append(0xFE)  # start bit = 0
        for shift in range(7, -1, -1):
            out.append(0x80 if (el & (1 << shift)) else 0xFE)
        out.append(0xFE)  # stop bit = 0

    # SWire stop cmd = 0xFF (9x 0x80 + 1x 0xFE)
    out.extend(b"\x80" * 9)
    out.append(0xFE)
    return bytes(out)


class TlsrTxFlasher:
    def __init__(self, port: str, baud: int):
        self.ser = serial.Serial(port, baudrate=baud, timeout=0.5, write_timeout=2.0)
        self.ser.dtr = False
        self.ser.rts = False

    def close(self):
        self.ser.close()

    def write_raw(self, data: bytes):
        self.ser.write(data)
        self.ser.flush()

    def flash_byte_cmd(self, cmd: int):
        self.write_raw(sws_wr_addr(0x0D, bytes([0x00])))
        self.write_raw(sws_wr_addr(0x0C, bytes([cmd & 0xFF, 0x01])))

    def flash_write_enable(self):
        self.flash_byte_cmd(0x06)

    def flash_wake_up(self):
        self.flash_byte_cmd(0xAB)

    def flash_unlock(self):
        self.flash_write_enable()
        self.write_raw(sws_wr_addr(0x0D, bytes([0x00])))
        self.write_raw(sws_wr_addr(0x0C, bytes([0x01])))
        self.write_raw(sws_wr_addr(0x0C, bytes([0x00, 0x01])))
        self.flash_write_enable()
        self.write_raw(sws_wr_addr(0x0D, bytes([0x00])))
        self.write_raw(sws_wr_addr(0x0C, bytes([0x01])))
        self.write_raw(sws_wr_addr(0x0C, bytes([0x00])))
        self.write_raw(sws_wr_addr(0x0C, bytes([0x00, 0x01])))

    def write_fifo(self, addr: int, data: bytes):
        self.write_raw(sws_wr_addr(0x00B3, bytes([0x80])))
        self.write_raw(sws_wr_addr(addr, data))
        self.write_raw(sws_wr_addr(0x00B3, bytes([0x00])))

    def sector_erase(self, addr: int):
        self.flash_write_enable()
        self.write_raw(sws_wr_addr(0x0D, bytes([0x00])))
        self.write_raw(sws_wr_addr(0x0C, bytes([0x20])))
        self.write_raw(sws_wr_addr(0x0C, bytes([(addr >> 16) & 0xFF])))
        self.write_raw(sws_wr_addr(0x0C, bytes([(addr >> 8) & 0xFF])))
        self.write_raw(sws_wr_addr(0x0C, bytes([addr & 0xFF, 0x01])))
        time.sleep(0.30)

    def write_flash_blk(self, addr: int, data: bytes):
        self.flash_write_enable()
        self.write_raw(sws_wr_addr(0x0D, bytes([0x00])))
        blk = bytes([0x02, (addr >> 16) & 0xFF, (addr >> 8) & 0xFF, addr & 0xFF]) + data
        self.write_fifo(0x0C, blk)
        self.write_raw(sws_wr_addr(0x0D, bytes([0x01])))
        time.sleep(0.01)

    def soft_reset_mcu(self):
        self.write_raw(sws_wr_addr(0x06F, bytes([0x20])))

    def activate(self, atime_ms: int):
        stop_blk = sws_wr_addr(0x0602, bytes([0x05]))
        self.ser.dtr = True
        self.ser.rts = True
        time.sleep(0.1)
        self.ser.dtr = False
        self.ser.rts = False

        self.soft_reset_mcu()
        print(f"[activate] Sending SWS CPU-stop for {atime_ms/1000.0:.1f}s — power-cycle 3.3V NOW!", flush=True)
        t_end = time.monotonic() + (atime_ms / 1000.0)
        while time.monotonic() < t_end:
            self.write_raw(stop_blk)
        self.write_raw(sws_wr_addr(0x00B2, bytes([55])))
        self.write_raw(stop_blk)
        self.flash_wake_up()

    def flash_firmware(self, fw: bytes, atime_ms: int):
        if len(fw) < 16 or struct.unpack("<I", fw[8:12])[0] != 0x544C4E4B:
            raise ValueError("Not a valid Telink firmware .bin (missing KNLT header at offset 8)")

        t0 = time.monotonic()
        self.activate(atime_ms)
        print("[unlock] Unlocking flash...", flush=True)
        self.flash_write_enable()
        self.flash_unlock()
        time.sleep(1.5)

        total = len(fw)
        addr = 0
        print(f"[write] Writing {total} bytes to flash @ 0x000000...", flush=True)
        while addr < total:
            if (addr & 0x0FFF) == 0:
                pct = int(addr * 100 / total)
                print(f"  {pct:3d}% erase sector 0x{addr:06X}", flush=True)
                self.sector_erase(addr)
            chunk = fw[addr : addr + 256]
            self.write_flash_blk(addr, chunk)
            addr += len(chunk)

        print(f"[done] Wrote {total} bytes in {time.monotonic() - t0:.1f}s. Soft-resetting MCU...", flush=True)
        self.soft_reset_mcu()


def main():
    p = argparse.ArgumentParser(description="TX-SWS-only flasher for Telink TLSR8359")
    p.add_argument("-p", "--port", default="/dev/ttyUSB0", help="Serial port (default: /dev/ttyUSB0)")
    p.add_argument("-b", "--baud", type=int, default=460800, help="Baud rate (default: 460800)")
    p.add_argument("-a", "--atime", type=int, default=5000, help="Activation window in ms (default: 5000)")
    p.add_argument("firmware", help="Path to Telink .bin firmware")
    args = p.parse_args()

    with open(args.firmware, "rb") as f:
        fw = f.read()

    flasher = TlsrTxFlasher(args.port, args.baud)
    try:
        flasher.flash_firmware(fw, args.atime)
    finally:
        flasher.close()


if __name__ == "__main__":
    main()

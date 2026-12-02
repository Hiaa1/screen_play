#!/usr/bin/env python3
"""Smart auto-catch SWS tool for TLSR8359: supports 'verify' and 'flash'."""
import hashlib
import io
import sys
import time
import serial

import TLSR825xComFlasher as fl


def try_catch(ser, wait_sec=90):
    stop_blk = fl.sws_wr_addr(0x0602, bytearray([0x05]))
    t_end = time.monotonic() + wait_sec
    attempt = 0
    print(f"[wait] Listening for chip wakeup/power-cycle for up to {wait_sec}s...", flush=True)
    while time.monotonic() < t_end:
        attempt += 1
        t_burst = time.monotonic() + 0.4
        while time.monotonic() < t_burst:
            fl.wr_usbcom_blk(ser, stop_blk)
            ser.reset_input_buffer()
        fl.rd_wr_usbcom_blk(ser, fl.sws_code_end())
        fl.rd_wr_usbcom_blk(ser, stop_blk)
        ser.reset_input_buffer()

        for swsdiv in (52, 48, 55, 44, 58):
            fl.rd_sws_wr_addr_usbcom(ser, 0x00B2, bytearray([swsdiv]))
            val = fl.sws_read_data(ser, 0x00B2, 1)
            if val is not None and val[0] == swsdiv:
                print(f"[caught] Caught chip on attempt {attempt}! swsdiv={swsdiv}", flush=True)
                fl.rd_sws_wr_addr_usbcom(ser, 0x0602, bytearray([0x05]))
                return True
        if attempt % 10 == 0:
            rem = int(t_end - time.monotonic())
            print(f"[wait] Still waiting... ({rem}s left)", flush=True)
    return False


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "verify"
    port = sys.argv[2] if len(sys.argv) > 2 else "/dev/ttyUSB0"
    fw_path = sys.argv[3] if len(sys.argv) > 3 else "firmware/ATC_Paper.bin"
    wait_sec = int(sys.argv[4]) if len(sys.argv) > 4 else 90

    with open(fw_path, "rb") as f:
        fw = f.read()

    ser = serial.Serial(port, 921600, timeout=0.05)
    ser.reset_input_buffer()
    try:
        if not try_catch(ser, wait_sec):
            print("FAIL: Timeout waiting for chip power-cycle", flush=True)
            sys.exit(1)

        ser.timeout = 0.1
        if mode == "flash":
            print(f"[flash] Unlocking & writing {len(fw)} bytes...", flush=True)
            if not fl.FlashUnlock(ser):
                print("FAIL: FlashUnlock failed", flush=True)
                sys.exit(1)
            if not fl.FlashWriteBlock(ser, io.BytesIO(fw), 0, len(fw)):
                print("FAIL: FlashWriteBlock failed", flush=True)
                sys.exit(1)
            # Quick verify first 64 bytes + last 64 bytes
            b1 = io.BytesIO()
            b2 = io.BytesIO()
            fl.FlashReadBlock(ser, b1, 0, 64)
            tail_off = len(fw) - 64
            fl.FlashReadBlock(ser, b2, tail_off, 64)
            if b1.getvalue()[:64] != fw[:64] or b2.getvalue()[:64] != fw[tail_off:]:
                print("FAIL: Verify mismatch!", flush=True)
                sys.exit(1)
            print("VERIFY_HEAD_TAIL_OK! Resetting CPU...", flush=True)
            fl.rd_sws_wr_addr_usbcom(ser, 0x000D, bytearray([0x01]))
            fl.rd_sws_wr_addr_usbcom(ser, 0x006F, bytearray([0x20]))
            print("FLASH_DONE!", flush=True)
        else:
            pc_bytes = fl.sws_read_data(ser, 0x06BC, 4)
            if pc_bytes and len(pc_bytes) == 4:
                pc = int.from_bytes(bytes(pc_bytes), "little")
                print(f"CPU PC = 0x{pc:06X}", flush=True)
            buf = io.BytesIO()
            print(f"Reading full {len(fw)} bytes from flash...", flush=True)
            fl.FlashReadBlock(ser, buf, 0, len(fw))
            got = buf.getvalue()[: len(fw)]
            print("MATCH" if got == fw else "MISMATCH", flush=True)
    finally:
        ser.close()


if __name__ == "__main__":
    main()

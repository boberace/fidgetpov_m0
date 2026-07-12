#!/usr/bin/env python3
"""Minimal MicroPython raw-REPL client using pyserial (mpremote not installable here)."""
import sys
import time
import serial

PORT = "/dev/ttyACM0"
BAUD = 115200


def open_port():
    s = serial.Serial(PORT, BAUD, timeout=1)
    return s


def interrupt(s):
    s.write(b"\r\x03\x03")
    time.sleep(0.3)
    s.reset_input_buffer()


def enter_raw_repl(s):
    interrupt(s)
    s.write(b"\r\x01")  # ctrl-A
    time.sleep(0.3)
    data = s.read(s.in_waiting or 1)
    if b"raw REPL" not in data:
        # try reading a bit more
        time.sleep(0.2)
        data += s.read(s.in_waiting or 1)
    return data


def exit_raw_repl(s):
    s.write(b"\r\x02")  # ctrl-B back to friendly repl
    time.sleep(0.2)
    s.reset_input_buffer()


def exec_raw(s, code: str, timeout=10):
    s.write(b"\x01")  # ensure raw mode
    time.sleep(0.1)
    s.reset_input_buffer()
    s.write(code.encode("utf-8"))
    s.write(b"\x04")  # ctrl-D executes
    time.sleep(0.1)
    # expect 'OK' then output then \x04 then err then \x04
    start = time.time()
    buf = b""
    while time.time() - start < timeout:
        n = s.in_waiting
        if n:
            buf += s.read(n)
            if buf.count(b"\x04") >= 2:
                break
        else:
            time.sleep(0.05)
    return buf


def parse_result(buf: bytes):
    # buf starts with b'OK', then output, \x04, error, \x04
    if buf.startswith(b"OK"):
        buf = buf[2:]
    parts = buf.split(b"\x04")
    out = parts[0] if len(parts) > 0 else b""
    err = parts[1] if len(parts) > 1 else b""
    return out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "info"
    s = open_port()
    try:
        greeting = enter_raw_repl(s)
        sys.stderr.write("raw repl enter: %r\n" % greeting)

        if cmd == "info":
            code = (
                "import sys, os, machine\n"
                "print(sys.implementation)\n"
                "print(sys.version)\n"
                "print([x for x in dir(machine) if not x.startswith('_')])\n"
            )
        elif cmd == "run":
            path = sys.argv[2]
            with open(path, "r") as f:
                code = f.read()
        elif cmd == "put":
            local, remote = sys.argv[2], sys.argv[3]
            with open(local, "r") as f:
                content = f.read()
            CHUNK = 200
            buf = exec_raw(s, "f = open(%r, 'w')\n" % remote, timeout=10)
            out, err = parse_result(buf)
            if err.strip():
                print("--- stderr (open) ---")
                print(err)
                return
            total = 0
            for i in range(0, len(content), CHUNK):
                piece = content[i:i + CHUNK]
                buf = exec_raw(s, "f.write(%r)\n" % piece, timeout=10)
                out, err = parse_result(buf)
                if err.strip():
                    print("--- stderr (chunk @%d) ---" % i)
                    print(err)
                    return
                total += len(piece)
            buf = exec_raw(s, "f.close()\nprint('WROTE', %r, %d)\n" % (remote, total), timeout=10)
            out, err = parse_result(buf)
            print("--- stdout ---")
            print(out)
            if err.strip():
                print("--- stderr ---")
                print(err)
            return
        else:
            code = cmd

        buf = exec_raw(s, code, timeout=15)
        out, err = parse_result(buf)
        print("--- stdout ---")
        print(out)
        if err.strip():
            print("--- stderr ---")
            print(err)
    finally:
        exit_raw_repl(s)
        s.close()


if __name__ == "__main__":
    main()

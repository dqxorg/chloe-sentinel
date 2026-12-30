#!/usr/bin/env python3
"""Is the body validated incrementally, or only when it is complete?

If the service checks the body as it arrives, a partial body with the wrong
first byte is closed immediately while a partial body with the right first
byte keeps the connection open. That difference would make it possible to
find the accepted first byte cheaply. If every partial body is tolerated
alike, the service only validates at completion and this path is closed.

Read-only handshakes to an authorised target.
"""
import socket
import struct
import sys
import time

TARGET = "93.185.162.24"


def probe(port, declared, sent, wait=1.5):
    s = socket.socket()
    s.settimeout(4)
    try:
        s.connect((TARGET, port))
    except Exception as e:
        return "connect failed"
    start = time.time()
    try:
        s.sendall(struct.pack(">H", declared) + sent)
    except Exception:
        s.close()
        return "send failed"
    s.settimeout(wait)
    try:
        data = s.recv(4096)
        if data == b"":
            return "CLOSED %.3f" % (time.time() - start)
        return "DATA %s" % data[:20].hex()
    except socket.timeout:
        return "OPEN"
    except ConnectionResetError:
        return "RST %.3f" % (time.time() - start)
    finally:
        s.close()


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 1443
    print("port %d" % port)
    print("-- control: declare 64, send 32 bytes of zeros")
    print("   ", probe(port, 64, b"\x00" * 32))
    print("-- control: declare 64, send nothing")
    print("   ", probe(port, 64, b""))
    print("-- first byte sweep: declare 64, send 32 bytes with a varying first byte")
    for b in range(0, 16):
        body = bytes([b]) + b"\x00" * 31
        print("   first=0x%02x -> %s" % (b, probe(port, 64, body)))
    for b in (0x10, 0x20, 0x40, 0x41, 0x80, 0xC0, 0xFF):
        body = bytes([b]) + b"\x00" * 31
        print("   first=0x%02x -> %s" % (b, probe(port, 64, body)))


main()

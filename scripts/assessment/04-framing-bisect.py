#!/usr/bin/env python3
"""Pin down the framing the silent listener expects.

Known: 1 byte -> held open; 2 bytes 0x0000 -> closed; 2 bytes 0x0010 and
0x00ff -> held open; 4 bytes -> closed. So it reads a 2-byte header and then
either waits for a body or hangs up.

This stage finds which 2-byte values are accepted, whether the first byte
matters, the accepted length range, and what happens when the promised body
is actually delivered.

Read-only handshakes to an authorised target.
"""
import socket
import time

TARGET = "93.185.162.24"
PORT = 1443


def probe(payload, wait=2.5):
    s = socket.socket()
    s.settimeout(4)
    try:
        s.connect((TARGET, PORT))
    except Exception as e:
        return "connect failed: %s" % e
    start = time.time()
    if payload:
        try:
            s.sendall(payload)
        except Exception as e:
            s.close()
            return "send failed: %s" % e
    s.settimeout(wait)
    try:
        b = s.recv(4096)
        if b == b"":
            return "FIN after %.3fs" % (time.time() - start)
        return "data(%d): %s" % (len(b), b[:60].hex())
    except socket.timeout:
        return "OPEN"
    except ConnectionResetError:
        return "RST after %.3fs" % (time.time() - start)
    finally:
        s.close()


print("=== which 2-byte values are accepted (accepted => it waits for a body) ===")
values = [0x0001, 0x0002, 0x0004, 0x0008, 0x000a, 0x0010, 0x0020, 0x0040, 0x0080,
          0x00ff, 0x0100, 0x0200, 0x0400, 0x0800, 0x0d0a, 0x1000, 0x2000, 0x4000,
          0x8000, 0xffff]
for v in values:
    print("   0x%04x (%6d) -> %s" % (v, v, probe(v.to_bytes(2, "big"))))

print()
print("=== does the first byte matter? (second byte fixed at 0x10) ===")
for first in (0x00, 0x01, 0x02, 0x0d, 0x80, 0xff):
    print("   0x%02x 0x10 -> %s" % (first, probe(bytes([first, 0x10]))))

print()
print("=== which position holds the length? ===")
for label, payload in (("0x10 0x00", b"\x10\x00"), ("0x00 0x10", b"\x00\x10"),
                       ("0x10 0x10", b"\x10\x10"), ("0x01 0x00", b"\x01\x00"),
                       ("0x00 0x01", b"\x00\x01")):
    print("   %-10s -> %s" % (label, probe(payload)))

print()
print("=== deliver the promised body: header 0x0010 + 16 bytes ===")
for filler, label in ((b"A" * 16, "16 x 'A'"), (b"\x00" * 16, "16 zero bytes"),
                       (b"GET / HTTP/1.0\r\n", "HTTP request as body")):
    print("   %-22s -> %s" % (label, probe(b"\x00\x10" + filler)))

print()
print("=== deliver a body for a 1-byte header ===")
print("   0x0001 + 'A'   -> %s" % probe(b"\x00\x01A"))
print("   0x0002 + 'AB'  -> %s" % probe(b"\x00\x02AB"))

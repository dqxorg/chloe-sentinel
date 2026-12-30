#!/usr/bin/env python3
"""Final stage: exact frame limit, and does any valid body get a reply?

The framing is a big-endian 16-bit length: 1..1024 accepted (the peer then
waits for that many bytes), 0 and >=2048 rejected with an immediate clean
close. This stage finds the exact ceiling and tries real request bodies for
the protocol families that use a 2-byte length prefix.

Read-only handshakes to an authorised target.
"""
import socket
import time

TARGET = "93.185.162.24"
PORT = 1443


def probe(payload, wait=2.0):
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
            return "FIN"
        return "data(%d): %s" % (len(b), b[:60].hex())
    except socket.timeout:
        return "OPEN"
    except ConnectionResetError:
        return "RST"
    finally:
        s.close()


def frame(body):
    return len(body).to_bytes(2, "big") + body


print("=== exact ceiling of the 2-byte length ===")
for v in (1020, 1023, 1024, 1025, 1026, 1100, 1280, 1536, 1792, 2000, 2047, 2048):
    print("   len=%5d -> %s" % (v, probe(v.to_bytes(2, "big"))))

print()
print("=== real request bodies inside the frame ===")
BODIES = [
    (b"\x00\x01\x00\x00\x00\x06\x01\x03\x00\x00\x00\x01", "Modbus/TCP read-holding-registers"),
    (b"\x01\x00\x00\x00\x00\x00\x00\x00\x00", "OpenVPN hard-reset client v2"),
    (b"\x01\x01\x00\x00\x00", "TNS connect packet"),
    (b"\x00\x01\x00\x00\x00\x00", "MongoDB OP_QUERY header"),
    (b"\x00\x00\x00\x01\x00\x00\x00\x00\x00\x00\x00\x00", "Kafka request header"),
    (b"\x02\x00\x0c", "PostgreSQL startup (short form)"),
    (b"GET / HTTP/1.1\r\nHost: x\r\n\r\n", "HTTP/1.1 request"),
    (b"\x00\x00\x00\x01", "4 zero-ish bytes"),
]
for body, label in BODIES:
    print("   %-40s -> %s" % (label, probe(frame(body))))

print()
print("=== is the peer waiting for exactly N bytes? (declared 16, sent 1..16) ===")
for n in (1, 8, 15, 16):
    payload = b"\x00\x10" + b"A" * n
    print("   declared 16, sent %2d -> %s" % (n, probe(payload, wait=2.0)))

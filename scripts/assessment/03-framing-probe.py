#!/usr/bin/env python3
"""Third stage: what framing does the silent listener expect?

Established so far (identical on :1443 and :8443):
  * 0 bytes sent  -> connection held open, nothing received
  * 1 byte sent   -> connection held open, nothing received
  * >=2 bytes sent-> clean FIN about 16 ms later, zero bytes returned
  * a proper TLS ClientHello (any SNI/version) -> same FIN, no alert

So the peer reads a header of at least two bytes and gives up on it. This
stage asks whether a particular framing makes it *wait* for a body (which
would identify the protocol) instead of hanging up.

Read-only handshakes to an authorised target.
"""
import socket
import time

TARGET = "93.185.162.24"
PORTS = (1443, 8443)

PROXY_V2_SIG = b"\x0d\x0a\x0d\x0a\x00\x0d\x0a\x51\x55\x49\x54\x0a"


def probe(port, payload, wait=3.0):
    s = socket.socket()
    s.settimeout(4)
    try:
        s.connect((TARGET, port))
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
        return "OPEN (waiting) after %.0fs" % wait
    except ConnectionResetError:
        return "RST after %.3fs" % (time.time() - start)
    finally:
        s.close()


CASES = [
    (b"\x00", "1 byte 0x00"),
    (b"\x00\x00", "2 bytes 0x0000"),
    (b"\x00\x10", "2 bytes 0x0010 (len 16)"),
    (b"\x00\xff", "2 bytes 0x00ff"),
    (b"\x00\x00\x00\x10", "4 bytes, len 16"),
    (b"\x00\x00\x00\x10" + b"A" * 16, "4-byte len 16 + 16 bytes body"),
    (b"\x00\x00\x00\x04" + b"test", "4-byte len 4 + body"),
    (PROXY_V2_SIG, "HAProxy PROXY v2 signature only (12 bytes)"),
    (PROXY_V2_SIG + b"\x21\x11" + b"\x00\x0c" + b"\x0a\x00\x00\x01\x0a\x00\x00\x02",
     "PROXY v2 header, TCP4, 12-byte body"),
    (PROXY_V2_SIG + b"\x21\x11" + b"\x00\x10" + b"\x0a\x00\x00\x01\x0a\x00\x00\x02"
     + b"\x00\x00\x00\x00\x00\x00\x00\x00", "PROXY v2 header, TCP4, 16-byte body"),
    (b"\x80\x00\x00\x00\x00\x00\x00\x00", "memcached binary request header"),
    (b"\x16\x03\x01\x00\x2a" + b"\x01" * 42, "TLS record with garbage body"),
    (b"\x16\x03\x03", "TLS record header only (3 bytes)"),
    (b"\x16\x03\x03\x00", "TLS record header only (4 bytes)"),
    (b"\x00\x00\x00\x00", "4 zero bytes"),
    (b"\xff\xff\xff\xff", "4 0xff bytes"),
]

for port in PORTS:
    print("=" * 72)
    print("port %d" % port)
    for payload, label in CASES:
        print("  %-44s -> %s" % (label, probe(port, payload)))

#!/usr/bin/env python3
"""Second-stage tolerance probe: is the body a TLS record?

The first sweep rejected every protocol message, including a real TLS
ClientHello - but a TLS ClientHello is a handshake message, not what a TLS
server expects on the wire. A TLS server wants a record:
0x16 0x03 0x01, two length bytes, then the handshake message.

This wraps python's real handshake bytes in a correct record and tries both
framings, with TLS 1.2 and 1.3, and with the outer 2-byte length prefix the
service was measured to read.

Read-only handshakes to an authorised target.
"""
import socket
import ssl
import struct
import sys
import time

TARGET = "93.185.162.24"


def hello_bytes(version=None):
    inbound = ssl.MemoryBIO()
    outbound = ssl.MemoryBIO()
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    if version is not None:
        ctx.minimum_version = version
        ctx.maximum_version = version
    try:
        ctx.set_alpn_protocols(["h2", "http/1.1"])
    except Exception:
        pass
    obj = ctx.wrap_bio(inbound, outbound)
    try:
        obj.do_handshake()
    except Exception:
        pass
    return outbound.read()


def tls_record(hello):
    return b"\x16\x03\x01" + struct.pack(">H", len(hello)) + hello


def try_bytes(port, payload, wait=3.0):
    s = socket.socket()
    s.settimeout(4)
    try:
        s.connect((TARGET, port))
    except Exception as e:
        return "connect failed: %s" % e
    start = time.time()
    try:
        s.sendall(payload)
    except Exception as e:
        s.close()
        return "send failed: %s" % e
    s.settimeout(wait)
    try:
        data = s.recv(4096)
        if data == b"":
            return "REJECTED (FIN after %.3fs)" % (time.time() - start)
        return "RESPONSE: %s" % data[:60].hex()
    except socket.timeout:
        return "TOLERATED (open after %.0fs)" % wait
    except ConnectionResetError:
        return "REJECTED (RST after %.3fs)" % (time.time() - start)
    finally:
        s.close()


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 1443
    h13 = hello_bytes()
    h12 = hello_bytes(ssl.TLSVersion.TLSv1_2)
    rec13 = tls_record(h13)
    rec12 = tls_record(h12)
    cases = [
        ("TLS record 1.3 (no outer length)", rec13),
        ("TLS record 1.2 (no outer length)", rec12),
        ("[len][TLS record 1.3]", struct.pack(">H", len(rec13)) + rec13),
        ("[len][TLS record 1.2]", struct.pack(">H", len(rec12)) + rec12),
        ("TLS record 1.3, truncated to 5 bytes", rec13[:5]),
        ("TLS record header only (0x16 0x03 0x01)", b"\x16\x03\x01"),
        ("TLS record header + zero length", b"\x16\x03\x01\x00\x00"),
        ("[len][TLS record 1.3 truncated]", struct.pack(">H", len(rec13)) + rec13[:5]),
        ("alert record (fatal decode_error)", b"\x15\x03\x03\x00\x02\x02\x32"),
        ("[len][alert record]", struct.pack(">H", 7) + b"\x15\x03\x03\x00\x02\x02\x32"),
        ("change_cipher_spec", b"\x14\x03\x03\x00\x01\x01"),
        ("[0x00 0x03][three bytes]", b"\x00\x03abc"),
    ]
    print("port %d" % port)
    for label, payload in cases:
        print("  %-40s -> %s" % (label, try_bytes(port, payload)))


main()

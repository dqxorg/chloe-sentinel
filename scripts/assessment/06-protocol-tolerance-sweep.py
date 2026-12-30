#!/usr/bin/env python3
"""Protocol-tolerance sweep against the framed services.

The service on :1443 and :8443 reads a 2-byte big-endian length header and
then waits for exactly that many bytes. So for a candidate first-bytes
pattern the test is: send [length][pattern] and see whether the service keeps
the connection open (the body was accepted, it is waiting for more) or hangs
up within about twenty milliseconds (the body was rejected).

A pattern that is tolerated is the start of a valid frame.

Read-only handshakes to an authorised target.
"""
import socket
import ssl
import struct
import sys
import time

TARGET = "93.185.162.24"
PORTS = (1443, 8443)


def client_hello_bytes():
    """The exact bytes python's TLS stack sends, captured without a network."""
    inbound = ssl.MemoryBIO()
    outbound = ssl.MemoryBIO()
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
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


PATTERNS = [
    (client_hello_bytes(), "TLS ClientHello (real, python ssl)"),
    (b"GET / HTTP/1.1\r\nHost: 93.185.162.24\r\n\r\n", "HTTP/1.1 request"),
    (b"GET / HTTP/1.0\r\n\r\n", "HTTP/1.0 request"),
    (b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n", "HTTP/2 connection preface"),
    (b"CONNECT 93.185.162.24:443 HTTP/1.1\r\n\r\n", "HTTP CONNECT request"),
    (b"PROXY TCP4 93.185.162.24 93.185.162.24 1234 4000\r\n", "HAProxy PROXY v1 header"),
    (b"<<SECRET-encoded-escaped-562882f47b>>", "HAProxy PROXY v2 signature"),
    (b"PING\r\n", "Redis inline PING"),
    (b"\x80\x00\x00\x00\x00\x00\x00\x00", "memcached binary request"),
    (b"\x00\x00\x00\x08\x04\xd2\x16\x2f", "PostgreSQL startup packet"),
    (b"\x6d\x00\x00\x00\x00\x01\x00\x00", "MongoDB OP_MSG header"),
    (b"\x00\x00\x00\x10\x00\x0f\x00\x03", "Kafka v0 request header"),
    (b"\x10\x0d\x00\x00\x4d\x51\x54\x54\x04\x02\x00\x3c\x00", "MQTT CONNECT packet"),
    (b"AMQP\x00\x00\x09\x01", "AMQP protocol header"),
    (b"\x00\x2c\x00\x00\x00\x00\x00\x00", "DNS-over-TCP query"),
    (b"\x00\x00\x00\x00\x00", "five zero bytes"),
    (b"\r\n", "single CRLF"),
    (b"\x00\x00\x00\x00", "four zero bytes"),
    (b"\xff\xff\xff\xff", "four 0xff bytes"),
]


def try_frame(port, payload, wait=2.5):
    """Send [len][payload]; report whether the peer kept the connection."""
    s = socket.socket()
    s.settimeout(4)
    try:
        s.connect((TARGET, port))
    except Exception as e:
        return "connect failed: %s" % e
    start = time.time()
    try:
        s.sendall(struct.pack(">H", len(payload)) + payload)
    except Exception as e:
        s.close()
        return "send failed: %s" % e
    s.settimeout(wait)
    try:
        data = s.recv(4096)
        if data == b"":
            return "REJECTED (FIN after %.3fs)" % (time.time() - start)
        return "ACCEPTED? data: %s" % data[:40].hex()
    except socket.timeout:
        return "TOLERATED (still open after %.0fs)" % wait
    except ConnectionResetError:
        return "REJECTED (RST after %.3fs)" % (time.time() - start)
    finally:
        s.close()


def main():
    ports = [int(a) for a in sys.argv[1:]] or list(PORTS)
    for port in ports:
        print("=" * 74)
        print("port %d" % port)
        print("=" * 74)
        for payload, label in PATTERNS:
            print("  %-40s -> %s" % (label[:40], try_frame(port, payload)))
        print()


main()

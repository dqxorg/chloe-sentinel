#!/usr/bin/env python3
"""Identify the silent listeners on 93.185.162.24:1443 and :8443.

Runs from the operator host (a second vantage point, no task proxy in the
path) and reports, for each probe: what was sent, the exact bytes received,
how long the peer waited before closing, and whether the close was a FIN or
a RST.

Read-only handshakes to an authorised target.
"""
import socket
import struct
import time

TARGET = "93.185.162.24"
PORTS = (1443, 8443)


def probe(port, payload, wait=6.0, label=""):
    out = {"label": label, "sent": payload[:24], "recv": b"", "close": "", "delay": None}
    s = socket.socket()
    s.settimeout(5)
    try:
        s.connect((TARGET, port))
    except Exception as e:
        out["close"] = "connect failed: %s" % e
        s.close()
        return out
    start = time.time()
    if payload:
        try:
            s.sendall(payload)
        except Exception as e:
            out["close"] = "send failed: %s" % e
            s.close()
            return out
    s.settimeout(wait)
    chunks = []
    while time.time() - start < wait:
        try:
            b = s.recv(4096)
        except socket.timeout:
            break
        except ConnectionResetError:
            out["close"] = "RST"
            out["delay"] = round(time.time() - start, 3)
            break
        if not b:
            out["close"] = "FIN (empty read)"
            out["delay"] = round(time.time() - start, 3)
            break
        chunks.append(b)
    else:
        out["close"] = "still open after %.0fs" % wait
    if chunks:
        out["recv"] = b"".join(chunks)
    if out["close"] == "" and not chunks:
        out["close"] = "no data, still open"
    # a RST surfaces as ECONNRESET on the next read
    try:
        s.settimeout(0.5)
        b = s.recv(1)
        if b == b"":
            out["close"] = out["close"] or "FIN"
    except ConnectionResetError:
        out["close"] = "RST"
    except socket.timeout:
        pass
    s.close()
    return out


def client_hello(tls_max=None):
    """A minimal, well-formed TLS 1.2 ClientHello (hand-built, 512 bytes max)."""
    body = (b"\x03\x03" + b"\x00\x2f" + b"\x01" + b"\x00" * 32 + b"\x00"
            + b"\x02\x00\x2f" + b"\x01\x00" + b"\x00\x00" + b"\x00"
            + b"\x02\x00\x2f" + b"\x00\x1d\x00\x00\x00" + b"\x13\x01\xc0\x2f\xc0\x30"
            + b"\x00\x00" + b"\x00")
    hs = b"\x01" + struct.pack(">I", len(body))[1:] + body
    return b"\x16\x03\x01" + struct.pack(">H", len(hs)) + hs


PROBES = [
    (b"", "passive (send nothing)"),
    (b"\x00", "one zero byte"),
    (b"A", "one ASCII byte"),
    (b"GET / HTTP/1.1\r\nHost: 93.185.162.24\r\n\r\n", "HTTP/1.1 request"),
    (b"GET / HTTP/1.0\r\n\r\n", "HTTP/1.0 request"),
    (b"HEAD / HTTP/1.0\r\n\r\n", "HTTP/1.0 HEAD"),
    (b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n", "HTTP/2 connection preface"),
    (b"CONNECT 93.185.162.24:443 HTTP/1.1\r\n\r\n", "HTTP CONNECT request"),
    (b"PROXY TCP4 93.185.162.24 93.185.162.24 1234 4000\r\n", "HAProxy PROXY protocol header"),
    (b"SSH-2.0-OpenSSH_9.6\r\n", "SSH client banner"),
    (b"PING\r\n", "Redis inline PING"),
    (b"\x0a", "PostgreSQL startup length byte"),
    (b"\x00\x00\x00\x01\x00\x00\x00\x00", "etcd/grpc-ish frame"),
    (client_hello(), "hand-built TLS ClientHello"),
    (b"\x16\x03\x01\x00\x05hello", "malformed TLS record"),
    (b"POST / HTTP/1.1\r\nContent-Length: 0\r\n\r\n", "HTTP POST"),
]

for port in PORTS:
    print("=" * 70)
    print("port %d" % port)
    print("=" * 70)
    for payload, label in PROBES:
        r = probe(port, payload, wait=6.0, label=label)
        recv = r["recv"]
        hexes = recv[:24].hex() if recv else ""
        print("  %-38s recv=%-26s close=%-22s after=%s" % (
            label, (hexes or "(none)"), r["close"], r["delay"]))
    print()

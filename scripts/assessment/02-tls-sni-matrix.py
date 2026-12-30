#!/usr/bin/env python3
"""Second-stage identification of 93.185.162.24:1443 and :8443.

Stage 1 showed: the listener sends nothing, holds the connection open for a
single byte, and closes cleanly (FIN, zero bytes returned) about 15 ms after
any multi-byte input. This stage asks two questions:

  1. how many bytes does it need before it decides to close (a header size)?
  2. does a proper modern TLS ClientHello with a plausible SNI get a
     ServerHello and a certificate?

Read-only handshakes to an authorised target.
"""
import socket
import ssl
import struct
import time

TARGET = "93.185.162.24"
PORTS = (1443, 8443)


def send_bytes(port, n, byte=b"\x00", wait=4.0):
    s = socket.socket()
    s.settimeout(4)
    try:
        s.connect((TARGET, port))
    except Exception as e:
        return "connect failed: %s" % e
    start = time.time()
    try:
        s.sendall(byte * n)
    except Exception as e:
        s.close()
        return "send failed: %s" % e
    s.settimeout(wait)
    verdict = "open after %.0fs" % wait
    try:
        b = s.recv(4096)
        if b == b"":
            verdict = "FIN after %.3fs" % (time.time() - start)
        else:
            verdict = "data(%d bytes): %s" % (len(b), b[:40].hex())
    except socket.timeout:
        verdict = "open after %.0fs" % wait
    except ConnectionResetError:
        verdict = "RST after %.3fs" % (time.time() - start)
    s.close()
    return verdict


def tls_try(port, server_name=None, versions=None, alpn=None):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    if versions:
        try:
            ctx.minimum_version = versions[0]
            ctx.maximum_version = versions[1]
        except Exception:
            pass
    if alpn:
        try:
            ctx.set_alpn_protocols(alpn)
        except Exception:
            pass
    raw = socket.socket()
    raw.settimeout(8)
    try:
        raw.connect((TARGET, port))
    except Exception as e:
        return "connect failed: %s" % e
    start = time.time()
    try:
        s = ctx.wrap_socket(raw, server_hostname=server_name, do_handshake_on_connect=True)
    except Exception as e:
        raw.close()
        return "%s after %.3fs" % (type(e).__name__ + ": " + str(e)[:90], time.time() - start)
    out = "handshake OK: version=%s cipher=%s" % (s.version(), s.cipher())
    try:
        cert = s.getpeercert(binary_form=True)
        out += " | cert bytes=%d" % len(cert)
    except Exception:
        pass
    try:
        out += " | alpn=%s" % s.selected_alpn_protocol()
    except Exception:
        pass
    try:
        s.close()
    except Exception:
        pass
    return out


print("=== how many bytes before it closes? (all zero bytes) ===")
for port in PORTS:
    print("port", port)
    for n in (1, 2, 3, 4, 5, 6, 8, 12, 16):
        print("   %2d bytes -> %s" % (n, send_bytes(port, n)))
print()
print("=== does a proper TLS handshake with SNI get a certificate? ===")
names = [None, TARGET, "idcloudhost.co.id", "www.idcloudhost.co.id", "cyberzone.co.id"]
for port in PORTS:
    print("port", port)
    for sni in names:
        print("   SNI=%-26s -> %s" % (str(sni), tls_try(port, server_name=sni)))
    print("   TLS1.2 only, no SNI        -> %s" % tls_try(port, server_name=None,
          versions=(ssl.TLSVersion.TLSv1_2, ssl.TLSVersion.TLSv1_2)))
    print("   TLS1.3 only, no SNI        -> %s" % tls_try(port, server_name=None,
          versions=(ssl.TLSVersion.TLSv1_3, ssl.TLSVersion.TLSv1_3)))
    print("   ALPN h2+http/1.1, SNI=ip   -> %s" % tls_try(port, server_name=TARGET,
          alpn=["h2", "http/1.1"]))

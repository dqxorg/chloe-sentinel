#!/usr/bin/env python3
"""Snapshot the external state of a set of addresses, and report what changed.

The assessment is a snapshot; the value that compounds is the next one. This
takes a measurement of a set of addresses, writes it as a timestamped JSON
snapshot, and compares it with the previous snapshot so a change is visible:
a port that opened or closed, a banner that changed, an address that went
quiet, a certificate that appeared.

    python3 scripts/assessment/watch.py --state data/watch/bahan \
        --addresses 93.185.162.24,101.99.91.180,8.222.202.201

Exit status is 0 when nothing changed and 1 when something did, so a cron job
or a systemd timer can raise the change.
"""
import argparse
import concurrent.futures
import hashlib
import json
import os
import socket
import subprocess
import sys
import time

PROBE_PORTS = [21, 22, 25, 80, 110, 143, 389, 443, 465, 587, 636, 993, 995,
               1433, 1443, 1521, 2049, 2222, 2375, 3000, 3306, 3389, 4000, 4443, 5000,
               5432, 5900, 5985, 6379, 7001, 8000, 8008, 8080, 8443, 8888, 9000,
               9200, 9999, 10000, 11211, 15672, 2082, 2083, 2086, 2087, 2095,
               2096, 27017]


def probe_port(ip, port, timeout=2.5):
    """Open, peek, never send. Returns the state and any banner."""
    s = socket.socket()
    s.settimeout(timeout)
    entry = {"state": "filtered", "banner": ""}
    try:
        s.connect((ip, port))
        entry["state"] = "open"
        s.settimeout(1.5)
        try:
            data = s.recv(256)
            if data:
                entry["banner"] = data[:80].decode("utf-8", "replace").strip()
        except socket.timeout:
            pass
        except OSError:
            pass
    except socket.timeout:
        entry["state"] = "filtered"
    except ConnectionRefusedError:
        entry["state"] = "refused"
    except OSError as e:
        entry["state"] = "error"
        entry["banner"] = str(e)[:40]
    finally:
        s.close()
    return entry


def naming(ip):
    out = {"ptr": "", "forward": ""}
    try:
        r = subprocess.run(["dig", "+short", "+time=3", "+tries=1", "-x", ip],
                           capture_output=True, text=True, timeout=15)
        out["ptr"] = " ".join(x for x in r.stdout.split() if x)
    except Exception:
        pass
    if out["ptr"]:
        try:
            r = subprocess.run(["dig", "+short", "+time=3", "+tries=1", out["ptr"], "A"],
                               capture_output=True, text=True, timeout=15)
            out["forward"] = " ".join(x for x in r.stdout.split() if x)
        except Exception:
            pass
    return out


def measure(ip):
    ports = {}
    # A watch job has to finish in minutes, not in an hour, and it has to stay
    # polite to the target: eight concurrent connects is far below what a
    # routine scan does, and it is enough to keep the sweep to seconds.
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for port, entry in zip(PROBE_PORTS, pool.map(lambda p: probe_port(ip, p), PROBE_PORTS)):
            if entry["state"] != "filtered":
                ports[str(port)] = entry
    return {"address": ip, "naming": naming(ip), "ports": ports}


def load(path):
    if not os.path.exists(path):
        return None
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return None


def snapshot(state_dir, addresses):
    os.makedirs(state_dir, exist_ok=True)
    taken = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    data = {"taken_at": taken, "targets": {ip: measure(ip) for ip in addresses}}
    path = os.path.join(state_dir, "snapshot-%s.json" % taken)
    with open(path, "w") as f:
        json.dump(data, f, indent=2, sort_keys=True)
    return path, data


def fingerprint(target):
    """A stable digest of what matters: which ports are open, and their banners."""
    parts = []
    for port, entry in sorted(target.get("ports", {}).items()):
        banner = entry.get("banner", "")
        digest = hashlib.sha256(banner.encode("utf-8", "replace")).hexdigest()[:12] if banner else ""
        parts.append("%s=%s:%s" % (port, entry.get("state"), digest))
    return "|".join(parts)


def diff(old, new):
    changes = []
    for ip in sorted(set(old.get("targets", {})) | set(new.get("targets", {}))):
        o = old.get("targets", {}).get(ip)
        n = new.get("targets", {}).get(ip)
        if o is None:
            changes.append("%s: first observation - %s" % (ip, fingerprint(n)))
            continue
        if n is None:
            changes.append("%s: no longer measured" % ip)
            continue
        if fingerprint(o) != fingerprint(n):
            o_ports = set(o.get("ports", {}))
            n_ports = set(n.get("ports", {}))
            for port in sorted(n_ports - o_ports):
                changes.append("%s: port %s is now %s" % (ip, port, n["ports"][port]["state"]))
            for port in sorted(o_ports - n_ports):
                changes.append("%s: port %s no longer answers" % (ip, port))
            for port in sorted(o_ports & n_ports):
                if o["ports"][port].get("banner") != n["ports"][port].get("banner"):
                    changes.append("%s: port %s banner changed" % (ip, port))
        if o.get("naming", {}).get("ptr") != n.get("naming", {}).get("ptr"):
            changes.append("%s: reverse name changed (%s -> %s)" % (
                ip, o.get("naming", {}).get("ptr") or "none", n.get("naming", {}).get("ptr") or "none"))
    return changes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", required=True, help="directory holding the snapshots")
    ap.add_argument("--addresses", required=True, help="comma separated addresses")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    addresses = [a.strip() for a in args.addresses.split(",") if a.strip()]
    path, data = snapshot(args.state, addresses)
    if not args.quiet:
        print("snapshot: %s" % path)
        for ip, target in sorted(data["targets"].items()):
            print("  %-16s %s" % (ip, fingerprint(target) or "no port answers"))

    previous = None
    for name in sorted(os.listdir(args.state), reverse=True):
        if name.startswith("snapshot-") and name != os.path.basename(path):
            previous = load(os.path.join(args.state, name))
            break
    if previous is None:
        print("no earlier snapshot to compare against; this is the baseline")
        return 0
    changes = diff(previous, data)
    if changes:
        print("\nCHANGES since %s:" % previous.get("taken_at"))
        for change in changes:
            print("  - %s" % change)
        return 1
    print("\nno change since %s" % previous.get("taken_at"))
    return 0


if __name__ == "__main__":
    sys.exit(main())

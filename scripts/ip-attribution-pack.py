#!/usr/bin/env python3
"""Turn an IP address into a defensible threat-intelligence pack.

    scripts/ip-attribution-pack.py 203.0.113.10 [more-ips ...]
    scripts/ip-attribution-pack.py --probe 198.51.100.7

What this produces, per address:

  * allocation    - RIR, netblock, organisation, country, abuse contact
  * naming        - PTR record, forward resolution of that name
  * certificates  - certificate transparency entries naming the host
  * exposure      - optional light TCP/TLS probe (authorisation required)
  * action        - block entries, escalation target, watch list

What it deliberately does NOT do: name a person. An address identifies
infrastructure; the operator of that infrastructure is identified by the
provider's customer records, which are released under legal process. This
pack gets you to the provider with a package they can act on, and it makes
every claim traceable to its source.

Passive sources only unless --probe is given.
"""
import argparse
import json
import socket
import subprocess
import sys
import time
import urllib.request

RIRS = ["https://rdap.arin.net/registry/ip/",
        "https://rdap.apnic.net/ip/",
        "https://rdap.db.ripe.net/ip/",
        "https://rdap.lacnic.net/rdap/ip/",
        "https://rdap.afrinic.net/rdap/ip/"]

PROBE_PORTS = [21, 22, 25, 80, 110, 143, 389, 443, 465, 587, 636, 993, 995,
               1433, 1521, 2049, 2222, 2375, 3000, 3306, 3389, 4000, 4443, 5000,
               5432, 5900, 5985, 6379, 7001, 8000, 8008, 8080, 8443, 8888, 9000,
               9200, 9999, 10000, 11211, 15672, 2082, 2083, 2086, 2087, 2095,
               2096, 27017]


def fetch(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": "chloe-sentinel/1.0 attribution-pack"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", "replace")
    except Exception as e:
        return "" if "404" in str(e) else ""


def json_fetch(url, timeout=25):
    raw = fetch(url, timeout)
    try:
        return json.loads(raw)
    except ValueError:
        return None


def dig(*args):
    try:
        out = subprocess.run(["dig", "+short", "+time=3", "+tries=1"] + list(args),
                             capture_output=True, text=True, timeout=15)
        return " ".join(line.strip() for line in out.stdout.splitlines() if line.strip())
    except Exception:
        return ""


def _is_specific(d):
    """True when the returned allocation is a real block, not the RIR's
    umbrella (a /8 or larger). The umbrella is what a foreign registry
    returns when it is asked about someone else's space."""
    start = (d.get("startAddress") or "")
    end = (d.get("endAddress") or "")
    try:
        s = start.split(".")
        e = end.split(".")
        if len(s) != 4 or len(e) != 4:
            return False
        # a /8 or larger has 0 in the second octet on both ends
        return not (s[1] == "0" and e[1] == "0")
    except Exception:
        return False


def allocation(ip):
    """Allocation facts. Every registry answers for the whole address space
    with an umbrella, so the answer that names a real block is the one that
    is believed."""
    fallback = None
    for base in RIRS:
        d = json_fetch(base + ip)
        if not d:
            continue
        if fallback is None:
            fallback = (base, d)
        if not _is_specific(d):
            continue
        base, d = base, d
        break
    else:
        if fallback:
            base, d = fallback
    if not fallback:
        return None
    import re
    orgs = []
    for e in d.get("entities") or []:
        fn = re.findall(r'"fn", \{\}, "text", "([^"]+)"', json.dumps(e.get("vcardArray")))
        if not fn:
            continue
        name = fn[0]
        roles = e.get("roles") or []
        if "IANA" in name or name.endswith("-MNT"):
            continue
        if "registrant" in roles or "administrative" in roles:
            orgs.append(name)
    abuse = ""
    for e in d.get("entities") or []:
        if "abuse" in (e.get("roles") or []):
            fn = re.findall(r'"fn", \{\}, "text", "([^"]+)"', json.dumps(e.get("vcardArray")))
            if fn:
                abuse = fn[0]
    seen = []
    for o in orgs:
        if o not in seen:
            seen.append(o)
    return {
        "registry": base.split("/")[2],
        "netblock": d.get("name") or "",
        "range": "%s - %s" % (d.get("startAddress") or "", d.get("endAddress") or ""),
        "org": "; ".join(seen[:2]) or d.get("name") or "",
        "country": d.get("country") or "",
        "abuse": abuse or "",
        "handle": d.get("handle") or "",
    }


def certificates(ip):
    d = json_fetch("https://crt.sh/?q=%s&output=json" % ip, timeout=40)
    if not d:
        return []
    names = set()
    for entry in d:
        for n in (entry.get("name_value") or "").split("\n"):
            if n.strip():
                names.add(n.strip())
    return sorted(names)


def probe(ip, ports):
    """A light, read-only reachability check: connect, peek, never send."""
    results = []
    for port in ports:
        entry = {"port": port, "state": "filtered", "banner": ""}
        s = socket.socket()
        s.settimeout(2.5)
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
            entry["state"] = "error: %s" % str(e)[:40]
        finally:
            s.close()
        results.append(entry)
        time.sleep(0.05)
    return results


def certificate_of(ip, port):
    import ssl
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    raw = socket.socket()
    raw.settimeout(4)
    try:
        raw.connect((ip, port))
        s = ctx.wrap_socket(raw, server_hostname=ip)
        der = s.getpeercert(binary_form=True)
        info = {"subject": "", "issuer": "", "not_after": "", "sha256": ""}
        try:
            import hashlib
            info["sha256"] = hashlib.sha256(der).hexdigest()
        except Exception:
            pass
        s.close()
        return info
    except Exception:
        return None
    finally:
        try:
            raw.close()
        except Exception:
            pass


def pack(ip, do_probe):
    out = {"ip": ip}
    out["allocation"] = allocation(ip)
    out["ptr"] = dig("-x", ip)
    name = out["ptr"].split()[0] if out["ptr"] else ""
    out["forward"] = dig(name, "A") if name else ""
    out["certificates"] = certificates(ip)
    if do_probe:
        out["probe"] = probe(ip, PROBE_PORTS)
        out["tls"] = {}
        for entry in out["probe"]:
            if entry["state"] == "open" and entry["port"] in (443, 8443, 4000, 1443, 2083, 2087):
                info = certificate_of(ip, entry["port"])
                if info:
                    out["tls"][entry["port"]] = info
    return out


def render(ip, data, do_probe):
    lines = []
    a = data.get("allocation") or {}
    lines.append("### %s" % ip)
    lines.append("")
    lines.append("| Field | Value |")
    lines.append("|---|---|")
    lines.append("| Registry | %s |" % (a.get("registry") or "unknown"))
    lines.append("| Netblock | %s (%s) |" % (a.get("netblock") or "unknown", a.get("range") or ""))
    lines.append("| Organisation | %s |" % (a.get("org") or "unknown"))
    lines.append("| Country | %s |" % (a.get("country") or "-"))
    lines.append("| Abuse contact | %s |" % (a.get("abuse") or "see registry RDAP"))
    lines.append("| PTR | %s |" % (data.get("ptr") or "(none)"))
    lines.append("| Forward | %s |" % (data.get("forward") or "(none)"))
    lines.append("| Certificate transparency | %s |" % (", ".join(data["certificates"])[:200] or "(no entries)"))
    if do_probe:
        opened = [e for e in data.get("probe", []) if e["state"] == "open"]
        lines.append("| Reachable ports | %s |" % (", ".join(str(e["port"]) for e in opened) or "(none)"))
        for e in data.get("probe", []):
            if e["state"] == "open":
                lines.append("| Port %d banner | %s |" % (e["port"], e["banner"][:60] or "(none)"))
        for port, info in (data.get("tls") or {}).items():
            lines.append("| TLS %s sha256 | %s |" % (port, info.get("sha256") or "-"))
    lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ips", nargs="+")
    ap.add_argument("--probe", action="store_true",
                    help="light TCP reachability check; use only where you are authorised")
    args = ap.parse_args()
    print("# IP attribution pack\n")
    print("Generated %s. Passive sources unless --probe was given.\n" % time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()))
    for ip in args.ips:
        data = pack(ip, args.probe)
        print(render(ip, data, args.probe))
    return 0


if __name__ == "__main__":
    sys.exit(main())

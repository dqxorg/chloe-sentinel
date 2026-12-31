# External assessment probes

The measurement scripts behind the external black-box assessment. Each one is
read-only: it connects, it may send a handshake or a request, and it never
changes the state of the target. Run them only against addresses you are
authorised to assess.

| Script | What it establishes |
|---|---|
| `01-silent-port-baseline.py` | For each silent port: whether anything is sent unsolicited, how many bytes are tolerated before the peer closes, and how the close presents. Also the TLS attempt with and without SNI. |
| `02-tls-variants.py` | Whether a proper TLS handshake with any SNI, TLS version or ALPN combination gets a ServerHello and a certificate. |
| `03-protocol-matrix.py` | The protocol matrix: SSH, HTTP/1.0 and 1.1, the HTTP/2 preface, CONNECT, the HAProxy PROXY header in both forms, Redis, memcached, PostgreSQL, MongoDB, Kafka, and a length-prefixed frame. Records the exact response bytes and the close timing for each. |
| `04-frame-limit.py` | The framing of a length-prefixed service: which header values are accepted, whether the first byte matters, whether the length is big-endian, and what happens when the promised body is delivered. |
| `05-frame-limit-and-bodies.py` | The exact ceiling of the frame length, and whether any real request body is accepted inside the frame. |
| `06-protocol-tolerance-sweep.py` | The tolerance sweep: for each candidate first-bytes pattern, send the length header followed by the pattern, and record whether the service tolerates the body (keeps the connection open) or rejects it (closes within milliseconds). A tolerated pattern is the start of a valid frame. |
| `07-tls-record-framing.py` | Whether the body the service wants is a TLS record: a real ClientHello from the local TLS stack, correctly wrapped in a record, with and without the length prefix, in TLS 1.2 and 1.3, plus truncated variants. |
| `08-incremental-validation.py` | Whether the service validates the body as it arrives or only when it is complete. If it validates only at completion, no partial-body trick can find the accepted first byte. |
| `watch.py` | The recurring part: measures a set of addresses, writes a timestamped snapshot, and diffs it against the previous one so a change is visible - a port that opened, a banner that changed, a reverse name that moved, an address that went quiet. Exits 1 when something changed. |

## Watching instead of assessing once

```bash
python3 scripts/assessment/watch.py \
    --state data/watch/bahan \
    --addresses 93.185.162.24,101.99.91.180,8.222.202.201
```

The first run writes the baseline. Every later run compares against it and
prints what changed; the exit status is 1 when something did, so a cron job
or a systemd timer can raise the change:

```
17 3 * * * cd /home/netra/chloe-sentinel && \
  python3 scripts/assessment/watch.py --state data/watch/bahan \
    --addresses 93.185.162.24,101.99.91.180,8.222.202.201 \
  >> data/logs/watch.log 2>&1
```

Keep the state directory with the engagement records, not in the repository.

## Running them

Each script takes the target as an argument where it is not already pinned:

```bash
python3 scripts/assessment/06-protocol-tolerance-sweep.py 1443
python3 scripts/assessment/04-frame-limit.py
```

The scripts default to the addresses used during the assessment that produced
this directory; edit the constant at the top of a script before running it
against anything else.

## Reading the output

Every script prints one line per measurement with the verdict, the bytes
received and the timing. The vocabulary:

| Verdict | Meaning |
|---|---|
| `OPEN` / `TOLERATED` | the peer accepted what was sent and is waiting for more |
| `FIN` | the peer closed cleanly, having sent nothing back |
| `RST` | the peer reset the connection |
| `data(...)` | the peer sent bytes; they are printed in hex |

A measurement taken from one network path is a hypothesis. Take it from two
before it becomes a finding: an egress proxy and a direct path can disagree,
and only the disagreement is interesting.

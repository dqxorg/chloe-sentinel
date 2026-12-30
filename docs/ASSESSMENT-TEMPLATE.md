# External Black-Box Assessment — report template

Use this for an external, black-box assessment of one or more addresses or
hostnames that the client does not own the software of, or does not want us
to touch beyond reading. It is deliberately short: a client reads the summary
and the findings table, and everything else exists to make those two defensible.

Fill in the sections; delete what does not apply. Keep the discipline in
section 8 — it is what separates this from a scan report.

---

## 1. Header

```
Client:            <name>
Target:            <addresses and hostnames>
Type:              External, black-box, read-only
Dates:             <from - to>
Classification:    client confidential
Reference:         <ticket or case id>
```

## 2. Summary

One paragraph: what was assessed, what was found, and what the client should
do about it. Then the findings table and one line per finding. State plainly
what was **not** determined, because a reader who assumes coverage that does
not exist will make a worse decision than one who knows the boundary.

```
| Finding | Severity | Status |
|---|---|---|
| A-1 <one line> | <severity> | Confirmed |
```

## 3. Scope and method

- **In scope:** the exact targets, and the statement that nothing else was
  contacted.
- **Method:** the techniques used, and the techniques deliberately not used.
- **Vantage points:** how many, and from where. Every behavioural claim must
  be reproducible from more than one path, or it is stated as an artefact of
  one path.
- **Authorisation:** the reference under which the work was done, and who
  accepted it.

## 4. Findings

For each finding:

```
### A-<n> · <short title> — <severity>

<one sentence: what is true, and why it matters>

| Test | Result |
|---|---|
| <the test that was run> | <the measured outcome> |

**Evidence.** <what was captured, where it lives, how to re-check it>
**Why it matters.** <the risk, in the client's terms>
**Classification.** <CWE where it applies, otherwise "not applicable">
```

Severity is set by consequence for the client, not by how interesting the
finding is:

| Severity | Use when |
|---|---|
| Critical | Direct, demonstrated compromise or immediate path to it |
| High | A working exploitation path, or a credential or key that is exposed and usable |
| Medium | A real weakness with a plausible exploitation path that was not completed |
| Low | Exposure, hardening or hygiene issues with limited direct consequence |
| Informational | Facts the client needs for a decision, with no severity of their own |

## 5. What was not determined

The section that protects the client from over-reading the report. State each
gap plainly: what is unknown, why it is unknown, and what would close it.

- Identification of a service whose protocol could not be recognised — name
  what was tried and what would close it.
- Attack surface that could not be reached — say why (no UDP path, silent
  host, no vantage outside ours).
- Anything about systems outside the scope — say that the evidence lives
  there.
- Identity — an address identifies a machine, not a person. If the client
  wants a name, say what is required (provider records, legal process).

## 6. Intelligence annex

Allocation, naming and exposure per target, as a table. Include the provider
and abuse contact, the PTR, certificate transparency, and the behavioural
fingerprint in one line per target. This is the part that survives the
engagement and can be reused.

```
| Target | Allocation | Organisation | PTR | Certificate transparency | Behaviour |
```

## 7. Recommendations

Ordered by what the client should do first. Each recommendation says who
acts: the client, the provider, or us.

1. Containment — the specific entries, at the specific layer, and what not
   to block along with them.
2. Escalation — which provider, with which attached artefact, and what the
   provider will do with it.
3. Detection — the rule, the rule's evidence, and where it runs.
4. Watching — the cadence and the change that should raise an alert.
5. What we will not claim, stated as a recommendation, so it is not
   re-litigated internally.

## 8. Discipline

The rules that make the report hold up.

- **Every claim states its evidence.** A behaviour claim without the
  measurement that established it is not a finding, it is an opinion.
- **Separate the observation from the interpretation.** "The listener answers
  every path with Go's default 404" is an observation. "The service is
  unconfigured" is an interpretation and must be labelled as one.
- **One confidence value per field, not one for the whole finding.** What is
  certain and what is believed are different statements.
- **A negative result is a result.** "Nothing answered on 2,598 ports over
  two transports" is a finding with a stated limitation, not a gap to be
  quietly omitted.
- **Scope is enforced in the platform, and the platform's own audit proves
  it.** Quote the number of connection decisions and the hosts contacted.
- **Never name a person from an address.** The provider's records, under
  legal process, identify an operator. A report that names someone on this
  basis is wrong even when it is right.
- **Say when a target might be shared hosting.** Blocking an address that
  belongs to an innocent tenant is a collateral action, and it is the client's
  call to make with that in hand.

## 9. Evidence index

| Evidence | Where it lives | How to re-check |
|---|---|---|
| Connection decisions (host, port, decision, timestamp) | Platform traffic store, per task | `GET /api/tasks/<id>/egress` |
| Request and response bodies | Platform traffic store | `GET /api/traffic`, `traffic_search` |
| Findings with proof | Platform findings table | `GET /api/tasks/<id>` |
| Detection rules | `data/mesh-intel/*.rules.json` | `control/cmd/intel-rules` in the mesh repo |
| Intelligence records | `data/mesh-intel/*.json` | `scripts/ip-attribution-pack.py` |
| Measurement scripts | `data/` | as committed |

Keep the client's records out of the source repository. The repository holds
the method and the tooling; the instance holds the client's data.

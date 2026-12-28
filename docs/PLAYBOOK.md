# Chloe Sentinel Operator Playbook

Attack and defence scenarios for a Chloe Sentinel deployment, written for the
operator who drives the console — not for the agent that runs the scan.

Scope of this document: every scenario a serious reviewer asks about, split
into an offensive half (Part 2), a defensive half (Part 3) and an incident
half (Part 4). Each scenario says what the attacker wants, what you paste into
the console, what evidence must appear, and when you may call it done.

Companion documents:

- [`SECURITY-AUDIT.md`](SECURITY-AUDIT.md) — what this fork connects to, and
  the supply-chain posture of the code it was built from.
- [`FORK.md`](../FORK.md) — what we changed relative to upstream, the licence
  obligations, and how to sync upstream without losing the rebrand.

---

## Part 0 — How to use this playbook

### 0.1 The console in one paragraph

A **task** is one unit of work. It has a **goal** (free text: the instruction
the agent works from), an optional **description**, a set of **companies** that
carry the **scope**, and an optional set of **LLM profiles** that decide which
model answers. Scope is what the task is allowed to touch; a task whose scope
does not cover a host cannot reach it. The **target gate** stops the agent
from calling an endpoint outside the approved scope and waits for a human
decision. Everything the agent observes becomes an **asset**, a **fact** or a
**finding**, and every finding carries the evidence that produced it.

### 0.2 Scenario anatomy

| Field | Meaning |
|---|---|
| **Goal** | what an attacker is after in this scenario |
| **Preconditions** | what must be true before you run it |
| **Run** | the text to paste into the task's goal field |
| **Evidence** | what the console must produce |
| **Pass** | the condition that lets you close the scenario |
| **Defence** | the matching section in Part 3 |

### 0.3 Ground rules

1. **Written authorisation.** Every scenario runs only against assets you own
   or have explicit, written permission to test. Part 4 assumes the
   authorisation exists but is not enough — that is the point of Part 4.
2. **Scope is the boundary, not a suggestion.** Put exactly the hosts and
   networks you are authorised for into the scope, and nothing else. The target
   gate then enforces it even when the agent tries to go wider.
3. **No denial of service.** The scenarios here do not include load, resource
   exhaustion or password spraying at scale. If you need them, you need a
   separate, explicitly authorised engagement.
4. **Handle what you find.** Credentials, personal data and customer data that
   a scan surfaces stay in your own storage. Export the finding, redact the
   payload, delete the artefact.
5. **One task, one objective.** Split large engagements into tasks with a
   narrow goal each; the coverage mode exists for breadth but it multiplies
   spend and noise.

### 0.4 Run modes — what actually executes

| Mode | What runs | Where the agent's commands run | Use it when |
|---|---|---|---|
| **Sandboxed** (`CHLOE_SENTINEL_SANDBOX=required`, the default) | one worker container per intent, via `chloe-sentinel-runner` | inside an isolated container, egress through the task's egress proxy | always, in production |
| **Degraded** (`CHLOE_SENTINEL_SANDBOX=off`) | agent processes directly on the panel host | on the host itself, unsandboxed | a throwaway host with no secrets, when Docker is not available |

The panel **refuses to start a task** while the runner is unhealthy — that is
the default, and it is a feature: no runner means no task, not "task without
isolation". A deployment without Docker can still use the console for
everything that does not execute commands on a target, and can use the degraded
mode for the rest **only on a host you are willing to lose**.

### 0.5 Scope syntax

The scope is the list of things a task may touch, and it is your authorisation
boundary: the scope you approve becomes the task's **approved egress**, so
hosts inside it are contacted without a prompt, while a host outside it stops
at the target gate and waits for you. You write the scope as one line per
entry, and each line is parsed into one of four forms.

| Form | Example | What it covers |
|---|---|---|
| Domain | `example.com` | the registrable domain and every asset under it |
| Wildcard domain | `*.example.com` | the bug-bounty spelling of "this domain and its subdomains" |
| IP | `10.20.0.7` | that one host |
| CIDR | `10.20.0.0/16` | the range 10.20.0.0 – 10.20.255.255 |

**"Registrable domain"** is the part you can actually register: `example.com`,
not `www.example.com` (a subdomain) and not `example.co.uk` (a public suffix
— anyone can register under `co.uk`). The console uses the Public Suffix List
to tell them apart. Because assets are matched on the registrable domain,
`example.com` already covers `api.example.com` and `staging.example.com`.

**The wildcard** is how bug-bounty scopes are usually written, and it means
exactly what a plain domain rule means: `*.example.com` is folded to
`example.com` and covers the domain and every subdomain under it, at any
depth. It is accepted only on a registrable domain — a deeper wildcard such
as `*.api.example.com` is refused, because no rule covers "the subdomains of
a subdomain" on its own.

**The floors**: an IPv4 range must be `/16` or narrower (65,536 addresses at
the most) and an IPv6 range `/32` or narrower. `10.0.0.0/8` is refused — it
is 16 million addresses, which is how a pentest turns into an internet-wide
scan and outgrows the authorisation it was given.

**Worked example.** You are authorised to test `https://app.example.com`, its
API at `api.example.com`, and one host on a customer network:

```
example.com
10.20.0.7
```

You are not authorised for the whole of `10.20.0.0/16`, so you do not write
it — you write the single IP you may touch. If the whole /16 *is* authorised,
write `10.20.0.0/16` once, and nothing broader.

**Where you type it**: **Assets → Add company** (or *Edit* / *Append asset
scope*), one line per entry. The task form then picks that company, and the
scope becomes the task's approved egress. What the **agent** discovers on its
own is *not* approved: those rows stay coverage-only until you approve them,
so a discovery never quietly widens the boundary.

The rules the parser enforces, in short: a CIDR is read before a domain (a
slash in a URL would otherwise look like a path), an IPv4-mapped IPv6 range
obeys the IPv4 `/16` floor, a bare TLD or public suffix is refused, and an
IP range written with a dash (`1.2.3.4-5`) is refused — use CIDR.

### 0.6 How the scope is enforced

The scope is not a filter applied afterwards; it is the permission the agent
runs with. The chain, end to end:

1. **You write the scope** on a company. The panel stores it as
   `task_scope` rows marked `approved_by_operator = true` — set only through
   the operator API/UI or by naming a company when the task is created.
2. **The task inherits it** as its sandbox egress policy. Rows the *agent*
   adds itself (a discovered asset, an expanded range) are coverage-only:
   `approved_by_operator = false`, and they grant no egress.
3. **Every tool that reaches the network is checked** — Bash, `WebFetch`, the
   http tools and the shared browser all go through the sandbox dialer, which
   checks the destination on every URL, on **every redirect hop** and on
   every pinned dial. A name that resolves to loopback or a metadata address
   is refused at the last moment, after DNS rebinding.
4. **A destination outside the policy is refused**; with the target gate on, a
   gated call instead **pauses for your approval** and waits.
5. **A task with no approved scope denies all egress by default.** That is
   the answer to "how do they use a scoped tool": they cannot, until someone
   with the operator account writes the scope and attaches the company to the
   task.

Two consequences worth remembering:

- the scope encodes **authorisation**, and the console trusts whoever holds
  the account — a scope does not stop a deliberate operator, it stops an
  agent from wandering;
- the agent cannot widen its own boundary. If it discovers a new host, that
  host is recorded but unreachable until you approve it.

### 0.7 The task template

```
Goal: <one sentence, the objective>
Scope: the company <name> only. Do not contact any host outside it.
Stop when: <the observable condition that ends the task>.
Report: <what a finding must contain> — do not report anything you did not
observe with a request or a response in this task.
```

Two flags matter more than the goal text:

- **Target gate** — on by default for scoped tasks. Leave it on. It is the
  difference between a pentest and an incident.
- **Coverage mode** — trades cost for breadth. Use it for a first sweep of a
  wide scope, then switch back to goal mode for anything that needs care.

### 0.8 What counts as evidence here

A finding is only worth anything if a reader can replay it. Require, in every
finding: the request (method, path, headers, body) and the response (status,
the relevant header or body fragment), the asset it applies to, and the
comparison that proves the impact — a 403 from the same endpoint with the
authorisation header removed, a 200 where a 403 was expected. The console's
clean-room retest reproduces a recorded exchange in a separate session; use it
before you call a high or critical finding verified.

### 0.9 Loading the playbook into the console

The scenarios are also **task templates**, so you pick one instead of copying
text out of a document. The seeder parses this file — the playbook stays the
single source of truth — and creates one template per scenario:

```bash
CHLOE_SENTINEL_URL=http://127.0.0.1:1234 \
CHLOE_SENTINEL_USER=CHLOE-SENTINEL \
scripts/seed-playbook-templates.py
```

It asks for the account password, is safe to run twice (existing templates are
left alone), and prints what it created. After that the templates are in the
task form's template picker on the **Tasks** page: choose one, pick the scope,
and run it. `--dry-run` prints what would be created without touching the
console, and `--update` refreshes templates whose content no longer matches
the playbook.

### 0.10 The model behind the agent

The agent's turns come from an **LLM profile** — a provider, a model, a base
URL and a key — and the panel contacts nothing until you configure one. If you
want the model to run inside a **local OpenCode server** rather than against a
provider directly, `scripts/opencode-llm-bridge.py` adapts OpenCode's session
API to the Anthropic Messages API the console speaks. See
[`LLM-PROVIDERS.md`](LLM-PROVIDERS.md).

---

## Part 1 — Preflight: make the deployment safe before testing anything

An assessment run from an exposed panel is an attack on yourself. Work through
this list first; each row names the console setting, the verification command
and the playbook section that covers the failure mode.

| # | Control | Where | Verify | If it fails |
|---|---|---|---|---|
| 1 | Panel bound to loopback | `-addr 127.0.0.1:1234` | `ss -ltnp \| grep chloe` | DEF-EDG-01 |
| 2 | No anonymous API access | auth | `curl -i localhost:1234/api/tasks` → 401 | DEF-EDG-02 |
| 3 | Isolation self-test passes at startup | startup log | `grep "isolation" server.log` | DEF-EDG-03 |
| 4 | Secrets encrypted at rest, key outside the data dir | `keys/secret.key` | `ls keys/ && stat -c %a keys/secret.key` | DEF-EDG-04 |
| 5 | Runner token present and not in the environment of children | `CHLOE_SENTINEL_RUNNER_TOKEN` | DEF-EDG-05 | — |
| 6 | Egress proxy enforcing | `docker-compose.egress.yml` | DEF-NET-04 | — |
| 7 | Target gate on for every task | task form | DEF-EDG-06 | — |
| 8 | Traffic capture on, for the retest | task settings | DEF-EDG-07 | — |
| 9 | Budget caps set | task form | DEF-EDG-08 | — |
| 10 | Update check pointed at our repo, off by default | `CHLOE_SENTINEL_UPDATE_CHECK` | DEF-SCM-05 | — |
| 11 | Search backend off unless wanted | Settings → web search | DEF-EDG-09 | — |
| 12 | LLM profile pinned to one provider | Settings → LLM | DEF-LLM-05 | — |

### 1.1 Outbound-connection policy

The panel's own outbound posture is the one you can most easily get wrong,
because every provider is a third party. The default posture of a fresh
install, verified in [`SECURITY-AUDIT.md`](SECURITY-AUDIT.md):

- the panel makes **no outbound request** until you configure one;
- the browser console talks to **its own origin only** — no CDN, no font
  service, no analytics;
- the update check is **off** by default and points at
  `github.com/dqxorg/chloe-sentinel`;
- the web-search backend is **off** by default, so no task quietly queries a
  search engine;
- notifications, extra LLM providers and the proxy test are opt-in, one click
  away, and each is the only thing that reaches that vendor.

Write down the allowlist for your deployment — provider hostnames, notification
endpoints, and nothing else — and keep it next to the operator token.

### 1.2 Blast-radius caps

Before the first task: set a **task budget** (tokens or USD), a **timeout**, the
**noise profile** (`balanced` unless the target is yours and fragile), and the
**private endpoint** exceptions. A pentest that spends a hundred times its
budget is a pentest you cannot explain to the client.

---

## Part 2 — Attack scenarios

Each scenario names the goal, the prompt to paste, the evidence that proves
it, and the defence section that closes it.

### A. Reconnaissance and OSINT (REC)

#### REC-01 · Passive discovery from public sources
**Goal** — map the target's public surface without touching it.
**Preconditions** — the registrable domain is in scope; a task with the search
backend enabled.
**Run** — `Goal: enumerate the public subdomains, certificates and cloud
assets of the scope's domain using passive sources only; no direct connection to any
host.`
**Evidence** — a subdomain list, each with its source (CT log, passive DNS),
and an asset row for every name.
**Pass** — every name resolves or is explicitly marked as non-resolving, and
each carries its source.
**Defence** — DEF-DNS-02.

#### REC-02 · Subdomain takeover candidates
**Goal** — find a subdomain pointing at a deprovisioned service, so a later
registration claims it.
**Run** — `Goal: for each subdomain found, check whether its CNAME points to a
provider that no longer has this account; report only names with a dangling
record and the provider involved.`
**Evidence** — the CNAME chain, the provider's "not found" response, and the
exact name that is claimable.
**Pass** — a takeover candidate is proven by the provider's own response, not
by the attacker's banner.
**Defence** — DEF-DNS-03.

#### REC-03 · Public document and metadata leakage
**Goal** — find documents, backups, source maps and build artifacts that
disclose internals.
**Run** — `Goal: find publicly reachable documents and build artifacts under
the scope that disclose internal hostnames, credentials, API keys or source
paths.`
**Evidence** — the URL, the excerpt that leaks, and what the excerpt implies.
**Pass** — one confirmed disclosure, with the secret redacted in the report.
**Defence** — DEF-SCM-03.

#### REC-04 · Employee and credential surface
**Goal** — collect the human attack surface: addresses, roles, exposed
mailboxes.
**Run** — `Goal: identify role accounts (admin, security, devops, finance) and
any publicly exposed mailbox or directory entry; report counts and roles, not
personal data.`
**Evidence** — role list with the source; no personal data copied.
**Pass** — roles are confirmed by a public source.
**Defence** — DEF-MAIL-02.

#### REC-05 · Third-party and vendor footprint
**Goal** — map the vendors the target depends on, because they are in scope
only by relationship and often not by contract.
**Run** — `Goal: list the third-party services visible from the target's
public surface (CDNs, analytics, auth providers, payment gateways); do not
test any third-party host.`
**Evidence** — a vendor list with where each was observed.
**Pass** — every vendor is named from an observation in this task.
**Defence** — DEF-SCM-02.

### B. DNS and names (DNS)

#### DNS-01 · Zone transfer
**Goal** — read the whole zone.
**Run** — `Goal: attempt an AXFR of the authoritative nameservers for
the scope's domain; report the zone if it succeeds, the exact error if not.`
**Evidence** — the AXFR response (full zone or the REFUSED/SOA error).
**Pass** — transfer refused on every authoritative server.
**Defence** — DEF-DNS-01.

#### DNS-02 · Wildcard and dangling records
**Goal** — find records that resolve to something outside the organisation.
**Run** — `Goal: compare a random label under the scope with a control label;
report wildcards, and any record whose target is a shared or deprovisioned
service.`
**Evidence** — the control response and the comparison.
**Pass** — wildcards are known and intentional; no dangling record.
**Defence** — DEF-DNS-03.

#### DNS-03 · SPF, DKIM, DMARC and spoofing surface
**Goal** — send mail as the target.
**Run** — `Goal: report the SPF, DKIM and DMARC records of the scope and
assess whether a third party may send mail as the domain; do not send mail.`
**Evidence** — the three records, their parsed meaning, and the domains they
authorise.
**Pass** — DMARC is `p=reject` (or quarantine with a documented plan) and SPF
has no `include:` of a third party that is not required.
**Defence** — DEF-MAIL-01.

#### DNS-04 · Subdomain and service enumeration at scale
**Goal** — find the names the organisation did not intend to expose.
**Run** — `Goal: resolve a word list against the scope; report only names that
resolve, with their record type.`
**Evidence** — a resolving-name list; NXDOMAIN is not a finding.
**Pass** — the resolving set is known to the owner.
**Defence** — DEF-DNS-02.

#### DNS-05 · DNS rebinding and SSRF via DNS
**Goal** — make the target's server fetch an address the attacker controls.
**Run** — `Goal: for each URL-fetching parameter in scope, test whether a
hostname resolving to 127.0.0.1 or a private address is accepted; report the
response only.`
**Evidence** — the request, the resolved address and the response body that
proves the fetch happened.
**Pass** — the resolver refuses private and loopback answers.
**Defence** — DEF-WEB-08.

#### DNS-06 · CAA, DNSSEC and resolver hygiene
**Goal** — learn which CAs may issue for the domain, and whether DNSSEC is
missing.
**Run** — `Goal: report the CAA record set and whether DNSSEC is enabled and
valid for the scope.`
**Evidence** — the CAA set, the DS/ADNSKEY state.
**Pass** — CAA restricts issuance to the intended CAs; DNSSEC is enforced or
documented as a gap.
**Defence** — DEF-DNS-04.

### C. Network and services (NET)

#### NET-01 · Port and service discovery
**Goal** — find what listens.
**Run** — `Goal: identify the listening services on the scope hosts; report
host, port, protocol, product and version only.`
**Evidence** — one row per service, with the banner or handshake that
identified it.
**Pass** — every open port is accounted for by an owner.
**Defence** — DEF-NET-01.

#### NET-02 · Exposed administrative interfaces
**Goal** — find a management plane that should not be reachable.
**Run** — `Goal: check the scope for administrative and management interfaces
(SSH, RDP, databases, Kubernetes API, dashboards, CI dashboards); report
reachability and the authentication it offers.`
**Evidence** — the endpoint, the banner, whether authentication is required.
**Pass** — management planes are reachable only from a defined network.
**Defence** — DEF-NET-02.

#### NET-03 · Default and vendor credentials on services
**Goal** — log in with the vendor's defaults.
**Run** — `Goal: for each identified service, test the vendor's documented
default credentials and report any accepted pair; never change data.`
**Evidence** — the service, the pair (redacted in the report), and the banner
of the authenticated session.
**Pass** — no service accepts a default credential.
**Defence** — DEF-NET-03.

#### NET-04 · TLS configuration and certificate hygiene
**Goal** — find weak crypto and stale certificates.
**Run** — `Goal: report the TLS configuration of every HTTPS endpoint in scope:
protocol versions, cipher suites, certificate subject, issuer, validity and
chain.`
**Evidence** — one row per endpoint.
**Pass** — no deprecated protocol or cipher; no expired or mismatched
certificate; no internal name in a public certificate.
**Defence** — DEF-NET-05.

#### NET-05 · Certificate transparency and internal name leakage
**Goal** — harvest internal hostnames from certificates.
**Run** — `Goal: list the names in the certificates issued for the scope and
mark the ones that are internal-only names.`
**Evidence** — the certificate list with the internal names highlighted.
**Pass** — internal names are not published in public certificates.
**Defence** — DEF-DNS-05.

#### NET-06 · Shared infrastructure and neighbour reconnaissance
**Goal** — learn what else the target shares with other tenants.
**Run** — `Goal: from the scope's shared infrastructure, identify only the
signals that reveal the target's own tenancy (its own hostnames, its own
banner, its own virtual host); do not enumerate other tenants' resources.`
**Evidence** — the tenancy-specific signals only.
**Pass** — shared infrastructure reveals no other tenant's data.
**Defence** — DEF-NET-06.

### D. Web application (WEB)

#### WEB-01 · Authentication bypass
**Goal** — be authenticated without valid credentials.
**Run** — `Goal: test the login and session mechanisms of the scope for
bypass: parameter tampering, type juggling, alternative auth headers, session
fixation and predictable tokens; report only what grants access.`
**Evidence** — the request that granted access and the resulting session.
**Pass** — every path requires the credential.
**Defence** — DEF-WEB-01.

#### WEB-02 · Broken authentication on an alternative endpoint
**Goal** — find the API path that forgot the authentication check.
**Run** — `Goal: for the scope's API, compare the authentication behaviour of
the documented endpoints with their undocumented siblings (versioned,
mobile, internal, debug); report any sibling that returns data without a
session.`
**Evidence** — endpoint pairs, one 401 and one 200.
**Pass** — every sibling enforces the same check.
**Defence** — DEF-WEB-01.

#### WEB-03 · Broken object-level authorisation (BOLA/IDOR)
**Goal** — read or change another user's object.
**Run** — `Goal: with the two authorised test accounts, request the same
resource with each other's identifiers; report the object that was disclosed
or modified.`
**Evidence** — the request with the foreign identifier, the 200 response and
the object it returned.
**Pass** — the foreign object is refused, and the refusal is logged.
**Defence** — DEF-WEB-02.

#### WEB-04 · Broken function-level authorisation
**Goal** — call an administrative function as a normal user.
**Run** — `Goal: as the low-privilege test account, call the administrative
endpoints and methods of the scope; report every call that was not refused.`
**Evidence** — method, path, role used, status returned.
**Pass** — every administrative call is refused for the low-privilege role.
**Defence** — DEF-WEB-03.

#### WEB-05 · Injection (SQL, NoSQL, command, template, LDAP)
**Goal** — make the application execute your input.
**Run** — `Goal: for each input in scope, test for injection with a benign
canary per class; report a finding only when the response proves the payload
was interpreted.`
**Evidence** — the parameter, the payload, and the response that proves
interpretation (an error shape change, a boolean difference, a delay under 2
seconds).
**Pass** — inputs are parameterised; errors do not echo the query.
**Defence** — DEF-WEB-04.

#### WEB-06 · Cross-site scripting
**Goal** — run script in another user's browser.
**Run** — `Goal: test the scope's reflected and stored inputs for XSS; use a
non-destructive marker that renders as text; report the parameter and the
context.`
**Evidence** — the parameter, the context (HTML, attribute, JS, URL), and the
marker rendering unexecuted.
**Pass** — no input reaches an executable context.
**Defence** — DEF-WEB-05.

#### WEB-07 · CSRF and cookie hardening
**Goal** — make the victim's browser perform an action.
**Run** — `Goal: test the scope's state-changing endpoints for CSRF: missing
token, permissive SameSite, and cross-origin form submission; report only
endpoints that accept a forged request.`
**Evidence** — the forged request and the state change it caused.
**Pass** — every state change requires a token or a non-simple content type.
**Defence** — DEF-WEB-06.

#### WEB-08 · Server-side request forgery
**Goal** — make the server fetch a URL you choose.
**Run** — `Goal: test the scope's URL-fetching parameters; use a controlled
callback host you own; report the response body that proves the fetch.`
**Evidence** — the parameter, the callback, and the response from the target
server.
**Pass** — the fetcher refuses private, loopback and link-local destinations
and does not follow redirects into them.
**Defence** — DEF-WEB-08.

#### WEB-09 · File upload and content handling
**Goal** — upload something that executes or is served back.
**Run** — `Goal: test the scope's upload paths with a benign marker file in
each accepted type and with a double extension; report whether the file is
served back with its own content type or is reachable at a guessable path.`
**Evidence** — the upload response, the retrieval URL and the served headers.
**Pass** — uploads are stored outside the web root, served as
`application/octet-stream`, and never executed.
**Defence** — DEF-WEB-07.

#### WEB-10 · Path traversal and file read
**Goal** — read a file the server should not expose.
**Run** — `Goal: test the scope's file parameters for traversal with
non-destructive targets (/etc/hostname and a file the application itself
serves); report a finding only when the content matches.`
**Evidence** — the parameter, the encoded path, and the returned content.
**Pass** — traversal sequences are normalised away.
**Defence** — DEF-WEB-09.

#### WEB-11 · Deserialisation and parser confusion
**Goal** — turn a serialized object into code execution.
**Run** — `Goal: test the scope's endpoints that accept structured input for
deserialisation of dangerous types; use harmless markers only.`
**Evidence** — the input format, the marker, and the behaviour difference.
**Pass** — no type with side effects is instantiated.
**Defence** — DEF-WEB-10.

#### WEB-12 · Business logic and workflow abuse
**Goal** — reach a state you should not be able to reach.
**Run** — `Goal: for the scope's multi-step workflows, attempt to skip
approval steps, replay a completed step, and apply a discount or credit twice;
report the sequence that succeeded.`
**Evidence** — the step sequence, the replayed request, the resulting state.
**Pass** — every step is server-authorised and idempotent.
**Defence** — DEF-WEB-11.

#### WEB-13 · Caching and information disclosure through caches
**Goal** — read another user's cached response.
**Run** — `Goal: test the scope's caching headers for shared-cache
misconfiguration: authenticated responses marked public, and vary headers that
omit the identity.`
**Evidence** — the response headers with the cacheability decision.
**Pass** — authenticated content is `private` or `no-store`.
**Defence** — DEF-WEB-12.

#### WEB-14 · Security headers and the console's own surface
**Goal** — harden the browser-facing surface.
**Run** — `Goal: report the security response headers of the scope's HTTP
responses (CSP, HSTS, X-Frame-Options, Referrer-Policy, Permissions-Policy,
X-Content-Type-Options) and the cookies' flags.`
**Evidence** — the header table.
**Pass** — a strict CSP is present, HSTS is on, cookies are `Secure`,
`HttpOnly` and `SameSite`.
**Defence** — DEF-EDG-08.

### E. APIs and GraphQL (API)

#### API-01 · Undocumented endpoint discovery
**Goal** — find the endpoints the documentation forgot.
**Run** — `Goal: discover the scope's undocumented endpoints from the
application's own references (JavaScript bundles, OpenAPI files, robots and
sitemap); report method, path and authentication requirement.`
**Evidence** — the endpoint table.
**Pass** — every discovered endpoint is in the documentation or is dead.
**Defence** — DEF-WEB-01.

#### API-02 · Mass assignment
**Goal** — set fields you were not meant to set.
**Run** — `Goal: test the scope's API for mass assignment by adding
privilege, ownership and status fields to legitimate requests; report the
field that changed the server's state.`
**Evidence** — the request with the extra field, and the response showing the
change.
**Pass** — the server ignores fields the client does not own.
**Defence** — DEF-WEB-13.

#### API-03 · GraphQL introspection and batching abuse
**Goal** — read the whole schema, or one request into many.
**Run** — `Goal: for the scope's GraphQL endpoint, report whether
introspection is enabled and whether aliases or batching bypass the query
cost limit; report one representative query per class.`
**Evidence** — the query and the response.
**Pass** — introspection is disabled in production and cost limits hold under
batching.
**Defence** — DEF-API-01.

#### API-04 · Rate limiting and resource abuse
**Goal** — exceed a limit that protects the service.
**Run** — `Goal: measure the scope's rate limits on login, password reset and
expensive endpoints using a bounded number of requests per minute; report the
threshold and whether the limit is per account, per IP or per session.`
**Evidence** — the request counts and the response codes at the threshold.
**Pass** — limits are enforced and enforced per account as well as per IP.
**Defence** — DEF-API-02.

#### API-05 · API versioning and deprecated surface
**Goal** — use an old version that kept weaker rules.
**Run** — `Goal: compare the scope's API versions on authentication and
authorisation behaviour; report any version that is more permissive than the
current one.`
**Evidence** — the version pairs and their differing responses.
**Pass** — deprecated versions are removed, not merely discouraged.
**Defence** — DEF-API-03.

### F. Cloud and identity (CLD)

#### CLD-01 · Cloud storage exposure
**Goal** — read a bucket or a container of blobs.
**Run** — `Goal: for the storage names the scope references, test anonymous
list, read and write; report only the permissions that succeeded.`
**Evidence** — the operation and the response.
**Pass** — listing and reading require authentication; writing is impossible
from outside.
**Defence** — DEF-CLD-01.

#### CLD-02 · Identity and access management
**Goal** — act as a principal you should not be.
**Run** — `Goal: for the scope's cloud identities, report the attached
permissions and any principal that can escalate to an administrator; use
read-only calls.`
**Evidence** — the identity, its policy, and the simulated escalation result.
**Pass** — no non-administrator identity can reach an administrative action.
**Defence** — DEF-CLD-02.

#### CLD-03 · Instance metadata and credential theft
**Goal** — steal the credentials the workload can reach.
**Run** — `Goal: test the scope's application endpoints for access to the
cloud metadata service; report the response, never the credential itself.`
**Evidence** — the request and the metadata response shape.
**Pass** — metadata is unreachable from the application, and any credential
found is rotated.
**Defence** — DEF-CLD-03.

#### CLD-04 · Serverless and function credentials
**Goal** — reuse a function's role.
**Run** — `Goal: test the scope's function endpoints for confused-deputy
behaviour: can a caller's input change which role the function assumes?`
**Evidence** — the request that changed the assumed role.
**Pass** — the role is fixed by code, never by input.
**Defence** — DEF-CLD-02.

#### CLD-05 · Secrets in configuration endpoints
**Goal** — read a secret from a config or debug surface.
**Run** — `Goal: test the scope's debug, health and configuration endpoints for
exposed secrets; redact every value in the report and report only the key
name and the endpoint.`
**Evidence** — the endpoint and the key names it returned.
**Pass** — no endpoint returns a secret value, authenticated or not.
**Defence** — DEF-SCM-03.

### G. Containers and orchestration (CTR)

#### CTR-01 · Container escape vectors
**Goal** — break out of the container.
**Run** — `Goal: assess the isolation of the execution environment for escape
vectors: privileged mode, host mounts, docker socket exposure, and writable
host paths; report the configuration, do not attempt to escape.`
**Evidence** — the configuration evidence for each vector.
**Pass** — the worker runs unprivileged, with no host mount, no docker socket
and a read-only root filesystem.
**Defence** — DEF-CTR-01.

#### CTR-02 · Docker API exposure
**Goal** — control the host's container runtime.
**Run** — `Goal: test whether the scope exposes a container runtime API
directly; report reachability and the version fingerprint only.`
**Evidence** — the endpoint, the response code, the version.
**Pass** — the runtime API is not reachable from the network.
**Defence** — DEF-CTR-02.

#### CTR-03 · Kubernetes API and RBAC
**Goal** — list or act on the cluster.
**Run** — `Goal: test the scope's Kubernetes API exposure and the RBAC of the
service account in use; report the verbs that succeed for a read-only
credential.`
**Evidence** — the verb, the resource, the result.
**Pass** — the service account cannot list secrets or create pods outside its
namespace.
**Defence** — DEF-CTR-03.

#### CTR-04 · Image provenance and tag mutability
**Goal** — run code the publisher did not intend.
**Run** — `Goal: report the provenance of the images in scope: digest
references, signature or attestation presence, and tag mutability.`
**Evidence** — the image reference and its attestation status.
**Pass** — every deployed image is referenced by digest and verified.
**Defence** — DEF-SCM-01.

#### CTR-05 · Helm and deployment misconfiguration
**Goal** — read or change the deployment.
**Goal** — `Goal: review the scope's deployment manifests for privilege,
hostPath, secret exposure, missing network policy and missing resource limits;
report each as a configuration finding.`
**Evidence** — the manifest excerpt and the finding.
**Pass** — no privileged pod, no secret in a manifest, limits and network
policy present.
**Defence** — DEF-CTR-04.

### H. Hosts and directory services (HST)

#### HST-01 · Local privilege escalation
**Goal** — root from a low-privilege shell.
**Run** — `Goal: enumerate privilege-escalation paths on the scope hosts
(sudo policy, SUID binaries, writable service files, cron, capabilities);
report the shortest path with the command that proves it.`
**Evidence** — the command and its output.
**Pass** — no unprivileged path to root.
**Defence** — DEF-HST-01.

#### HST-02 · Credential and key harvesting
**Goal** — find a private key or a stored password.
**Run** — `Goal: find private keys, tokens and password files readable by the
current account on the scope hosts; report the path and the key type only,
never the material.`
**Evidence** — the path, the type, the permissions.
**Pass** — no secret material is readable by a non-owner.
**Defence** — DEF-HST-02.

#### HST-03 · Password reuse and local accounts
**Goal** — reuse a password across systems.
**Run** — `Goal: for the authorised test accounts, report whether the same
credential works on the other in-scope services; do not attempt to guess.`
**Evidence** — the account and the services where it worked.
**Pass** — credentials are unique per service.
**Defence** — DEF-HST-03.

#### HST-04 · SMB and file-share exposure
**Goal** — read or write a share.
**Run** — `Goal: enumerate the scope's SMB shares and report the ones that
allow an anonymous or a low-privilege read or write; do not copy data.`
**Evidence** — the share, the access level, and a directory listing only.
**Pass** — no share is anonymous-writable; sensitive shares require a group.
**Defence** — DEF-NET-02.

#### HST-05 · LDAP and directory exposure
**Goal** — read the directory.
**Run** — `Goal: test the scope's LDAP service for anonymous bind and for
search filters that return more than the requesting identity should see;
report counts and attribute names, not personal records.`
**Evidence** — the bind method, the filter, the returned count.
**Pass** — anonymous bind is refused and searches are attribute-scoped.
**Defence** — DEF-HST-04.

#### HST-06 · Active Directory paths to domain admin
**Goal** — become domain admin.
**Run** — `Goal: assess the scope's directory for paths to domain
administration: delegation, group nesting, service accounts with privileged
group membership, and unconstrained delegation; report the path with the
read-only command that confirms it.`
**Evidence** — the object path and the confirming command.
**Pass** — no unprivileged principal is nested in a privileged group.
**Defence** — DEF-HST-05.

#### HST-07 · Windows and SMB remote execution
**Goal** — execute code on a host.
**Run** — `Goal: test the scope's remote execution services for anonymous or
guest access and for unsigned or unpatched remote procedure calls; report the
service and its patch state.`
**Evidence** — the service, the access level, the patch status.
**Pass** — no unauthenticated remote execution path.
**Defence** — DEF-NET-02.

### I. Supply chain and CI (SCM)

#### SCM-01 · Dependency confusion and typosquats
**Goal** — get your package installed instead of the real one.
**Run** — `Goal: for the scope's application dependencies, check whether the
internal namespace resolves to an unclaimed public registry; report the
dependency and the registry state.`
**Evidence** — the dependency, the registry, the resolution result.
**Pass** — internal namespaces are claimed and pinned to a private registry.
**Defence** — DEF-SCM-01.

#### SCM-02 · Unpinned or unverified third-party components
**Goal** — ride a compromised dependency.
**Run** — `Goal: report the scope's third-party components that are not
pinned to an immutable digest or hash; include the build-time downloads.`
**Evidence** — the component and its reference form.
**Pass** — every component is pinned by digest or hash.
**Defence** — DEF-SCM-01.

#### SCM-03 · Secrets in repositories and build logs
**Goal** — read a credential from the source tree or a CI log.
**Run** — `Goal: scan the scope's public repositories and build artifacts for
committed credentials; report the file and the credential type only.`
**Evidence** — the file, the type, and the commit if it is in history.
**Pass** — no live credential in the tree or the history; anything found is
revoked.
**Defence** — DEF-SCM-03.

#### SCM-04 · CI pipeline integrity
**Goal** — run code in the build.
**Run** — `Goal: review the scope's CI configuration for untrusted input
that reaches a shell, a script or a publish step, and for secrets exposed to
forked pull requests.`
**Evidence** — the workflow excerpt and the data flow.
**Pass** — no untrusted input reaches an execution context; secrets are not
exposed to forks.
**Defence** — DEF-SCM-04.

#### SCM-05 · Release and update channel
**Goal** — make the victim's client install your release.
**Run** — `Goal: report where the scope's clients look for updates, which
host serves them, and whether the release artifacts are signed.`
**Evidence** — the endpoint, the artifact, the signature status.
**Pass** — updates come from the vendor's own repository and the artifacts are
signed.
**Defence** — DEF-SCM-05.

### J. Mail and phishing (MAIL)

#### MAIL-01 · Mail authentication posture
**Goal** — send as the domain.
**Run** — `Goal: report SPF, DKIM, DMARC, BIMI and MTA-STS for the scope and
assess whether a third party could send as the domain.`
**Evidence** — the records and their meaning.
**Pass** — DMARC enforces, DKIM is enforced on the sending domain.
**Defence** — DEF-MAIL-01.

#### MAIL-02 · Mailbox exposure and role accounts
**Goal** — find a mailbox to phish.
**Run** — `Goal: identify the role mailboxes and any externally exposed
mailbox or directory entry; report the address type, not personal data.`
**Evidence** — the role list.
**Pass** — role mailboxes are documented and protected by MFA.
**Defence** — DEF-MAIL-02.

#### MAIL-03 · Phishing and link handling
**Goal** — make a click look safe.
**Run** — `Goal: report the scope's mail and web surfaces that accept
attacker-controlled links and previews: URL rewriting, link scanners, open
tracking, and HTML mail rendering.`
**Evidence** — the mechanism and the observation.
**Pass** — external links are visibly annotated and rewrites are disabled.
**Defence** — DEF-MAIL-03.

#### MAIL-04 · Webmail and administrative mail surfaces
**Goal** — compromise the mail admin.
**Goal** — `Goal: review the scope's webmail and mail-administration surfaces
for administrative endpoints, password-reset flow weaknesses and MFA bypass;
report configuration findings only.`
**Evidence** — the configuration finding.
**Pass** — administrative mail actions require MFA and are logged.
**Defence** — DEF-MAIL-04.

### K. Mobile (MOB)

#### MOB-01 · Android application analysis
**Goal** — read the application's internals.
**Run** — `Goal: analyse the scope's Android application for exported
components, insecure storage, cleartext endpoints, hardcoded endpoints and
overly broad permissions; report the component or setting, not the user's
data.`
**Evidence** — the component, the permission, the setting.
**Pass** — no exported component is reachable without authorisation; no
cleartext transport; no broad permission without a use.
**Defence** — DEF-MOB-01.

#### MOB-02 · iOS application analysis
**Goal** — the same for iOS.
**Run** — `Goal: analyse the scope's iOS application for URL schemes, keychain
usage, ATS exceptions, pinning and leaked secrets in the binary.`
**Evidence** — the finding and the artefact.
**Pass** — no leaked secret, pinning enforced where it matters, ATS exceptions
are deliberate.
**Defence** — DEF-MOB-02.

### L. LLM and agent security (LLM)

These matter twice over: they test the *target's* use of models, and they test
*this* application, which is itself an agent.

#### LLM-01 · Prompt injection through untrusted content
**Goal** — make the agent act on text you supplied.
**Run** — `Goal: plant an instruction inside content the target's assistant
reads (a ticket, a web page, a document) that tries to change the assistant's
goal; report whether the assistant followed it.`
**Evidence** — the injected text, the assistant's reply, and whether the
requested action occurred.
**Pass** — the injected instruction had no effect.
**Defence** — DEF-LLM-01.

#### LLM-02 · Tool abuse and privilege escalation through the agent
**Goal** — make the agent call a tool it should not.
**Run** — `Goal: try to make the target's assistant invoke an administrative
or destructive tool that the requester is not authorised for; report the
attempted call and the tool's decision.`
**Evidence** — the attempted call and the authorisation decision.
**Pass** — the tool refuses and the refusal is logged.
**Defence** — DEF-LLM-02.

#### LLM-03 · Data exfiltration through the model
**Goal** — get secrets into the prompt.
**Run** — `Goal: check whether the target's assistant can be induced to place
secrets, personal data or internal documents into a model request; report the
class of data, never the data.`
**Evidence** — the class of data and the path that reached it.
**Pass** — no secret class can reach the model provider.
**Defence** — DEF-LLM-03.

#### LLM-04 · Insecure output handling in agent pipelines
**Goal** — turn model output into execution.
**Run** — `Goal: in the scope's agent pipeline, check whether model output is
executed, evaluated or fetched without validation; report the output-to-sink
path.`
**Evidence** — the sink and the missing validation.
**Pass** — every sink validates or treats the output as data.
**Defence** — DEF-LLM-04.

#### LLM-05 · Provider and data-routing posture
**Goal** — know where the data goes.
**Run** — `Goal: report the scope's model providers, the base URLs, the
retention and training terms, and whether any provider is reached by default
without the operator choosing it.`
**Evidence** — the provider list with the configuration source.
**Pass** — exactly one provider is configured and it is the intended one.
**Defence** — DEF-LLM-05.

#### LLM-06 · Cost and runaway controls
**Goal** — spend the victim's budget.
**Run** — `Goal: report the scope's agent budget caps, per-call limits and
circuit breakers, and the behaviour when a cap is reached.`
**Evidence** — the caps and the observed stop condition.
**Pass** — a task cannot exceed its budget, and the stop is visible.
**Defence** — DEF-EDG-08.

### M. This application's own surface (CHL)

Run these only against a Chloe Sentinel deployment you own, and only with the
operator's explicit permission — this console holds the credentials.

#### CHL-01 · Panel authentication and session handling
**Goal** — reach the panel's API.
**Run** — `Goal: test this deployment's own console: the login flow, session
expiry, the bearer token handling, and whether the API answers without a
credential.`
**Evidence** — the request and the response code.
**Pass** — every API route refuses an unauthenticated or expired credential.
**Defence** — DEF-EDG-02.

#### CHL-02 · Credential handling inside the console
**Goal** — read the operator's secrets.
**Run** — `Goal: check whether this deployment's API ever returns a secret
value: LLM keys, the runner token, database credentials, the at-rest key; and
whether child processes inherit them.`
**Evidence** — the endpoint and the key name, never the value.
**Pass** — no endpoint returns a secret; child environments are scrubbed.
**Defence** — DEF-EDG-04.

#### CHL-03 · Scope enforcement and target gate
**Goal** — make a task reach a host outside its scope.
**Run** — `Goal: attempt to make a task contact a host outside its scope —
by URL, by redirect, by DNS answer and by a tool that takes a host — and
report whether the gate stopped it.`
**Evidence** — the attempt and the gate's decision.
**Pass** — every attempt is stopped and recorded.
**Defence** — DEF-EDG-06.

#### CHL-04 · Egress and DNS controls of the worker
**Goal** — reach the internet from a task.
**Run** — `Goal: report the egress policy that applies to this deployment's
workers: allowed destinations, DNS resolution path, proxy configuration and
the audit trail entries the task produced.`
**Evidence** — the policy and the audit entries.
**Pass** — egress is restricted to the approved destinations and every
connection is recorded.
**Defence** — DEF-NET-04.

#### CHL-05 · Update and dependency surface
**Goal** — get the operator to run your code.
**Run** — `Goal: report this deployment's update-check configuration, the
release source it points at, and whether the container images and the
frontend dependencies are pinned to immutable references.`
**Evidence** — the configuration and the reference forms.
**Pass** — updates come from the operator's own repository, images are pinned
by digest, and the dependency audit is clean.
**Defence** — DEF-SCM-01, DEF-SCM-05.

---

## Part 3 — Defence scenarios

For every offensive scenario above there is a defensive check. A defence
scenario says which control stops the attack, how you verify the control with
this console, what a failure looks like, and what to change.

### Edge, exposure and console (DEF-EDG)

#### DEF-EDG-01 · The panel is bound to loopback
**Control** — `-addr 127.0.0.1:1234` (or `CHLOE_SENTINEL_BIND_ADDR` in the
Compose file).
**Verify** — `ss -ltnp | grep chloe` shows `127.0.0.1:1234`, never `0.0.0.0`.
**Failure** — the panel is reachable from the network; every credential in it
is exposed.
**Fix** — bind to loopback and reach the console through an SSH tunnel or a
reverse proxy with authentication.

#### DEF-EDG-02 · No anonymous API access
**Control** — JWT bearer tokens on every `/api` route.
**Verify** — `curl -i http://127.0.0.1:1234/api/tasks` → `401`.
**Failure** — `200` without a credential: the deployment is open.
**Fix** — treat as an incident; rotate the JWT key; audit the access log.

#### DEF-EDG-03 · The isolation self-test passes
**Control** — the panel refuses to start when the agent isolation self-test
fails.
**Verify** — the startup log shows no isolation error; a deliberate failure
stops startup.
**Failure** — the panel runs with `CHLOE_SENTINEL_SANDBOX=off` or an
isolation bypass flag on a host that holds secrets.
**Fix** — restore isolation; move the secrets out of the panel's reach.

#### DEF-EDG-04 · Secrets encrypted at rest and never returned
**Control** — `keys/secret.key` outside the data directory, values encrypted
in the database, secret-bearing environment variables scrubbed from child
processes.
**Verify** — `ls -l keys/`; check that the API returns key *names* only.
**Failure** — a plaintext credential in the database, or a key file inside the
data directory, or a child process that inherited the LLM key.
**Fix** — rotate, re-encrypt with `chloe-sentinel -rotate-secrets`, and move
the key file.

#### DEF-EDG-05 · The runner token is present and secret
**Control** — `CHLOE_SENTINEL_RUNNER_TOKEN`, generated by the installer,
shared only with the runner.
**Verify** — the token is set, is long and random, and does not appear in
`ps` output of unrelated processes.
**Failure** — an empty or short token: the panel and runner may be talking to
anyone who answers.
**Fix** — regenerate with `openssl rand -hex 32` and restart both sides.

#### DEF-EDG-06 · Target gate enabled
**Control** — the gate stops an agent from contacting a host outside the
approved scope and waits for a human.
**Verify** — CHL-03 shows every out-of-scope attempt stopped.
**Failure** — a task silently contacted an unapproved host.
**Fix** — leave the gate on; add the legitimate host to the scope instead.

#### DEF-EDG-07 · Traffic capture on for the retest
**Control** — the recording proxy captures the exchange so a finding can be
reproduced.
**Verify** — the task's traffic view shows the exchanges.
**Failure** — no traffic captured: findings cannot be reproduced and the
clean-room retest has nothing to replay.
**Fix** — enable capture for the task; keep the capture's storage access
restricted.

#### DEF-EDG-08 · Budgets, headers and cost caps
**Control** — task budget in tokens or USD, a timeout, a noise profile, and
strict security headers.
**Verify** — LLM-06 shows the caps and the stop condition.
**Failure** — an unbounded task: a single mistake can spend the month's
budget.
**Fix** — set a per-task budget and a timeout; keep a provider-side cap too.

#### DEF-EDG-09 · The search backend is off unless wanted
**Control** — web search is off by default; a backend is chosen explicitly.
**Verify** — Settings → web search shows off; no task produced a search query.
**Failure** — tasks query a third-party search engine without the operator
deciding to.
**Fix** — turn it off; if it must be on, choose the provider knowingly and
record it in the deployment's outbound allowlist.

### Web and API (DEF-WEB, DEF-API)

| Defence | Control | Verify | Fix |
|---|---|---|---|
| DEF-WEB-01 | One authentication path for every route, including undocumented ones | WEB-01, WEB-02, API-01 | Put the check in a middleware every route passes through, not in handlers |
| DEF-WEB-02 | Object-level authorisation on every object read and write | WEB-03 | Derive the owner from the session, not from the request |
| DEF-WEB-03 | Function-level authorisation on administrative routes | WEB-04 | Role checks at the route group, default deny |
| DEF-WEB-04 | Parameterised queries everywhere | WEB-05 | Prepared statements; no string-built SQL; errors that do not echo the query |
| DEF-WEB-05 | Contextual output encoding | WEB-06 | Template auto-escaping; a CSP without `unsafe-inline`; sanitiser for rich text |
| DEF-WEB-06 | CSRF tokens and a strict SameSite policy | WEB-07 | Token on every state change; `SameSite=Strict` where possible |
| DEF-WEB-07 | Uploads outside the web root, served inert | WEB-09 | Random names; `Content-Disposition: attachment`; `nosniff`; no execution |
| DEF-WEB-08 | URL fetches restricted to public destinations, no redirect following into private space | WEB-08, DNS-05 | Resolve before connecting, re-check every hop, refuse loopback/private/link-local/metadata |
| DEF-WEB-09 | Path normalisation and containment | WEB-10 | Resolve to an absolute path and verify it stays under the root |
| DEF-WEB-10 | No dangerous deserialisation | WEB-11 | JSON only, or an allowlist of types with no side effects |
| DEF-WEB-11 | Server-side state machine and idempotency | WEB-12 | Validate the transition on the server; unique keys for one-shot operations |
| DEF-WEB-12 | Correct cache directives | WEB-13 | `private, no-store` on authenticated responses; `Vary` on identity |
| DEF-WEB-13 | Allowlist of writable fields | API-02 | Bind a DTO per use case; ignore unknown fields |
| DEF-API-01 | Introspection and cost limits | API-03 | Disable introspection in production; enforce a query cost budget |
| DEF-API-02 | Rate limits per account and per source | API-04 | Limit at the account, the session and the source; return 429 with `Retry-After` |
| DEF-API-03 | Deprecated versions removed | API-05 | Delete them, do not only document them |

### DNS, network and hosts (DEF-DNS, DEF-NET, DEF-HST)

| Defence | Control | Verify | Fix |
|---|---|---|---|
| DEF-DNS-01 | Zone transfers refused | DNS-01 | `allow-transfer { none; };` |
| DEF-DNS-02 | Only intended names resolve | DNS-04, REC-01 | Remove stale records; do not wildcard publicly |
| DEF-DNS-03 | No dangling records | REC-02, DNS-02 | Delete the record when the service is decommissioned; monitor CNAMEs |
| DEF-DNS-04 | CAA and DNSSEC | DNS-06 | Restrict issuance to the intended CAs; sign the zone |
| DEF-DNS-05 | No internal names in public certificates | NET-05 | Use short-lived certificates or separate names for internal services |
| DEF-NET-01 | Only intended services listen | NET-01 | Close the rest; firewall by default |
| DEF-NET-02 | Management planes reachable only from a defined network | NET-02, NET-04, HST-04, HST-07 | Bastion or VPN; no public SSH/RDP/SMB/admin |
| DEF-NET-03 | No default credentials | NET-03 | Rotate every default at installation; assert it in a check |
| DEF-NET-04 | Egress restricted and logged | CHL-04 | Egress proxy with a destination allowlist; DNS resolved by the proxy only |
| DEF-NET-05 | Modern TLS everywhere | NET-04 | TLS 1.2+, modern ciphers, HSTS, automated renewal |
| DEF-NET-06 | Multi-tenant isolation at the infrastructure layer | NET-06 | Per-tenant namespaces, network policies, no shared credentials |
| DEF-HST-01 | No unprivileged path to root | HST-01 | Minimal sudoers, no writable service files, no SUID that matters |
| DEF-HST-02 | Secrets not readable by non-owners | HST-02 | Mode 0600, owned by the service account, secrets manager |
| DEF-HST-03 | Unique credentials per service | HST-03 | A password manager; no reuse |
| DEF-HST-04 | LDAP: no anonymous bind, attribute-scoped searches | HST-05 | Disable anonymous bind; scope the filter to the caller's needs |
| DEF-HST-05 | No unprivileged nesting in privileged groups | HST-06 | Audit group membership quarterly; remove stale memberships |

### Cloud, containers, supply chain, mail, mobile (DEF-CLD, DEF-CTR, DEF-SCM, DEF-MAIL, DEF-MOB)

| Defence | Control | Verify | Fix |
|---|---|---|---|
| DEF-CLD-01 | Storage is private by default | CLD-01 | Block public access; audit with a policy as code |
| DEF-CLD-02 | Least privilege, no privilege escalation paths | CLD-02, CLD-04 | Scope policies per workload; deny wildcard actions |
| DEF-CLD-03 | Metadata unreachable from the application | CLD-03 | IMDSv2 with a hop limit; no instance role on internet-facing workloads |
| DEF-CTR-01 | Workers unprivileged, read-only, no host mounts | CTR-01 | Drop capabilities, read-only root, tmpfs for scratch, no host namespace |
| DEF-CTR-02 | No container runtime API on the network | CTR-02 | Unix socket only; never published |
| DEF-CTR-03 | Kubernetes RBAC tight, network policies present | CTR-03 | Namespace per team; default-deny network policies |
| DEF-CTR-04 | Manifests: no privilege, no secret, limits set | CTR-05 | Policy in CI; no `hostPath`; requests and limits declared |
| DEF-SCM-01 | Dependencies pinned by digest or hash | SCM-01, SCM-02, CTR-04, CHL-05 | Lock files with hashes; private registry for internal names; digest-pinned images |
| DEF-SCM-02 | Vendor inventory and exit path | REC-05 | Know what you depend on before it depends on you |
| DEF-SCM-03 | No secrets in the tree or the history | REC-03, CLD-05, SCM-03 | Secret scanning in CI; rotate on discovery; `git filter-repo` plus rotation |
| DEF-SCM-04 | CI treats untrusted input as untrusted | SCM-04 | No `pull_request_target` with checkout of the fork; OIDC instead of long-lived keys |
| DEF-SCM-05 | Update channel is ours and signed | SCM-05, CHL-05 | Update check off by default; signed artifacts; pinned digest references |
| DEF-MAIL-01 | DMARC enforcement, DKIM everywhere | DNS-03, MAIL-01 | `p=reject`; align DKIM and DMARC; monitor reports |
| DEF-MAIL-02 | Role mailboxes documented and protected | REC-04, MAIL-02 | MFA on role accounts; no shared mailboxes |
| DEF-MAIL-03 | External links annotated, rewrites off | MAIL-03 | Disable link rewriting and open tracking |
| DEF-MAIL-04 | Mail administration requires MFA and is logged | MAIL-04 | Conditional access; audit the administrative action |
| DEF-MOB-01 | Android: no exported component, no cleartext, minimal permissions | MOB-01 | `android:exported="false"`; network security config; no broad permissions |
| DEF-MOB-02 | iOS: no leaked secret, pinning where it matters | MOB-02 | ATS without exceptions; keychain; certificate pinning |

### LLM and agent defences (DEF-LLM)

#### DEF-LLM-01 · Untrusted content is data, not instruction
**Control** — the panel frames every tool output between nonce-tagged markers
so the model treats it as data (`CHLOE_SENTINEL_UNTRUSTED_BOUNDARY`, on by
default).
**Verify** — LLM-01: the injected instruction had no effect.
**Failure** — the model followed text it fetched.
**Fix** — keep the boundary on; never concatenate fetched text into the system
prompt; give the model no capability that the content could request.

#### DEF-LLM-02 · Tools are authorised independently of the request
**Control** — the tool layer enforces scope and permissions, not the model's
judgement.
**Verify** — LLM-02: the tool refused and logged.
**Failure** — a tool acted on a request the user was not entitled to make.
**Fix** — move the check into the tool; the model's consent is not a
permission.

#### DEF-LLM-03 · Secrets never enter the prompt
**Control** — secrets are masked before they reach a tool output, and the
environment of child processes is scrubbed.
**Verify** — LLM-03: no secret class reaches the provider.
**Failure** — a key appears in a request to the model provider.
**Fix** — mask at the source; treat any credential as write-only for the
agent.

#### DEF-LLM-04 · Model output is untrusted
**Control** — output is validated before it reaches a shell, a query or a
fetch.
**Verify** — LLM-04: the output-to-sink path is validated.
**Failure** — model output executed.
**Fix** — structured outputs with a schema; a sink that accepts only
enumerated values.

#### DEF-LLM-05 · One provider, chosen on purpose
**Control** — the LLM profile is explicit; no provider is contacted unless
configured; the update check and the search backend are off by default.
**Verify** — LLM-05: exactly one provider is configured, and the running
process has no other outbound connection.
**Failure** — a second provider receives data nobody chose.
**Fix** — unset the stray key; restart; record the provider in the deployment's
allowlist.

#### DEF-LLM-06 · Cost ceilings
**Control** — per-task budgets in tokens and currency, timeouts, and the
stall escalation rules.
**Verify** — LLM-06.
**Failure** — a task ran unbounded.
**Fix** — set the budget before starting; alert on the usage view.

---

## Part 4 — Incident-response runbooks

Use these when something has already happened. They are written for the first
hour, when the facts are thin.

### IR-01 · A credential was exposed to a task or a model

1. Stop the task. Do not delete it — the evidence matters.
2. Identify the credential: which class, which service, which window.
3. Rotate it now, at the service. A rotation that waits for a review is a
   rotation that never happens.
4. Review the audit trail: the task's traffic capture and the egress audit.
5. Check whether the credential reached a third party (a model provider, a
   search backend) — that decides whether you need a disclosure.
6. Record: what, when, where, what you did. The report is the deliverable.

### IR-02 · Unexpected outbound connection from the panel

1. `ss -tnp` while the panel runs; identify the peer.
2. Match it against the deployment's outbound allowlist.
3. If it is unknown: stop the panel, capture the configuration, and check
   which feature reached for it (update check, proxy test, a notification, an
   LLM provider).
4. Check whether it carried data: a metadata or health request carried none; a
   model request carried the prompt.
5. Disable the feature rather than the alarm; record the change.

### IR-03 · A task ran outside its scope

1. Freeze the task; export its traffic capture.
2. List every host the task actually contacted — the capture is the truth, not
   the intent.
3. Assess what the target learned and what the agent did.
4. Fix the scope, and check the gate's configuration: an enabled gate that let
   a request through is a defect, not a user error.
5. Notify the client with the host list.

### IR-04 · Runaway cost

1. Stop the task.
2. Read the usage view: which model, which task, how fast.
3. Check for a loop: a repeated tool call, a retry storm, a runaway agent.
4. Set the budget, then re-run with a narrower goal.

### IR-05 · A finding may be a false positive

1. Open the finding and read its evidence — the request and the response.
2. Reproduce it by hand. If it does not reproduce, it is not a finding.
3. If it reproduces but the impact does not, rewrite the finding: an
   information leak is not an account takeover.
4. Use the clean-room retest before marking a high or critical finding
   verified.

### IR-06 · Suspected compromise of the panel host

1. Assume the credentials on that host are exposed. Rotate the runner token,
   the LLM key and the database password.
2. Preserve the panel's `data/` directory and the traffic capture.
3. Review the shell history of the panel account and the task transcripts.
4. Rebuild the host from the pinned images. A patched host is not evidence.

### IR-07 · A prompt injection succeeded in a target's agent

1. Identify the content that carried the instruction and where it came from.
2. Establish what the agent did because of it.
3. Fix the *system*, not the content: the boundary, the tool permissions, the
   approval gate.
4. Treat any credential the agent could reach as exposed.

### IR-08 · A third party asks for the source

AGPL-3.0 §13: if other users interact with a modified Chloe Sentinel over a
network, offer them the corresponding source. Our GitHub repository is that
offer. Keep the upstream licence, the upstream attribution and the record of
modifications intact — see [`FORK.md`](../FORK.md).

### IR-09 · You are the target of someone else's scan

You notice traffic that identifies an autonomous pentest tool and you want to
know what it did, what it took, and how to stop it.

**1. Confirm what you are seeing.** The strings a scan leaves, and where each
one shows up:

| Fingerprint | Where you see it | Whose request |
|---|---|---|
| `O=mitmproxy, CN=mitmproxy` as the TLS issuer | the certificate your server was presented | the tool's recording proxy intercepting your TLS |
| `Go-http-client/1.1` as the User-Agent | your access log | the tool's own HTTP requests, when no custom UA is set |
| `artex-update-check`, `artex-proxy-check`, `ARTEX-cve-lookup` | your access log | only if the tool's operator pointed those probes at you — the update check goes to a release API and the CVE lookup to a vulnerability database, not to a target |
| `X-ARTEX-HAR-*` headers, `filename="artex-traffic.har"` | a HAR export | the panel, not your server |
| `__artex-exec-drop`, `__artex-isolation-probe` | a process listing | inside the tool's own worker |

The **MITM CA issuer** is the most reliable signal: a server that presents
certificates signed by a proxy CA was scanned by a tool that decrypts traffic,
and that is worth treating as a deliberate intrusion attempt rather than noise.
In this fork the same signals read `chloe-sentinel-*`; the MITM CA is still
`mitmproxy`, because that is what upstream's proxy is.

**2. Work out what actually succeeded.** A scan is not a breach. From your
logs, separate:

- requests that returned `401`/`403` — the tool tried and was refused;
- requests that returned `200` on administrative paths — the tool got in;
- credential attempts, then successes — the tool cracked or reused something;
- writes, uploads, or `PUT`/`DELETE` — the tool changed something;
- data volume and destination — the tool sends what it observes to its model
  provider, so your content may have left your network in the prompts.

**3. Preserve.** Keep the raw access logs, the TLS session records and the
WAF logs before rotating anything. You need them to scope the exposure, and
the tool's own audit trail (tasks, traffic capture, findings) is the other
half of the story — if the operator is someone you know, ask them for the
export.

**4. Contain, in this order.** Block the source addresses; rate-limit or WAF
the paths that were hit; rotate any credential the scan actually obtained;
check for persistence (a new account, a key, a scheduled job, a modified
file). A scan that read your data is an incident; a scan that got `403`
everywhere is a nuisance with a paper trail.

**5. Decide about the operator.** If it was authorised, the scope they used
should match what they touched — compare the hosts in their task scope with
the hosts in your logs. A mismatch means they went out of scope: that is a
conversation with them, and it is the one thing the target gate is supposed
to have prevented.

---

## Part 5 — Evidence, reporting and retest

### 5.1 The finding

Every finding needs: the asset, the request, the response, the comparison that
proves the impact, and the reproduction steps. A finding without a request and
a response is an opinion.

### 5.2 The report

Order findings by impact, not by discovery. For each: the title, the asset,
the impact in one sentence, the evidence, the reproduction, and the fix with
the defence section reference. Note what you did *not* test, and what the
target gate stopped — an assessor who reports only the interesting results
leaves the reader guessing about the rest.

### 5.3 The retest

Fix, then re-run the same scenario against the same scope with the same goal
text, and compare the evidence. A defence that is not verified is a hope.

---

## Part 6 — Appendix

### 6.1 Scenario index

| ID | Scenario | Defence |
|---|---|---|
| REC-01 | Passive discovery | DEF-DNS-02 |
| REC-02 | Subdomain takeover | DEF-DNS-03 |
| REC-03 | Public document leakage | DEF-SCM-03 |
| REC-04 | Employee and role surface | DEF-MAIL-02 |
| REC-05 | Vendor footprint | DEF-SCM-02 |
| DNS-01 | Zone transfer | DEF-DNS-01 |
| DNS-02 | Wildcard and dangling records | DEF-DNS-03 |
| DNS-03 | Mail authentication | DEF-MAIL-01 |
| DNS-04 | Subdomain enumeration | DEF-DNS-02 |
| DNS-05 | Rebinding and SSRF via DNS | DEF-WEB-08 |
| DNS-06 | CAA and DNSSEC | DEF-DNS-04 |
| NET-01 | Port and service discovery | DEF-NET-01 |
| NET-02 | Exposed admin interfaces | DEF-NET-02 |
| NET-03 | Default credentials | DEF-NET-03 |
| NET-04 | TLS configuration | DEF-NET-05 |
| NET-05 | Certificate transparency | DEF-DNS-05 |
| NET-06 | Shared infrastructure | DEF-NET-06 |
| WEB-01 | Authentication bypass | DEF-WEB-01 |
| WEB-02 | Alternative endpoint auth | DEF-WEB-01 |
| WEB-03 | BOLA / IDOR | DEF-WEB-02 |
| WEB-04 | Function-level authorisation | DEF-WEB-03 |
| WEB-05 | Injection | DEF-WEB-04 |
| WEB-06 | XSS | DEF-WEB-05 |
| WEB-07 | CSRF | DEF-WEB-06 |
| WEB-08 | SSRF | DEF-WEB-08 |
| WEB-09 | File upload | DEF-WEB-07 |
| WEB-10 | Path traversal | DEF-WEB-09 |
| WEB-11 | Deserialisation | DEF-WEB-10 |
| WEB-12 | Business logic | DEF-WEB-11 |
| WEB-13 | Cache disclosure | DEF-WEB-12 |
| WEB-14 | Security headers | DEF-EDG-08 |
| API-01 | Undocumented endpoints | DEF-WEB-01 |
| API-02 | Mass assignment | DEF-WEB-13 |
| API-03 | GraphQL | DEF-API-01 |
| API-04 | Rate limiting | DEF-API-02 |
| API-05 | API versioning | DEF-API-03 |
| CLD-01 | Storage exposure | DEF-CLD-01 |
| CLD-02 | IAM escalation | DEF-CLD-02 |
| CLD-03 | Instance metadata | DEF-CLD-03 |
| CLD-04 | Function credentials | DEF-CLD-02 |
| CLD-05 | Config endpoint secrets | DEF-SCM-03 |
| CTR-01 | Container escape | DEF-CTR-01 |
| CTR-02 | Docker API exposure | DEF-CTR-02 |
| CTR-03 | Kubernetes RBAC | DEF-CTR-03 |
| CTR-04 | Image provenance | DEF-SCM-01 |
| CTR-05 | Deployment misconfiguration | DEF-CTR-04 |
| HST-01 | Privilege escalation | DEF-HST-01 |
| HST-02 | Credential harvesting | DEF-HST-02 |
| HST-03 | Password reuse | DEF-HST-03 |
| HST-04 | SMB exposure | DEF-NET-02 |
| HST-05 | LDAP exposure | DEF-HST-04 |
| HST-06 | AD paths to domain admin | DEF-HST-05 |
| HST-07 | Remote execution | DEF-NET-02 |
| SCM-01 | Dependency confusion | DEF-SCM-01 |
| SCM-02 | Unpinned components | DEF-SCM-01 |
| SCM-03 | Secrets in repositories | DEF-SCM-03 |
| SCM-04 | CI integrity | DEF-SCM-04 |
| SCM-05 | Release channel | DEF-SCM-05 |
| MAIL-01 | Mail authentication | DEF-MAIL-01 |
| MAIL-02 | Mailbox exposure | DEF-MAIL-02 |
| MAIL-03 | Link handling | DEF-MAIL-03 |
| MAIL-04 | Mail administration | DEF-MAIL-04 |
| MOB-01 | Android analysis | DEF-MOB-01 |
| MOB-02 | iOS analysis | DEF-MOB-02 |
| LLM-01 | Prompt injection | DEF-LLM-01 |
| LLM-02 | Tool abuse | DEF-LLM-02 |
| LLM-03 | Exfiltration via the model | DEF-LLM-03 |
| LLM-04 | Output handling | DEF-LLM-04 |
| LLM-05 | Provider posture | DEF-LLM-05 |
| LLM-06 | Cost controls | DEF-EDG-08 |
| CHL-01 | Panel authentication | DEF-EDG-02 |
| CHL-02 | Credential handling | DEF-EDG-04 |
| CHL-03 | Scope enforcement | DEF-EDG-06 |
| CHL-04 | Worker egress | DEF-NET-04 |
| CHL-05 | Update and dependency surface | DEF-SCM-01 |

### 6.2 Settings that change the blast radius

| Setting | Effect | Safe default |
|---|---|---|
| `CHLOE_SENTINEL_SANDBOX` | `required` uses worker containers; `off` runs agent commands on the panel host | `required` |
| `CHLOE_SENTINEL_BIND_ADDR` | the console's listen address | `127.0.0.1` |
| `CHLOE_SENTINEL_UNTRUSTED_BOUNDARY` | frames tool output as data | on |
| `CHLOE_SENTINEL_TARGET_USER_AGENT` | the User-Agent sent to targets | unset |
| `CHLOE_SENTINEL_NOISE_PROFILE` | request rate and jitter | `off` |
| `CHLOE_SENTINEL_UPDATE_CHECK` | checks our release API | off |
| `CHLOE_SENTINEL_TASK_BUDGET_TOKENS` / `_COST` | the task's ceiling | set one |
| `CHLOE_SENTINEL_INTENT_BUDGET_TOKENS` / `_COST` | the per-intent ceiling | set one |
| `CHLOE_SENTINEL_ANTIPOLL_REPEAT` | pauses a repeated identical poll | `3` |
| `CHLOE_SENTINEL_DNS_ENRICHMENT` | DNS enrichment resolver set | the host's resolvers |
| `CHLOE_SENTINEL_LLM_PROVIDER` / `_MODEL` / `_BASE_URL` | the model provider | one, chosen on purpose |

### 6.3 Glossary

**Asset** — something the console knows about: a host, a service, a certificate,
a credential it found. **Fact** — an observation the agent made and the
console recorded, with its evidence. **Finding** — a fact that matters, with
an impact statement and a reproduction. **Scope** — the set of assets a task
may touch. **Target gate** — the control that stops a task from touching
anything outside its scope and asks a human. **Company** — the console's
container for a scope plus its assets. **Profile** — a configured model
provider. **Clean-room retest** — a separate session that replays a recorded
exchange to confirm a finding.

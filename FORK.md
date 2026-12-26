# ARTEX — DQX fork

This repository is **our fork** of the upstream project
[`BaaRai/ARTEX`](https://github.com/BaaRai/ARTEX) (a self-hosted, LLM-driven autonomous
penetration testing platform). We run it internally at DQX and maintain the changes that
matter to us here.

| | |
|---|---|
| Upstream | <https://github.com/BaaRai/ARTEX> |
| Our fork | <https://github.com/dqxorg/ARTEX> |
| License | AGPL-3.0 — see [`LICENSE`](LICENSE), unchanged from upstream |
| Upstream module path | `github.com/Autumn-27/artex` (upstream repo path and module path differ upstream; ours now matches ours) |
| Our module path | `github.com/dqxorg/ARTEX` |

## What we changed

Only ownership-facing changes so far — no behavioural change to the product:

1. **Go module path** rewritten from `github.com/Autumn-27/artex` to `github.com/dqxorg/ARTEX`
   (`go.mod` + every intra-module import). `gofmt`-clean; import blocks re-sorted.
2. **Repository URLs** in docs, install guides, CI helpers, Helm chart metadata and the web UI
   release link now point at `github.com/dqxorg/ARTEX`.
3. **Fork policy** (this file) and the banner at the top of `README.md`.

`CHANGELOG.md` is intentionally left as upstream wrote it: it is the historical release record
of the upstream project and is not rewritten to point at this fork.

## Licence obligations (AGPL-3.0)

- The upstream `LICENSE` and all upstream copyright notices stay in place. Do not strip them.
- AGPL §13: if you let other users interact with a modified ARTEX over a network, you must
  offer them the corresponding source of your modified version. Our fork's GitHub repo is that
  source offer for our hosted deployments.
- AGPL §5/§6: keep the same licence, and mark your own modifications. The commit history of
  this fork is the modification record — do not squash away upstream history without saying so
  in the commit message.

## Remotes and branches

| Remote | URL | Push |
|---|---|---|
| `origin` | `https://github.com/dqxorg/ARTEX.git` | yes — this is ours |
| `upstream` | `https://github.com/BaaRai/ARTEX` | disabled (`git remote set-url --push upstream DISABLED`) |

- `main` tracks `origin/main` and is our line of truth.
- Our work goes on feature branches off `main`, named `feature/<topic>` or `fix/<topic>`.
- Upstream branches are mirrored locally as `upstream/<branch>`; do not push to them.

## Syncing from upstream

Upstream is very active (≈100 commits/day at the time of writing), so we do **not** merge
upstream wholesale on a schedule. Pick what we need:

```bash
git fetch upstream

# 1. Look at what changed upstream
git log --oneline upstream/main..HEAD            # ours only
git log --oneline HEAD..upstream/main            # upstream only
git log --oneline upstream/main -20               # latest upstream work

# 2a. Take a single upstream commit (preferred)
git cherry-pick -x <sha>

# 2b. Take a range
git cherry-pick -x <sha>..<sha>

# 3. If a cherry-pick conflicts, ours wins on the module path rename, upstream wins on content:
git checkout --theirs <file>   # upstream content, then re-apply our import path
```

`rerere` is enabled in this clone, so the same conflict (mostly the module-path rename in
import blocks) is resolved once and reused automatically.

## Known divergences from upstream

- `web/src/app/(main)/_components/main-content.tsx` — the UI "releases" link points at this
  fork's releases, which are empty until we publish one. Switch it back to upstream releases
  if we prefer the upstream release feed.
- Upstream `INSTALL.md` / `README.md` quick-start commands now clone this fork.

---
name: browser
description: "Drive a real browser through the browser MCP: navigate, read the rendered page, fill forms, capture screenshots and network activity. Invoke this skill when the task needs what a browser renders (JavaScript apps, redirects, client-side pages, screenshots) rather than what an HTTP client returns."
mcps: browser
---

# Browser MCP usage guide

The browser runs as a container beside the worker, started by the runner from
the administrator MCP profile (`CHLOE_SENTINEL_MCP_PROFILES_FILE`). It is
**shared with the operator**, who watches it live and can take it over, and
every navigation is checked against the task's scope: a page outside the scope
is refused, the same as a shell command would be.

## Before you use it

1. The server must be enabled in **System → MCP** and its profile must be
   present on the runner. If the tools are not in your list, say so and stop —
   do not fall back to guessing what the page would contain.
2. Load this skill first. The server is only connected once the skill is
   loaded.

## The tools

| Tool | Use it for |
|---|---|
| `browser_navigate` | open a URL and wait for the page |
| `browser_snapshot` | read the rendered page as an accessibility tree — the cheapest way to get the title, headings and controls |
| `browser_click`, `browser_type`, `browser_press_key` | drive a form or a control |
| `browser_screenshot` | capture what the page looks like |
| `browser_network_requests` | see the requests the page made (XHR, API calls) — often where the interesting surface is |
| `browser_console_messages` | see the page's JavaScript errors |
| `browser_evaluate` | run JavaScript in the page |
| `browser_tabs` | list and switch tabs |
| `browser_pdf_save` | save the page as a PDF |

## Working order

1. `browser_navigate` to the in-scope URL.
2. `browser_snapshot` — the text of the page, structured. Reach for a screenshot
   only when the layout itself is the finding.
3. `browser_network_requests` — the page's own API calls are usually the
   richest source of endpoints, and they are the endpoints a fetch of the HTML
   never mentions.
4. Record what you observed as a **fact** with the URL and the observation. A
   finding needs a request and a response to bind to; a screenshot is not
   evidence.

## Guardrails

- Only URLs inside the task's scope. The gate refuses the rest; do not try to
  work around it, and do not ask for an approval you do not have.
- The operator can see and take over the browser. Treat it as a shared screen.
- No state-changing actions on a target you were not authorised to change.
- Do not log in with credentials that were not given to you for this task.

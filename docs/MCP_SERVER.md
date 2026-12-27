# Chloe Sentinel MCP Stdio Server (`chloe-sentinel-mcp-server`)

`cmd/chloe-sentinel-mcp-server` exposes a running Chloe Sentinel instance over the Model Context Protocol (MCP) JSON-RPC 2.0 stdio transport so external MCP clients and IDEs can inspect tasks, coverage, findings, egress posture, and reports, or start tasks and finding retests via Chloe Sentinel's authenticated HTTP API.

## Build

```bash
go build -trimpath -o chloe-sentinel-mcp-server ./cmd/chloe-sentinel-mcp-server
```

## Configuration

| Environment variable | Required | Description |
| --- | --- | --- |
| `CHLOE_SENTINEL_URL` | Yes | Base `http://` or `https://` URL of the Chloe Sentinel server (for example `http://127.0.0.1:8787`). Credentials embedded in the URL are rejected. |
| `CHLOE_SENTINEL_TOKEN` | Recommended | Operator Bearer JWT sent in `Authorization: Bearer <token>`. Never logged or echoed in errors. |

## Security Boundaries

- **No approval bypass**: target-gate and command-intercept approvals remain human-only in the Chloe Sentinel Web UI and are intentionally not exposed as MCP tools.
- **No redirect following**: HTTP redirects are refused so Bearer tokens cannot leak to another origin.
- **Strict argument validation**: `task_id` and `finding_id` must be positive integers before constructing API paths; `chloe_sentinel_list_finding_retests` and `chloe_sentinel_list_active_retests` require a JSON object, enforce exact case-sensitive field names without duplicates, and reject unknown arguments and trailing JSON before sending a request.
- **Bounded payloads**: JSON-RPC input lines are capped at 1 MiB and HTTP responses at 512 KiB (`chloe_sentinel_list_finding_retests` and `chloe_sentinel_list_active_retests` return `isError: true` if a response exceeds 512 KiB rather than returning truncated JSON).

## Available Tools

- Read-only: `chloe_sentinel_health`, `chloe_sentinel_list_tasks`, `chloe_sentinel_get_task`, `chloe_sentinel_list_findings`, `chloe_sentinel_get_task_coverage`, `chloe_sentinel_get_task_frontier`, `chloe_sentinel_get_task_egress`, `chloe_sentinel_get_task_report`, `chloe_sentinel_list_finding_retests`, `chloe_sentinel_list_active_retests`
- Operator actions: `chloe_sentinel_create_task`, `chloe_sentinel_start_finding_retest`

### Finding Retests (`chloe_sentinel_list_finding_retests`, `chloe_sentinel_list_active_retests`)

- `chloe_sentinel_list_finding_retests` calls `GET /api/exploration/findings/{id}/retests` and returns `{"retests": [...]}` ordered newest first (`id DESC`), including `id`, `finding_id` (JSON integer), `conversation_id`, `status`, `verdict`, `notes`, `summary`, `evidence`, `error`, `created_at`, `started_at`, and `finished_at`. Internal agent `snapshot` payloads are omitted by the server, an unknown `finding_id` returns `HTTP 404`, and a response exceeding the 512 KiB cap returns `isError: true`.
- `chloe_sentinel_list_active_retests` calls `GET /api/exploration/findings/retests/active` and returns `{"retests": [...]}` for all `pending` or `running` finding retests with an associated `conversation_id` across all findings (all tasks as well as standalone/detached findings), ordered ascending by retest ID, with compact status fields (`id`, `finding_id` as a JSON string matching `/api/exploration/findings`, `conversation_id`, `status`). It takes no arguments (omitted `arguments` are normalized to `{}`); explicit non-object values (including `null`) and unexpected fields (such as `task_id` or `finding_id`) are rejected client-side instead of being silently ignored, and a response exceeding the 512 KiB cap returns `isError: true`.

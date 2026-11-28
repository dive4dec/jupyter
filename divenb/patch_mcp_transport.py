#!/usr/bin/env python3
"""Idempotent, assertion-guarded patch for the hermes HTTP-MCP client.

Fixes the v0.23.5 `%%hermes` failure where the turn "runs but never writes a
cell". Root cause: hermes v0.23.5's HTTP-MCP transport calls

    streamable_http_client(url, http_client=..., max_sse_event_size=...)

but the image ships **mcp 1.30.0**, whose `streamable_http_client` does NOT
accept `max_sse_event_size` (an mcp>=2.0 kwarg). The result is a TypeError on
every HTTP-MCP connect -> 3 retries (1+2+4s) exceed the 5s connect_timeout ->
asyncio.wait_for cancels the connect (CancelledError) -> the Jupyter editor MCP
server (fastmcp-slim 3.4.11 on localhost:3001/mcp) is dropped -> the jupyter
tools (add_cell / run_cell / read_notebook_cells) never register -> the agent
has no way to write/execute a cell and stalls.

The mcp version cannot be bumped to hermes's 2.3.0: the editor MCP *server*
(fastmcp-slim 3.4.11) pins `mcp<2.0,>=1.24.0`, so the client (mcp 2.3.0) and the
server (mcp <2.0) cannot both be satisfied in one shared site-packages. The
correct fix is a *compatibility* patch: pass `max_sse_event_size` only when the
installed SDK's signature supports it. Without the kwarg the SDK falls back to
its default SSE event cap, which is ample for notebook cell content.

This is the same class of "v0.23.5 ships an assumption the base image doesn't
meet" blocker as the pnpm/Node26 frontend build and the pillow/browser-harness
override; it is re-derived at build time and assertion-guarded so a future
hermes bump that changes this call site fails the build (see the companion
hermes_mcp_transport_gate.py).

Usage: patch_mcp_transport.py <site-packages-dir>
File patched:  <sp>/tools/mcp_tool_transport.py
Backup:        <file>.orig-hermes-mcp (created on first patch; idempotent)
Exits non-zero (build fails) if the anchor is missing / appears != 1 time —
i.e. the upstream file drifted and this patch must be re-reviewed.
"""
import ast
import os
import sys

SP = sys.argv[1]
TRANSPORT = os.path.join(SP, "tools", "mcp_tool_transport.py")

SENTINEL = "[divenb mcp-compat]"

# The exact unconditional call site in tools/mcp_tool_transport.py
# (verified count==1 against v0.23.5). 16-space indent (nested in
# `async def _owned_client_streams`).
OLD = (
    "                async with _core.streamable_http_client(url, http_client=http_client,\n"
    "                                                        max_sse_event_size=_MCP_HTTP_MAX_BODY_BYTES) as streams:"
)

NEW = (
    "                # [divenb mcp-compat] max_sse_event_size is an mcp>=2.0 kwarg; the\n"
    "                # base image ships mcp 1.30 (the fastmcp-slim Jupyter MCP server pins\n"
    "                # mcp<2.0), so pass it only when the installed SDK accepts it. Without\n"
    "                # the kwarg the SDK uses its default SSE event cap, which is fine for\n"
    "                # notebook cell content. The unconditional pass raised TypeError here\n"
    "                # and aborted every HTTP-MCP connect, so the jupyter editor tools\n"
    "                # (add_cell/run_cell/read_notebook_cells) never registered and %%hermes\n"
    "                # could not write/execute a cell.\n"
    "                import inspect as _divenb_insp\n"
    "                try:\n"
    "                    _divenb_shc_ok = \"max_sse_event_size\" in _divenb_insp.signature(_core.streamable_http_client).parameters\n"
    "                except (TypeError, ValueError):\n"
    "                    _divenb_shc_ok = False\n"
    "                _divenb_shc_kw = {\"http_client\": http_client}\n"
    "                if _divenb_shc_ok:\n"
    "                    _divenb_shc_kw[\"max_sse_event_size\"] = _MCP_HTTP_MAX_BODY_BYTES\n"
    "                async with _core.streamable_http_client(url, **_divenb_shc_kw) as streams:"
)


def main() -> None:
    if not os.path.isfile(TRANSPORT):
        raise SystemExit(f"PATCH FAIL: {TRANSPORT} not found")
    with open(TRANSPORT, "r", encoding="utf-8") as f:
        src = orig = f.read()

    if SENTINEL in src:
        print(f"  tools/mcp_tool_transport.py: already patched ({SENTINEL} present) — skip")
        return

    count = src.count(OLD)
    if count != 1:
        raise SystemExit(
            f"PATCH FAIL {TRANSPORT}: anchor found {count}x (need exactly 1) — "
            f"upstream drifted, re-review patch_mcp_transport.py. Anchor:\n---\n{OLD}\n---"
        )

    src = src.replace(OLD, NEW, 1)
    ast.parse(src)  # must still be valid Python

    backup = TRANSPORT + ".orig-hermes-mcp"
    if not os.path.exists(backup):
        with open(backup, "w", encoding="utf-8") as f:
            f.write(orig)
    with open(TRANSPORT, "w", encoding="utf-8") as f:
        f.write(src)
    print(
        f"  tools/mcp_tool_transport.py: patched (max_sse_event_size gated on SDK support), "
        f"backup at {os.path.basename(backup)}"
    )


if __name__ == "__main__":
    main()

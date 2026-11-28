#!/usr/bin/env python3
"""Build-time regression gate for the hermes HTTP-MCP transport patch.

Run by the Dockerfile right after patch_mcp_transport.py, against the installed
hermes site-packages. It has two parts:

  1. STATIC — tools/mcp_tool_transport.py must carry the compatibility patch:
     the sentinel is present, the UNCONDITIONAL `max_sse_event_size=` call is
     gone, and the gated call + capability probe are present; the file still
     parses. Catches a failed/anchored-drift patch.

  2. BEHAVIORAL — against the *real* installed mcp SDK (the exact function
     hermes calls via `_core.streamable_http_client`), prove the fix is
     necessary AND sufficient:
       * the SDK's streamable_http_client signature is inspectable, and
       * binding the OLD unconditional call (url, http_client, max_sse_event_size)
         behaves exactly as the pre-fix code required: if the installed SDK
         lacks the kwarg (the mcp 1.30 case) it is a signature TypeError — the
         very bug that dropped the jupyter editor MCP — and the GATED call
         (url, http_client) binds cleanly, so the patched code path is safe.
     If a future hermes/SDK bump makes the SDK accept the kwarg, the gate
     still passes (it only asserts the gated call always binds, and asserts the
     old call raises ONLY when the kwarg is genuinely absent).

Exit non-zero (build fails) on any check.
"""
import ast
import inspect
import os
import sys

SP = sys.argv[1]
TRANSPORT = os.path.join(SP, "tools", "mcp_tool_transport.py")
SENTINEL = "[divenb mcp-compat]"
GATED_CALL = "async with _core.streamable_http_client(url, **_divenb_shc_kw) as streams:"
OLD_UNCOND = "max_sse_event_size=_MCP_HTTP_MAX_BODY_BYTES) as streams:"
CAP_PROBE = 'max_sse_event_size" in _divenb_insp.signature(_core.streamable_http_client).parameters'


def fail(msg: str) -> None:
    print(f"GATE FAIL: {msg}")
    sys.exit(1)


# ── 1. static verification of the patched file ──────────────────────────────
if not os.path.isfile(TRANSPORT):
    fail(f"{TRANSPORT} not found")
with open(TRANSPORT, "r", encoding="utf-8") as f:
    src = f.read()

if SENTINEL not in src:
    fail("sentinel %r missing — patch_mcp_transport.py did not apply" % SENTINEL)
if OLD_UNCOND in src:
    fail("unconditional max_sse_event_size call still present — patch incomplete")
if GATED_CALL not in src:
    fail("gated call %r missing" % GATED_CALL)
if CAP_PROBE not in src:
    fail("capability probe %r missing" % CAP_PROBE)
try:
    ast.parse(src)
except SyntaxError as e:
    fail(f"patched file does not parse: {e}")
print("  [static] tools/mcp_tool_transport.py carries the compat patch (AST-valid)")

# ── 2. behavioral verification against the real installed mcp SDK ───────────
try:
    from mcp.client.streamable_http import streamable_http_client as shc
except Exception as e:
    fail(f"cannot import mcp.client.streamable_http.streamable_http_client: {e!r}")

try:
    sig = inspect.signature(shc)
except (TypeError, ValueError) as e:
    # A callable whose signature can't be introspected: the patch's own probe
    # also fails open to "unsupported", so it would drop the kwarg. That is the
    # safe direction, so treat it as "no kwarg" and keep going.
    print("  [behavior] streamable_http_client signature not introspectable; patch drops kwarg (safe)")
    sys.exit(0)

kwarg_supported = "max_sse_event_size" in sig.parameters

# The GATED call (url, http_client) must always bind — that is the code path the
# patch takes when the kwarg is unsupported, and a subset of it when supported.
try:
    sig.bind("http://localhost:3001/mcp", http_client=object())
except TypeError as e:
    fail(f"gated call (url, http_client=...) does not bind on installed SDK: {e}")

# The OLD unconditional call is a real signature error exactly when the kwarg is
# genuinely absent (the pre-fix bug). When present, it binds and the gate is
# still satisfied (fix is a no-op in that case).
try:
    sig.bind("http://localhost:3001/mcp", http_client=object(), max_sse_event_size=1)
    old_call_errors = False
except TypeError:
    old_call_errors = True

if not kwarg_supported:
    # Current case (mcp 1.30): the fix is load-bearing — assert the old call
    # actually fails the signature, i.e. the bug this patch removes is real.
    if not old_call_errors:
        fail("SDK lacks max_sse_event_size but old call still binds — inconsistent, investigate")
    print("  [behavior] installed SDK lacks max_sse_event_size; old call -> TypeError (bug confirmed), "
          "gated call binds (fix sufficient)")
else:
    if not old_call_errors:
        print("  [behavior] installed SDK DOES accept max_sse_event_size; patch is a no-op passthrough (OK)")
    else:
        fail("SDK claims max_sse_event_size but bind failed — investigate")

print("  MCP transport gate: PASS")

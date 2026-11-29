#!/usr/bin/env python3
"""dsh-web-tokenless — remove the dsh web UI launch-token/cookie requirement.

The `dsh --profile web` server mints a random launch token at startup and
gates BOTH the index page (`/`) and every `/api` + WebSocket call behind the
token->signed-cookie exchange (see BrowserAuth in
`@deepseek-ai/dsh-client-connection`). There is no flag/env/config to turn
this off; it is by-design.

In the divnedb image the web server binds 127.0.0.1 only and is reachable
EXCLUSIVELY through the code-server port-forward, which itself sits behind
JupyterHub authentication (and implies full pod shell access). So the token
adds no real security — it is only friction. This patch disables the
token/cookie requirement while KEEPING the loopback host-fence
(`isTrusted` -> 403) that is the actual network boundary.

0.2.2 AUTH-ARCHITECTURE NOTE (why only Patch A + C remain, no Patch B):
  In 0.2.0-rc.1 the decision point was `isAuthenticated(request)` (an 8-line
  cookie-decode body) consulted by both the index page and the
  requestRejection() gate; Patch B re-asserted the loopback fence there.
  In 0.2.2 the auth was restructured:
    * `BrowserAuth.isAuthenticated(request, secure)` is now a ONE-LINER:
        return this.authenticate(request, secure)?.version === COOKIE_PAYLOAD_VERSION;
    * All admission (index page, /api fetch, and the /api/remote.mux WebSocket
      upgrade) funnels through a single `admit(request)` method that calls
      `this.browserAuth.isAuthenticated(request, secure)` and returns
      `{ peer: this.browserPeer }` on success; the loopback host-fence
      (`isTrusted` -> 403) is enforced INSIDE admit(), before the auth check.
  Therefore neutralizing `isAuthenticated` to `return true` (Patch A) alone
  unlocks EVERY surface, and the loopback fence is retained by construction
  (it sits ahead of the auth check in admit()). The old Patch B target
  (requestRejection) no longer guards the index/WS/api paths — in 0.2.2
  requestRejection() is only consulted by the open-in-app host plugin, which
  dsh-web-openinapp-hidden removes separately. So Patch B is DROPPED, not
  moved. (The legacy `/connect` cookie-mint path still calls tokenMatches()
  directly, but the shipped SPA opens the socket straight to
  /api/remote.mux via remoteStreamUrl() with no token and upgrades through
  admit() — verified live: index -> HTTP 200 and remote.mux -> WS 101, both
  tokenless, on the 0.2.2-rc.5 tree.)

Patch C (authenticatedUrl) is UNCHANGED across 0.2.0 -> 0.2.2: it strips the
`?token=...` from the printed startup URL.

Applied at BUILD time (after the dsh stage install), baked into the image
layer — durable across pod respawns. DETERMINISTIC and LOUD: if the dsh
source ever changes shape (a dsh version bump), every replacement asserts and
the build fails rather than silently shipping an unpatched/token-gated image.

Re-run safety: if the file already carries the [dsh-web-tokenless] marker we
exit 0 without touching it.
"""
import glob
import os
import re
import sys
from typing import NoReturn

DSH_ROOT = os.environ.get(
    "DSH_ROOT", "/opt/conda/lib/dsh-stage/node_modules/@deepseek-ai/dsh"
)
CLIENT_INDEX = "dsh-client-connection/lib/index.js"
MARKER = "[dsh-web-tokenless]"


def fail(msg: str) -> NoReturn:
    sys.stderr.write("dsh-web-tokenless: FATAL: %s\n" % msg)
    sys.exit(1)


def find_target():
    """Locate dsh-client-connection/lib/index.js, layout-agnostic.

    Searches, in order of likelihood:
      1. HOISTED as a sibling of dsh:   <parent-of-DSH_ROOT>/node_modules/@deepseek-ai/...
         (staged / project-style install — dsh lives at <root>/node_modules/@deepseek-ai/dsh)
      2. NESTED under dsh:              DSH_ROOT/node_modules/@deepseek-ai/...
      3. Anywhere under DSH_ROOT (deep-nested, e.g. .../dsh-web-app/node_modules/).
    """
    scope_dir = os.path.dirname(DSH_ROOT)  # .../node_modules/@deepseek-ai (hoisted scope)
    nested_top = os.path.join(DSH_ROOT, "node_modules/@deepseek-ai")
    candidates = [
        os.path.join(scope_dir, CLIENT_INDEX),
        os.path.join(nested_top, CLIENT_INDEX),
        os.path.join(nested_top, "dsh-web-app", "node_modules/@deepseek-ai", CLIENT_INDEX),
    ]
    for cand in candidates:
        if os.path.isfile(cand):
            return cand
    hits = glob.glob(os.path.join(DSH_ROOT, "node_modules", "**", CLIENT_INDEX), recursive=True)
    if hits:
        return sorted(hits)[0]
    hits = glob.glob(os.path.join(scope_dir, "**", CLIENT_INDEX), recursive=True)
    return sorted(hits)[0] if hits else None


def main() -> None:
    target = find_target()
    if target is None:
        fail("could not locate %s under %s (dsh layout changed?)" % (CLIENT_INDEX, DSH_ROOT))
    try:
        with open(target, "r", encoding="utf-8") as fh:
            src = fh.read()
    except OSError as exc:
        fail("cannot read %s: %s" % (target, exc))

    if MARKER in src:
        print("dsh-web-tokenless: already patched, nothing to do.")
        return

    # ------------------------------------------------------------------ #
    # Patch A: neutralize BrowserAuth.isAuthenticated -> always authorized. #
    # 0.2.2 one-liner form. This is the SINGLE decision point consulted by  #
    # admit(), which gates the index page, every /api fetch, AND the        #
    # /api/remote.mux WebSocket upgrade. The loopback host-fence            #
    # (isTrusted -> 403) sits ahead of it in admit() and is retained.        #
    # ------------------------------------------------------------------ #
    a = re.compile(
        r"\tisAuthenticated\(request, secure = false\) \{\n"
        r"\t\treturn this\.authenticate\(request, secure\)\?\.version === COOKIE_PAYLOAD_VERSION;\n"
        r"\t\}"
    )
    a_new = (
        "\tisAuthenticated(request, secure = false) {\n"
        "\t\t/* [dsh-web-tokenless] divnedb: token/cookie auth DISABLED. The web server "
        "binds 127.0.0.1 only and is reachable exclusively via the code-server "
        "port-forward behind JupyterHub auth, so the launch-token/cookie added no "
        "security. The loopback host-fence (isTrusted -> 403) is still enforced "
        "inside admit() for the index page, /api, and the remote.mux WS. */\n"
        "\t\treturn true;\n"
        "\t}"
    )
    src, n = a.subn(a_new, src, count=1)
    if n != 1:
        fail("Patch A (isAuthenticated) did not match — dsh source changed shape; "
             "refuse to ship an unpatched token-gated image.")

    # ------------------------------------------------------------------ #
    # Patch C: keep the printed startup URL clean (no `?token=...`).        #
    # authenticatedUrl() appends the launch token to the URL. We strip the  #
    # token-appending line so the printed index URL is clean. Anchored to   #
    # the token line + the `return url.href` that follows.                  #
    # ------------------------------------------------------------------ #
    c = re.compile(
        r"\t\turl\.searchParams\.set\(TOKEN_QUERY, this\.launchToken\);\n"
        r"(\t\treturn url\.href;)"
    )
    c_new = (
        "\t\t/* [dsh-web-tokenless] do not append ?token=... to the printed URL */\n"
        "\\1"
    )
    src, n = c.subn(c_new, src, count=1)
    if n != 1:
        fail("Patch C (authenticatedUrl) did not match — dsh source changed shape.")

    with open(target, "w", encoding="utf-8") as fh:
        fh.write(src)

    print("dsh-web-tokenless: patched %s (isAuthenticated + authenticatedUrl)." % target)


if __name__ == "__main__":
    main()

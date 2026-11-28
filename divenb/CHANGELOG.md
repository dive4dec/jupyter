# devenb Changelog

## 0.2.90 (2026-11-28)

### Fixed
- **`%%hermes` turns that ran but never wrote/executed a cell** (the Jupyter
  editor MCP was silently dropped, so the agent had no `add_cell` / `run_cell`
  / `read_notebook_cells` and the turn stalled, often ending on a stuck
  exec-approval). Root cause is a **v0.23.5 regression**: hermes's HTTP-MCP
  transport calls `streamable_http_client(..., max_sse_event_size=...)`, but
  the image ships **mcp 1.30.0**, whose `streamable_http_client` does not
  accept that kwarg (it's an mcp≥2.0 arg). Every HTTP-MCP connect therefore
  raised `TypeError`, retried 3× (1+2+4 s > 5 s `connect_timeout`), and was
  cancelled by `asyncio.wait_for` (`CancelledError`) → the `jupyter` MCP
  server (fastmcp-slim 3.4.11 on `localhost:3001/mcp`) was dropped.
  - The mcp version cannot simply be bumped to hermes's `mcp==2.3.0`: the
    editor MCP **server** (fastmcp-slim 3.4.11) pins `mcp<2.0,>=1.24.0`, so
    the hermes client (2.3.0) and the server (<2.0) cannot both be satisfied
    in one shared site-packages.
  - Fix: a **compatibility patch** (`patch_mcp_transport.py`) that passes
    `max_sse_event_size` only when the installed SDK's signature supports it
    (else the SDK's default SSE event cap, ample for cell content). Keeps mcp
    at 1.30 (server happy) and unblocks the client.
  - Guarded by a build-time gate (`hermes_mcp_transport_gate.py`): statically
    verifies the patch is present/AST-valid, and behaviorally — against the
    *real* installed SDK — confirms the old unconditional call raises while
    the gated call binds (proving the fix is necessary and sufficient).

## 0.2.89 (2026-11-28)

### Changed
- **hermes-agent v0.22.2 → v0.23.5.** Upstream refactored `acp_adapter`
  (`ModelInfo` → `acp_adapter/model_catalog.py`, edit-approval modes extracted
  to `acp_adapter/modes.py`, new `content_refused` display handling in
  `server.py`). The three Dockerfile patches were re-validated against the
  v0.23.5 source (each is assertion/gate-guarded and fails the build if an
  anchor drifts on a future bump):
  - `tools/daemon_pool.py` is **byte-identical** v0.22.2→v0.23.5 — the 3.14
    fix is unchanged upstream; the build-time gate stays a regression net
    (still exercises the installed upstream module, no local override).
  - ACP cancel sed remains a **no-op guard** as designed — the fixed form
    `result.get("final_response") or ""` is at `server.py:1041`, the buggy
    `.get(..., "")` form is absent.
  - Turn-stall watchdog **re-verified clean**: `session.py` 2 hunks +
    `server.py` 8 hunks apply exactly once each, result is AST-valid, and all
    hooked symbols (`stream_delta_cb`, `_TurnCallbacks`,
    `request_hard_interrupt`, `cancel_event`, `is_running`, `runtime_lock`,
    `_claim_turn_or_queue`, `_finish_turn`) are present with identical counts
    across the bump. v0.23.5's refactors are additive and do not touch the
    turn lifecycle the watchdog hooks. Upstream still ships **no**
    stall/timeout mechanism, so the patch is still required.
- **No changes** to `jupyter-ai-hermes` (v0.1.7), `jupyter-ai-hermes-magics`
  (v0.5.2), or `jupyter-hermes-proxy` (v0.3.0): all three integrate at the
  ACP-0.9.0 protocol / `hermes dashboard --skip-build` contract, both of which
  v0.23.5 left unchanged (hermes still pins `agent-client-protocol==0.9.0` in
  its `[acp]` extra; `web_dist` path and `--skip-build` flag unchanged).
- **Dependency matrix note:** v0.23.5 pulls a newer pinned set (anthropic
  0.87→0.125, aiohttp 3.14.3→3.14.5, openai 2.54, certifi 2026.10.19,
  truststore 0.10.5, etc.). `requires-python >=3.11,<3.15` still holds for our
  3.14.7 container; `uv pip install` resolves it at build time, so any 3.14
  build failure surfaces as a loud build error.
- **Dashboard `web/` build migration: npm → pnpm workspaces + Node ≥ 26.**
  v0.23.5's dashboard is a pnpm workspace (`web/package.json` declares
  `@hermes/shared: workspace:*`, which npm cannot resolve) with hard `engines`
  (Node ≥ 26, pnpm 12.15.0; `npm` is refused by a repo preinstall guard). The
  old `npm install && npm run build` step no longer works. Because the base
  image ships Node 24 (needed by JupyterLab / code-server / dsh / agent-browser),
  we do **not** bump the image's runtime Node. Instead `web_dist` is built in a
  new isolated `node:26` Docker stage (`hermes_frontend`), mirroring upstream's
  own `frontend_build` stage: install pnpm 12.15.0 via `npm i -g` (Node 26 has
  no corepack), generate icons (`generate_icons.py`, needs Pillow+resvg-py),
  `node-deps.mjs --workspace web`, then `web.mjs --out hermes_cli/web_dist`.
  Only the resulting static `web_dist` is copied into the base image, so the
  runtime Node stays 24 and JupyterLab is untouched.
- **`uv pip install` override fix (pillow conflict).** v0.23.5 bumps hermes's
  `pillow` to 13.0.0, but it also depends on `browser-harness==0.1.13` (a new
  core dep), which hard-pins `pillow==12.3.0`. Upstream neutralizes this with a
  `[tool.uv] override-dependencies = ["Pillow==13.0.0", ...]` — but `uv pip
  install <dir>` runs in pip-mode and only reads those overrides from the
  *current directory's* `pyproject.toml`. Upstream builds from the repo root (or
  its lockfile) so the override applies; we install from a different CWD, so it
  was silently dropped and the build failed ("hermes-agent and pillow==13.0.0
  are incompatible"). Fix: extract hermes's own `[tool.uv] override-dependencies`
  from the cloned `pyproject.toml` at build time and pass them via the
  `UV_OVERRIDE` env var for the install. Re-deriving from the clone keeps it
  correct on any future hermes bump (empty list is a no-op).

## 0.2.83 (2026-10-20)

### Fixed
- **Hermes ran a cell's source in its own REPL instead of executing the notebook
  cell.** Root cause (not the hermes version): jupyter-ai 3.2.x (first shipped in
  image 0.2.78) demoted the `jupyterlab-notebook-awareness` frontend from a main
  dependency (3.1.x) to an optional extra, so a plain `jupyter-ai` install stopped
  pulling it in. That frontend publishes the focused cell into server-side YDoc
  awareness — exactly what `get_active_cell_id` / `run_cell` / `run_all_cells`
  read. Missing, `run_cell` failed "No active cell found" even with a focused
  cell, and hermes v0.22.x fell back to running the cell source in its own
  process (output in chat, notebook cell untouched). FIX: install
  `jupyterlab-notebook-awareness>=0.2.0,<0.3.0` (the range jupyter-ai 3.2.x
  declares) so the native path works again. This release also lands the
  previously-uncommitted 0.2.81 dsh/storage fixes, which are part of the live
  0.2.83 image.

## 0.2.81 (2026-10-18)

### Fixed
- **Storage widget: no-limit default for standalone runs.** `jupyter-storage-usage`
  is now 0.1.2 (was 0.1.0 in the image; 0.1.1 was an orphaned un-wired bump):
  the in-pod widget's `HARD_LIMIT_BYTES` default is `0` (unlimited) instead of
  `20Gi`. A bare `docker run` (standalone, no hub) now shows `💾 15Gi` with a
  "no limit" tooltip instead of the old hard-coded `…/ 20Gi`. **The hub is
  unchanged** — the hub-side package (`jupyterhub-storage-usage`, still 20Gi
  default + per-user `limits-overrides`) always injects the resolved limit into
  the pod env, overriding the in-pod default, so every hub keeps its limit
  including individual-user exceptions (ccha23). `UsageData` + the cleanup
  portal treat `hard_limit == 0` as "never over-limit, 0%, 'unlimited'" (no
  divide-by-zero, no false over-limit), and `parse_quantity` now accepts
  `"unlimited"`/`"none"` → 0.
- **dsh "cannot create default…" workspace error.** On first use dsh's
  `workspace-controller` creates the default Workspace at
  `<Documents>/deepseek-harness/default-workspace`, resolving `<Documents>` by
  shelling out to `xdg-user-dir DOCUMENTS`. In a headless container that binary
  is absent (or returns `$HOME`, which dsh explicitly rejects) → the error.
  Fix: install `xdg-user-dirs` (apt) + the `41-dsh-web` boot hook seeds
  `$HOME/Documents` and writes `~/.config/user-dirs.dirs`
  (`XDG_DOCUMENTS_DIR=$HOME/Documents`) before launching `dsh web`. Idempotent,
  best-effort (never blocks boot, never clobbers a real desktop config), and it
  runs in the notebook user's context so on the hub the seed persists on the
  NFS home across pod restarts.
- **Hide the dead dsh top-right "open in VS Code" icon.** That split button
  (`dsh-client-ui-open-in-app`) spawns a NATIVE desktop app
  (`code`/Cursor/Zed/JetBrains) via `dsh-host-open-in-app`, which needs a
  display manager the headless singleuser pod lacks — clicking it did nothing.
  `dsh-web-openinapp-hidden.py` (new build-time patch, same deterministic /
  fails-loud pattern as `dsh-web-tokenless.py`) no-ops the client plugin's
  `apply()` so the surface never renders. The working editor is unchanged: the
  JupyterLab **"VS Code" launcher tile** (jupyter-vscode-proxy → code-server,
  with the dsh extension baked in).

## 0.2.80 (2026-10-18)

### Changed
- **dsh-openai-shim 0.2.8: `dsh-proxy use` closes the seeding gap.** When a
  student adds/selects a provider *after* boot (fresh standalone container:
  empty `proxy.conf` at boot → the boot `seed-settings` skipped on "no
  provider selected"), `use` now seeds `~/.dsh/settings.yaml` from the
  provider just selected (seed-once: an existing student-edited file is never
  clobbered) and refreshes a running `dsh web` so the fresh default model is
  loaded (dsh reads `settings.yaml` at start). Without this, dsh fell back to
  its built-in `deepseek-flash`, which a scoped upstream key rejects as a
  misleading "API key is invalid". No-op on the hub (settings.yaml always
  exists from boot).

## 0.2.79 (2026-10-18)

### Changed
- **Bake the dsh routing env into the image.** `DEEPSEEK_BASE_URL`
  (`http://127.0.0.1:8090/v1`, the loopback shim endpoint — the shim port is
  the constant `DSH_SHIM_PORT` default 8090) and `DEEPSEEK_API_KEY`
  (`dsh-proxy-local`, a placeholder — dsh's `deepseek-official` provider
  hard-refuses to run without a key env present, but the shim ignores the
  inbound key; the real upstream key is the provider's `api_key` in
  `~/.dsh/proxy.conf`) are now `ENV` in the Dockerfile's dsh section. They are
  image architecture constants, not deployment policy (they were identical in
  all dsh-enabled hub values files). This makes local `docker run` behave
  identically to the hub — without the env, `docker run` dsh falls back to the
  real DeepSeek API and errors "no API key for provider route
  deepseek-official". Per-hub `extraEnv` copies can now be deleted (edbt done
  in 0.2.79; cs1302a/cs2310 on hold). Runtime override (pod `extraEnv` /
  `docker run -e`) wins over image `ENV`, so a future different shim port needs
  no ARG and no rebuild.

## 0.2.74 (2026-09-29)

### Fixed
- **Completed the non-litellm dsh fix.** 0.2.73 (dsh-openai-shim 0.2.4) only
  dropped dsh's `thinking` field, but the retry still failed: socratic/ai-test
  500'd on dsh's nonstandard `output_config:{effort:"high"}` field, and spark
  overflowed its 64k window (the shim's input estimator counted only
  `messages`, not the 24 tool definitions dsh sends). Bakes **dsh-openai-shim
  0.2.5**, which adds an `output_config` self-heal, a **stacking** retry loop
  (up to 3 attempts so multiple self-heals apply to one request), and a
  full-input estimator (`messages` + `system` + `tools`). Verified in-pod:
  spark (short + long), socratic, and litellm all answer cleanly.

## 0.2.73 (2026-09-29)

### Fixed
- **DeepSeek Harness fails on non-litellm providers (socratic/ai-test, spark)
  with `thinking: Value error, thinking.budget_tokens is required when
  thinking.type is 'enabled'`.** Not a shim bug and no litellm hardcoding —
  dsh 0.2.0-rc.1 sends `thinking: {type: "enabled"}` (no budget) to every
  provider, and the backends disagree about it. Bakes **dsh-openai-shim
  0.2.4** into the image, which self-heals it the same way it already handles
  `max_tokens`: on a 400 about the `thinking` field, drop the field and retry
  once. Makes socratic + spark work, leaves litellm untouched, and is generic
  (any backend), not per-provider. Verified in-pod against the live backends
  (spark 400→retry→200 with the self-heal logged; socratic 200).

## 0.2.72 (2026-09-29)

### Fixed
- **DeepSeek Harness "duplicate message_start / MALFORMED_RESPONSE" — the dsh
  0.2.0-rc.1 Anthropic `/v1/messages` stream is malformed by LiteLLM and dsh's
  client rejects it.** dsh 0.2.0-rc.1 switched from OpenAI
  `/v1/chat/completions` to the Anthropic `/v1/messages` protocol, but LiteLLM
  1.88.0's Anthropic adapter emits **two** `message_start` SSE events (same
  message id) for a single message. dsh's strict client rejects the duplicate:
  `MALFORMED_RESPONSE: duplicate message_start` → the whole turn fails. Fix in
  `dsh-openai-shim` (0.2.2 → 0.2.3): the SSE forwarder now runs a
  `_SSEMessageStartDedup` filter that drops a repeat `message_start` carrying
  the same message id (a well-formed Messages stream has exactly one),
  forwarding every other byte unchanged. Two non-obvious traps found while
  verifying in-pod: (1) the upstream is `Transfer-Encoding: chunked` and the
  shim reads the raw wire (`resp.fp.read1`), so the FIRST event arrives with a
  hex chunk-size line (`2be\r\n`=666) glued to its front — the detector matches
  the `event: message_start` LINE anywhere in the event, not at position 0;
  (2) `dsh-proxy restart` hits the idempotent `ensure_shim` path (port still
  open) and does NOT respawn the daemon, so a live in-pod verify requires
  killing the daemon PID + `dsh-proxy ensure` (and the new PID must start
  AFTER the file mtime or it loads the old code from memory). 6 new tests
  (unit + end-to-end with a LiteLLM-shaped chunked duplicate-start fake
  upstream); 91 tests pass. In-pod-verified against the real LiteLLM before
  this build: 3 consecutive live requests each return exactly one
  `event: message_start`.
  NOTE: the duplicate is generated UPSTREAM by LiteLLM (a direct
  `/v1/messages` call, bypassing the shim, shows the two events) — the shim is
  the durable, in-path place to normalize it; this is the same category as the
  existing `reasoning_effort`/`max_tokens` rewrites.

## 0.2.71 (2026-09-28)

### Upgraded
- **dsh 0.1.5-rc.2 → 0.2.0-rc.1** (the `next` tag — no longer alpha). The
  `@deepseek-ai/dsh` family is bumped via the deterministic staged install:
  `dsh-stage-package.json` overrides + `dsh-stage-package-lock.json` were
  regenerated for the 0.2.0-rc.1 family (289 overrides, top-level
  `@deepseek-ai/dsh@0.2.0-rc.1`, `npm ci` lockfile-driven). Verified in a
  node:24 rehearsal before building: `npm ci` clean, `dsh-sandbox-local`
  resolvable by the Cordis plugin loader (the 0.2.67 boot-crash class is
  absent in the staged layout), and `dsh web` boots and serves **HTTP 200**
  (no plugin crash) — the exact failure the in-build boot gate exists to catch.

### Changed
- **`dsh-web-tokenless.py` — Patch C (`authenticatedUrl`) regex updated.**
  0.2.0-rc.1 dropped the `url.search = ""` / `url.hash = ""` lines that the
  old regex anchored on, so the token-appending line is now matched with the
  `return url.href` that follows (present in both 0.1.5-rc.2 and 0.2.0-rc.1 →
  version-resilient). Patches A (`isAuthenticated`) and B (`requestRejection`)
  were unchanged by the bump.
- **`dsh-web-subpath.py` REMOVED (dead code).** dsh 0.2.0-rc.1 ships the web
  SPA **already base-aware**: `<base href="./">` is hardcoded in
  `dsh-host-frontend-static`, and the RPC / api / WS / export routes use
  `document.baseURI` + leading-slash stripping (`.slice(1)`). The old patcher's
  8 exact-match patches target pre-0.2.0 source that no longer exists, so it
  would have failed the build. Its function now ships in the package, so the
  patcher + its Dockerfile block are deleted. A **new build-time gate** asserts
  the two base-aware markers (`base href="./"` in host-frontend-static,
  `document.baseURI` in the api-gateway client) so a future dsh bump that ever
  regresses to an origin-absolute SPA fails the build loudly instead of
  shipping a blank student UI under the code-server proxy subpath.

## 0.2.68 (2026-09-26)

### Fixed
- **dsh web actually boots again — the 0.2.67 regression is root-caused and
  fixed for good (no self-referential pin, fully deterministic).** A student
  hit the hang this release set out to stop: the DeepSeek-harness launcher
  (Jupyter Server Proxy → `dsh web`) hung because `dsh web` **crashed at boot**
  (`Error: dsh: plugin(s) failed to load: @deepseek-ai/dsh-sandbox-local`),
  so the proxy forwarded to a dead backend. 0.2.67's layout-agnostic patchers
  masked the REAL cause: `dsh --version` runs fine (it never loads the sandbox
  plugin), so the build's green version/marker gates gave false confidence.
  - **Root cause:** a bare `npm install -g '@deepseek-ai/dsh@0.1.5-rc.2'` pins
    only the top-level `dsh`; its ~240 `@deepseek-ai/*` deps use **caret
    ranges** that re-resolve to whatever is newest at build time. After the
    `0.1.5-rc.3` family was published (post-0.2.64) the carets floated to rc.3,
    which NESTS `dsh-sandbox-local` (a devDep of `dsh`, prod dep of
    `dsh-base`) where dsh's Cordis plugin loader
    (`createRequire(...).resolve`, which follows only dependencies/
    peerDependencies — NOT devDependencies) cannot reach it.
  - **Fix — deterministic staged install (public npm only, no registry pin):**
    dsh is now installed as a private **staged project** at
    `/opt/conda/lib/dsh-stage` — a `dsh-stage-package.json` depending on
    `@deepseek-ai/dsh@0.1.5-rc.2` with `overrides` pinning the ENTIRE 241-package
    `@deepseek-ai` family to the exact rc.2 versions, locked bit-for-bit in a
    committed `dsh-stage-package-lock.json`. `npm ci` reproduces that exact tree
    on every build, so **no caret range can ever float again**. A `dsh` symlink
    is placed on PATH (`/opt/conda/bin/dsh`) so the `41-dsh-web` boot hook needs
    no change.
  - **Why staged (project) not flat global:** the flat
    `npm install -g <241 pkgs>` layout over-discovers `cordis-plugin-hmr`,
    which requires `node --expose-internals` — not allowed via `NODE_OPTIONS` —
    and crashes the bare `dsh web --port 3080` production launch. The staged
    project layout is the one dsh's plugin loader + HMR service accept under the
    bare launch (verified: 200, real UI, no plugin crash).
  - **New end-to-end build gate** (`dsh_web_boot_gate.sh`): the build now
    actually LAUNCHES `dsh web` (throwaway DSH_HOME/port) and requires an HTTP
    2xx/3xx from the index before it passes — closing the gap where
    0.2.67's per-file patch markers were green but the server never started.
  - The subpath gate's syntax check is now LIVE: it was
    `find … -exec node --check {} \;` (find does not propagate `-exec`'s exit
    status, so a real syntax error passed silently); it is now
    `find … -print0 | xargs -0 -r -n1 node --check` (verified: a broken file
    fails the gate).
- Reverts the 0.2.67 "green build / broken runtime" state: `dsh web` boots and
  serves the tokenless, subpath-aware harness UI (verified in-image end to end
  before this build: `npm ci` → patches → bare `dsh web` → HTTP 200).

## 0.2.67 (2026-09-25)

### Changed
- **dsh web patching is now layout-agnostic (no self-referential image pin).**
  The 0.2.66 attempt stopped the npm caret-range float by `COPY --from`-ing the
  whole `@deepseek-ai` tree out of the PRIOR `divenb:0.2.64` image. That was
  rejected: it made the build self-referential (image N copies from tag N-1 of
  the SAME image), hard-required that old tag stay pullable in every cluster's
  registry, and committed the internal `registry.dive4dec.svc.cluster.local`
  hostname into the public Dockerfile. This release reverts to a plain
  `npm install -g '@deepseek-ai/dsh@0.1.5-rc.2'` and instead makes the two
  build-time patchers find their target files wherever npm puts them:
  - `dsh-web-tokenless.py` — `find_target()` tries the hoisted base
    (`…/dsh/node_modules/@deepseek-ai/`), then the nested base
    (`…/dsh-web-app/node_modules/@deepseek-ai/`), then a conservative
    `glob` last-resort, and fails loudly if the file is truly absent.
  - `dsh-web-subpath.py` — `_resolve_base()` picks the first candidate base
    where ALL five target files exist (else locates each by glob and fails on
    missing/mixed — never a silent half-patch).
  - Both Dockerfile verification gates now resolve paths via
    `find "$DSH_BASE" -path '…'` instead of a hardcoded hoisted path.
  Layout is set by what the caret ranges resolve to at install time (a fresh
  top-level `dsh@0.1.5-rc.2` install today resolves the rc.3 family and nests
  `@deepseek-ai/*`); both the fresh nested install and the 0.2.64 hoisted tree
  were verified against the real scripts + exact gate commands before the build.
- **CERN ROOT rebuilt against C++23** (`root_cxx_standard=23` next to
  `root=6.40.*`), carried over from the 0.2.65 work. The root mamba install
  runs inside a bounded retry loop (`timeout -k 60 900 …`, up to 5 attempts)
  because `mamba --quiet` has no read timeout and a fresh cxx23 `root_base`
  download (not in the layer cache, 0.2.64 baked cxx20) can wedge on a
  half-open conda-CDN connection.

## 0.2.63 (2026-09-22)

### Changed
- **dsh shim: single startup orchestrator, no hardcoded provider (dedup +
  deployment-agnostic).** The shim's "sync providers + start/restart the daemon"
  logic existed in TWO places — the image's `before-notebook.d` boot hook (bash)
  AND every hub values file's mounted `jupyter_server_config` (a Python block).
  That duplication is how the course hubs (cs1302a/cs2310) drifted from edbt:
  they never got the 0.2.61 values-file copy and stayed on the 0.2.49 model.
  - (a) NEW `dsh-proxy ensure` subcommand (shim) is now the ONLY place the
      logic lives: it syncs the deployment's `DIVEAI_*`/`LITELLM_*` entries into
      `~/.dsh/proxy.conf`, then STARTS the daemon if down or RESTARTS it if the
      sync changed anything (unchanged + running → no-op). `dsh-proxy ensure`
      is what the boot hook calls now.
  - (b) The image's `40-dsh-proxy` hook's manual bash sync+start+status is gone —
      replaced by a single `dsh-proxy ensure` call.
  - (c) The duplicated Python sync block is REMOVED from the hub values files
      (edbt.yaml; the course files never had it). Their `jupyter_server_config`
      now carries only a pointer comment.

### Fixed
- **Removed the hardcoded `--default-provider litellm` from the image.** The
  image is deployment-agnostic and may be deployed to clusters whose default
  dsh provider is not litellm; baking one in was a fragile coupling. The
  first-run default is now DEPLOYMENT POLICY: the shim's `ensure`/`sync` read it
  from the `DSH_PROXY_DEFAULT_PROVIDER` pod env (unset → nothing forced, the
  student keeps/picks their own). Each hub values file now declares its own
  `DSH_PROXY_DEFAULT_PROVIDER` in `extraEnv` (edbt + cs1302a + cs2310 = `litellm`,
  preserving prior behavior). A unit test (`test_ensure_no_hardcoded_default`)
  locks in that the package forces no provider when the env is unset.
- **Removed the hardcoded dsh model name (`Socrates`) and `contextWindow`
  (262144) from the image.** The `40-dsh-proxy` boot hook used to bake a fixed
  `~/.dsh/settings.yaml` (model `Socrates`, `contextWindow: 262144`) into the
  first boot — the same fragile coupling as the provider, and both values are
  discoverable. Now the hook calls a new `dsh-proxy seed-settings` which, on
  first boot only, **discovers** the model name and its `contextWindow` from
  the deployment provider's `/v1/models` (exactly how hermes discovers them).
  The model is deployment policy — `DSH_DEFAULT_MODEL` in `extraEnv`
  (edbt + cs1302a + cs2310 = `Socrates`, preserving prior behavior); unset →
  the first model the endpoint advertises. The window is omitted rather than
  fabricated when it can't be discovered (the shim self-heals it from the first
  context-length 400). Seeded only when `settings.yaml` is absent, so a
  student's edits survive (tests: `test_seed_*`, incl. a regression asserting
  the package contains no baked model name or window).
- Fixed stale comments that referenced a nonexistent in-pod `dsh-proxy-config.py`
  ("mounted below, invoked from jupyter_server_config.py") and the outdated
  0.2.49 "default DiveAI, student-overridable" model — the real mechanism is the
  image boot hook + `dsh-proxy ensure` + `dsh-proxy seed-settings`.

### Notes
- Shim: `dsh-openai-shim` v0.2.0 → v0.2.1 (new `ensure` command + tests).
- Behavior for the three current hubs is unchanged (litellm still the first-run
  default) — it is now expressed in the values file instead of the image, so the
  same image can serve a cluster with a different default.

## 0.2.62 (2026-09-21)

### Fixed
- **dsh-openai-shim: context-window-aware `max_tokens` (fixes the sglang/vLLM
  "context length" 400).** 0.2.61's per-provider `token_cap` clamped the
  *output* limit, but sglang/vLLM report `max_model_len` as the *total* context
  window (input + output), so a large prompt + large `max_tokens` still overflowed
  and 400'd. The shim (now `dsh-openai-shim` 0.2.0) stores both `token_cap` and
  `context_window`, clamps `max_tokens = min(cap, window − est_input − 128)`,
  and self-heals a remaining context-window 400 by retrying once with the
  server-reported input count and persisting the window.
- **Build gate** updated for the 4-tuple `resolve_upstream` (now also returns the
  context window).

### Changed
- Bumped `divenb` version to `0.2.62`.

## 0.2.61 (2026-09-21)

### Added
- **dsh-openai-shim: per-provider completion-token cap, auto-discovered.**
  `dsh-proxy use --base` probes `/v1/models` to learn the upstream's output limit
  and stores it as the provider's `token_cap`; the shim clamps `max_tokens` to it
  and self-heals a completion-cap 400 (parses the server-reported cap, retries,
  persists). `dsh-proxy use` now restarts the shim after changing providers
  (was stop-only, leaving a dead endpoint).

### Changed
- **Deployment-agnostic build gate wired into the Dockerfile**
  (`dsh_shim_deployment_agnostic_gate.py`): fails the build if a deployment host
  or the old hardcoded provider catalog reappears in the package, and
  functionally verifies file-based (env-inert) resolution + the
  sync-never-clobbers contract. Re-run after any dsh-openai-shim refactor.
- **`before-notebook.d/40-dsh-proxy` runs `dsh-proxy sync` before daemon start.**
  Upserts the deployment's `diveai`/`litellm` entries from the pod
  `DIVEAI_*`/`LITELLM_*` env into `~/.dsh/proxy.conf` on every start (key
  rotation + endpoint moves propagate without a rebuild; student-added providers
  untouched; first-run default `litellm`). Best-effort — a sync failure never
  blocks notebook boot.

## 0.2.60 (2026-09-21)

### Changed
- **dsh providers now live in `~/.dsh/proxy.conf` (hermes-style sync).**
  proxy.conf is the SINGLE source of truth for ALL providers — the
  deployment's (`diveai` / `litellm`) and any number of student-added custom
  ones. The 0.2.59 `DSH_PROXY_<NAME>_BASE/_KEY` pod env vars are gone; the
  shim resolves providers purely from the file (verified env-inert by the
  build-time gate).
  - **Sync on every notebook start** (before-notebook.d hook + jupyter
    server config): `dsh-proxy sync` upserts the `diveai` / `litellm` entries
    from the spawner's `DIVEAI_*` / `LITELLM_*` env — key rotation and
    endpoint moves propagate without a rebuild, student-added entries are
    never touched, and the first-run default (`litellm`) is set once. The
    shim restarts only when something actually changed (or is down).
  - The hub `pre_spawn_hook` no longer maps `DIVEAI_*/LITELLM_*` onto
    `DSH_PROXY_*`; the values file (`DIVEAI_API_BASE/_KEY`,
    `LITELLM_API_BASE`) stays the single endpoint/key source for both hermes
    and dsh.
- **`dsh-proxy use` accepts ANY provider name.**
  `dsh-proxy use myprovider --base https://host/v1 --key sk-...` adds a
  custom provider of any name (multiple allowed) and switches to it; a bare
  `dsh-proxy use <name>` switches to an existing one; omitting `--key`
  forwards the caller's Authorization as-is. New `dsh-proxy list` shows all
  configured providers with the current one flagged.
- **Build-time gate rewritten** for the file-based contract: no deployment
  hosts in the package, resolution is env-inert, and `sync_deployment`
  must upsert + set first-run default without clobbering student entries.

## 0.2.59 (2026-09-21)

### Changed
- **dsh-openai-shim made deployment-agnostic (superseded by 0.2.60's
  file-based sync, kept for history).** No hardcoded provider endpoints /
  URLs in the package; a named provider resolved from
  `DSH_PROXY_<NAME>_BASE/_KEY` pod env; the hub `pre_spawn_hook` mapped
  `DIVEAI_*/LITELLM_*` onto `DSH_PROXY_*`; `dsh-proxy use <name>` accepted
  any deployment-defined name and failed fast with the exact env var to
  define; build-time gate added.

## 0.2.58 (2026-09-20)

### Changed
- **code-server 4.133.0 → 4.138.0.**
- **Continue.continue extension removed** from the image (no longer installed).
- **hermes-agent v2026.8.31 (0.21.0) → v2026.9.14 (0.21.3).** Upstream
  refactored `acp_adapter`, so the three Dockerfile patches were re-validated
  and re-ported against the 0.21.3 source (each is assertion/gate-guarded and
  fails the build if an anchor drifts on a future bump):
  - `tools/daemon_pool.py` 3.14 override regenerated from the 0.21.3 base — it
    now preserves the new contextvar-propagating `submit()` (the
    `UnscopedSecretError` fix under the multiplexed gateway) plus the 3.14
    `_create_worker_context()` guard.
  - ACP cancel sed reduced to the one still-relevant fix (the
    `final_response=None` → `None.startswith()` crash); the "junk output after
    cancel" bug was refactored upstream (block now uses a local `suppress` var,
    import still in use).
  - Turn-stall watchdog re-ported to the new structure: `SessionState`
    activity fields, `SessionManager.all_states()`, and the streaming-callback
    wrappers now target the per-turn `_TurnCallbacks` dataclass (`cbs.*`,
    `stream_delta_cb`) instead of the old local callback vars.
- **acp-client stays at 0.2.0** — already the latest published version on the
  marketplace.

## 0.2.51 (2026-09-18)

### Added
- **In-editor dsh chat via the `Jager.dsh-vscode` code-server extension.**
  Baked into the code-server system extensions dir (NFS-proof, the same dir as
  the other ~15 built-in extensions). Students get the `@dsh` chat participant
  in the native Chat panel, a secondary sidebar / standalone chat window,
  `@file`/`@session`/`@agent` mentions, image attachments, model/preset/permission
  controls, and turn-level Git rollback — no marketplace install step.
- The extension is a **client to the `dsh web` server** (it auto-starts
  `dsh web` on code-server startup via `dsh.autoStart`). Verified in-pod:
  `engines.vscode ^1.90.0` is satisfied by code-server 4.133.0 (Code 1.133.0).

### Changed
- **dsh runtime: PyPI `deepseek-harness-sdk==0.1.5rc1` → npm
  `@deepseek-ai/dsh@0.1.5-rc.2`.** The PyPI build was the *SDK-focused*
  distribution whose baked Node SEA snapshot omitted the web-app frontend
  (`dsh web` crashed with `Cannot find package
  '@deepseek-ai/dsh-session-title-llm'`). The npm distro is the *complete*
  package (CLI + `dsh web` + ACP + the web-app frontend packages).
- **No provider config required for the web chat.** The npm `dsh`'s deepseek
  provider reads `DEEPSEEK_BASE_URL`/`DEEPSEEK_API_KEY` from the environment
  (source-confirmed: "DEEPSEEK_BASE_URL wins when set"), and the spawner already
  injects `DEEPSEEK_BASE_URL=http://127.0.0.1:8090/v1` + a per-user key — so the
  in-editor chat auto-routes through the same in-pod `dsh-openai-shim` →
  Socrates that the terminal dsh CLI uses. One config drives both.
- The `dsh-openai-shim` boot hook (`before-notebook.d/40-dsh-proxy`) is
  unchanged — it still starts the `:8090` proxy at pod spawn.

### Notes
- The extension is shipped as a version-pinned VSIX in the repo
  (`extensions/dsh-vscode-0.13.17.vsix`). To bump it: download the new VSIX
  (gunzip the marketplace vspackage), replace the file, update the `COPY` +
  `--install-extension` line in the Dockerfile.

## 0.2.50 (2026-09-17)

### Fixed (three boot-breaking bugs found by throwaway-pod verification)
- **The `before-notebook.d` hook was `40-dsh-proxy.sh`; `start.sh`'s
  `run-hooks()` *sources* `*.sh` files, so the hook's `exit 0` would have
  terminated `start.sh` itself and the Jupyter server would never start.**
  Renamed to `40-dsh-proxy` (no extension) — `run-hooks()` *executes* other
  executable files as child processes, where `exit` is safe.
- **The hook's "already running?" guard (`grep -q running`) matched the
  substring in "not running", so the daemon was never started on a fresh pod.**
  `dsh-proxy status` now returns a real exit code (0=running, 1=not) and the
  hook branches on it.
- **`dsh-proxy serve` (the daemon) never wrote its pidfile, so
  `dsh-proxy use <provider>` couldn't stop the running shim to pick up the new
  provider.** `serve` now writes/removes its own PID.

### Changed
- **Default provider is now LiteLLM** (the per-user key, verified
  end-to-end). DiveAI is deliberately not the default:
  `dive.cs.cityu.edu.hk/ai/v1` 404s on `/chat/completions` and is therefore not
  an OpenAI-chat endpoint dsh can speak to. It remains available via
  `dsh-proxy use diveai` should it gain such a path.

### Notes
- 0.2.50 is a **clean re-tag of the fixed build**. The 0.2.49 tag already in
  the registry is the pre-fix build (the three bugs above). Because the spawner
  uses `imagePullPolicy: IfNotPresent` and a verification pod already pulled the
  broken 0.2.49 to a node, reusing the tag risked serving the stale cached
  image — 0.2.50 avoids that.

## 0.2.49 (2026-09-17)

### Removed
- **The `jupyter-ai-dsh` ACP persona** (added in 0.2.48, same-day). dsh is now
  driven through the **`dsh-openai-shim` proxy** — the intended, dsh-native way —
  instead of a Jupyter AI persona. The persona fought dsh's design (it had to
  invent a per-session working dir dsh never asked for; a home-wide `glob`
  overflowed the model context and deadlocked the ACP turn). The persona package
  and its `--build-context` are removed from the image.

### Added
- **dsh proxy as a first-class in-pod service** (`before-notebook.d` boot hook,
  `divenb/before-notebook.d/40-dsh-proxy.sh`): starts the `dsh-openai-shim`
  daemon as the notebook user on `127.0.0.1:8090`, reading the provider from
  `~/.dsh/proxy.conf`. This is the (a3) model — dsh is used from the terminal /
  code-server (VS Code) already in the image, with the loopback proxy as the
  shared OpenAI-compatible endpoint. Multi-session / multi-folder is free: the
  proxy is stateless; each dsh workspace carries its own working dir.
- **`dsh-proxy` CLI** (in `dsh-openai-shim`): `show` / `use diveai|litellm|custom`
  / `status` / `init` / `serve`. Default provider is **LiteLLM** (the per-user
  key, verified end-to-end). **DiveAI is deliberately not the default** —
  `dive.cs.cityu.edu.hk/ai/v1` 404s on `/chat/completions`, so it is not an
  OpenAI-chat endpoint dsh can speak to (it is kept as an option via
  `dsh-proxy use diveai`). The choice is persisted to `~/.dsh/proxy.conf`
  (NFS home) and **never clobbered** on restart (mirrors the jupyter-ai-hermes
  default-provider pattern).
- **`DEEPSEEK_BASE_URL` / `DEEPSEEK_API_KEY`** in the spawner `extraEnv` point
  dsh at the loopback proxy, so any dsh invocation (terminal, code-server, VS
  Code) works with no extra setup. The per-user `LITELLM_API_KEY` already in the
  pod env is picked up by the proxy at serve time.

### Notes
- 0.2.49 is **not** a superset of 0.2.48 — the persona that 0.2.48 added is
  gone. If you deployed 0.2.48 expecting a dsh entry in Jupyter AI, it is no
  longer there by design; use the proxy instead.

## 0.2.48 (2026-09-17)

> **Superseded:** the `jupyter-ai-dsh` persona added here was **removed in
> 0.2.49** in favor of the in-pod proxy. Do not target 0.2.48 for the persona.

### Added
- **`jupyter-ai-dsh` — a dsh ACP persona for Jupyter AI** (new repo,
  `~/dive-deploy/jupyter-ai-dsh`). It drives `dsh --profile acp` as the agent
  backend, mirroring `jupyter-ai-hermes`. Before every message it:
  1. lazily starts the `dsh-openai-shim` sidecar (`ensure_shim()`, in a worker
     thread so it never blocks the server's event loop);
  2. writes a `--patch` overlay that overrides the `acp` profile's LLM
     provider + model (the only supported way to select a model — there is no
     `--model` flag); the correct overlay id is `acp` (verified via
     `--dump-config`; `dsh-acp` is a silent no-op);
  3. points `DEEPSEEK_BASE_URL` / `DEEPSEEK_API_KEY` at the shim (dummy key —
     the shim injects the real `DSH_SHIM_UPSTREAM_KEY` upstream);
  4. injects live notebook context (active notebook + current cell) and the
     `jupyter-mcp-cli` tool docs, reusing `jupyter_ai_hermes.jupyter_context`
     and `MCP_TOOLS_DOC` so the two personas stay in lockstep.

- **Install:** added to the `divenb` build as a new `--build-context
  jupyter-ai-dsh=...` and installed with `uv pip install --system --no-deps`
  after `jupyter-ai-hermes` and `dsh-openai-shim` (its two runtime deps are
  local build-context packages already present in the image — a plain install
  would try to fetch them from PyPI and fail). A build-time sanity check
  imports `jupyter_ai_dsh.dsh` to prove the chain resolves.

### Notes
- The persona is **inert until `DSH_SHIM_UPSTREAM` is set** in the spawner env;
  without it, `before_agent_subprocess` raises `PersonaRequirementsUnmet` and
  Jupyter AI marks the persona unavailable instead of failing every message.
- Model / provider / profile are overridable via `DSH_ACP_MODEL` /
  `DSH_ACP_PROVIDER` / `DSH_ACP_PROFILE` (defaults `Socrates` /
  `deepseek-official` / `acp`). The model overlay file defaults to
  `/tmp/dsh-acp-model.yml` (ephemeral) so it stays off the NFS home.
- 5 unit tests cover the model-patch writer, the executable argv, the
  `before_agent_subprocess` env plumbing, and the no-upstream guard.

## 0.2.47 (2026-09-17)

### Added
- **DeepSeek Harness (`dsh`) + `dsh-openai-shim`.** The image now ships the
  dsh agent runtime and a small OpenAI-compatible shim that adapts dsh's
  `deepseek-official` route to any OpenAI-compatible endpoint (Socrates /
  LiteLLM / sglang / vLLM). The shim remaps `reasoning_effort` (dsh hard-injects
  `high`, which Socrates rejects) and clamps `max_tokens` to the model's context
  window — the two param mismatches that otherwise 400.

- **Layering:** the dsh runtime (~262MB, self-contained Node binary, "exe mode"
  — no system `node` needed at runtime) and the shim install into the **conda
  env** (`/opt/conda`) via `uv pip install --system` — the ephemeral image layer,
  exactly like every other package in this image (never `--user` / `~/.local`).
  Only `DSH_HOME` (`$HOME/.dsh`) is written, and dsh writes it **itself** at
  runtime (profiles / sessions / user plugins) into the **NFS-mounted home**.
  A fresh home is fine — dsh auto-initializes its profile skeleton on first use.

- **`pnpm`** installed into conda — needed only for `dsh plugin add` (installing
  user plugins into `DSH_HOME`); running dsh needs no pnpm.

- **`dsh-openai-shim` package** (new repo, `~/dive-deploy/dsh-openai-shim`):
  zero-dependency stdlib-only proxy. `python -m dsh_openai_shim.cli serve` /
  `dsh-openai-shim serve`, plus a library API
  (`apply_rewrites`, `make_handler`, `ensure_shim`, `stop_shim`) and an
  `ensure_shim()` lazy-spawn helper so a persona/magic can start the sidecar as
  the current user with no init-system hook (mirrors how `%%hermes` lazily
  spawns `hermes acp`). 14 tests, incl. an end-to-end run against a local fake
  OpenAI upstream.

### Notes
- dsh is a **developer preview** with breaking changes — pinned to
  `deepseek-harness-sdk==0.1.5rc1` deliberately.
- The shim is **opt-in per hub**: it reads `DSH_SHIM_UPSTREAM` /
  `DSH_SHIM_UPSTREAM_KEY` from the spawner environment. With no env set it does
  nothing — the image change is inert until a hub wires it up. The real endpoint
  key lives only in the shim; dsh connects with a dummy key.

## 0.2.46 (2026-09-07)

### Upgrades
- **Thonny 4.1.7 → 5.0.0.** The IDE for students is now Thonny 5, the
  Tkinter-based rewrite. Thonny 5 drops the Qt/PyQt5 backend (4.x was Qt),
  so it is installed from PyPI into the conda env (`uv pip install
  thonny==5.0.*`) instead of the Ubuntu apt package, which is stuck at
  4.1.7. The apt `thonny` package (and its PyQt5 deps) is removed from the
  base image; the conda env already ships tkinter 8.6. The `.desktop`
  launcher and icon are regenerated from the PyPI wheel (which ships
  neither). New conda deps pulled automatically: mypy, pyserial, wheel.

## 0.2.45 (2026-09-07)

### Upgrades
- **jupyter-ai-hermes-magics 0.5.1 → 0.5.2.**

### Fixed
- **Dark-theme readability of the `%%hermes` streaming output.** The live
  "thinking" response box and the "Tool calls (N)" rows were now theme-aware
  (JupyterLab `--jp-*` tokens) instead of a fixed light background, so the
  thinking text is legible under the dark theme (see magics 0.5.2).

## 0.2.44 (2026-09-07)

### Upgrades
- **jupyter-ai-hermes-magics 0.5.0 → 0.5.1.**

### Fixed
- **ACP turn-stall watchdog (server-side).** A `%%hermes` turn that wedged
  (hung LLM stream / stuck approval) left `state.is_running` stuck `True`, so
  every later prompt was folded in as a "correction" and the cell returned
  *"Redirected the active turn with your correction."* with no answer. The
  Dockerfile now applies an assertion-guarded `patch_acp_adapter.py` that adds
  a background turn-stall watchdog to the installed `acp_adapter/server.py`:
  after `HERMES_ACP_TURN_STALL_TIMEOUT` seconds (default 300) of no activity,
  a running session is hard-interrupted via the existing `cancel()` /
  `request_hard_interrupt(tool_reason="turn_stall")` path. A new in-build
  functional gate (`hermes_acp_watchdog_gate.py`, no LLM) drives the real
  patched `prompt()` with a fake agent and asserts a wedged turn is rescued
  while a healthy turn is left alone — the build fails if the patch
  regresses or its anchors drift.
- **`%%hermes` redirect-ack recovery + stderr drain (client side).** Shipped in
  magics 0.5.1: the magic detects the redirect ack, cancels the stuck server
  turn (`cancel_server_turn()`), retries once, and surfaces a clear
  "session still wedged — run `%hermes reset`" error instead of a bogus
  transcript; the ACP subprocess stderr is now drained so the pipe buffer can
  no longer fill and wedge the channel; a 300 s prompt timeout now raises a
  meaningful message.

## 0.2.40 (2026-08-26)

### Upgrades
- **jupyterlab-pwa 0.1.1 → 0.2.0** — PWA name is now configurable via
  environment variables (`JUPYTERLAB_PWA_NAME`, `JUPYTERLAB_PWA_SHORT_NAME`,
  `JUPYTERLAB_PWA_DESCRIPTION`), read at server startup. The image stays
  neutral (default `Jupyter`); per-hub display names are set via
  `singleuser.extraEnv` in values/hub (edbt → `EDB JHub`).

## 0.2.39 (2026-08-25)

### Fixes
- **Fix all Hermes tools broken on Python 3.14** (`DaemonThreadPoolExecutor
  has no attribute '_initializer'`).
  hermes-agent v2026.8.19 (0.20.5) ships `tools/daemon_pool.py` with
  `DaemonThreadPoolExecutor._adjust_thread_count` hard-coded to the CPython
  3.8–3.13 `ThreadPoolExecutor` private API (`self._initializer` /
  `self._initargs` passed to `_worker`). CPython 3.14 removed those
  attributes (the initializer now lives in a `WorkerContext` created via
  `self._create_worker_context()`, and `_worker`'s signature changed to
  `_worker(exec_ref, ctx, work_queue)`). Because Hermes routes **every**
  tool call through a `DaemonThreadPoolExecutor` (`agent/tool_executor.py`),
  the first tool dispatch on 3.14 raised
  `AttributeError: 'DaemonThreadPoolExecutor' object has no attribute
  '_initializer'` and every tool — Jupyter MCP, terminal, `read_file`,
  `web_search`, `execute_code` — failed for the rest of the session.
  This image runs Python 3.14, so the `%%hermes` persona was fully broken
  (its "MCP is down" self-diagnosis was a red herring — the MCP server on
  `localhost:3001` was fine; the agent's own tool dispatcher was crashing).
  Fix: the Dockerfile now overwrites the installed
  `site-packages/tools/daemon_pool.py` with `hermes_daemon_pool_314.py`
  (byte-identical to upstream except a `sys.version_info >= (3, 14)`
  guard in `_adjust_thread_count`) and runs `hermes_daemon_pool_gate.py`
  in the build — a self-contained gate (no third-party deps) that
  exercises the installed module: submit/results, daemon flag,
  `_threads_queues` absence, initializer/initargs, and a wedged-worker
  exit check in a subprocess pinned to site-packages. The build fails if
  the fix regresses. Re-run/verify this step after any hermes-agent
  version bump.

## 0.2.38 (2026-08-22)

### Upgrades
- **code-server 4.131.0 → 4.133.0**
- **Obsidian 1.13.4 → 1.13.7** (1.13.8 shipped no Linux desktop build, only an APK)
- **emsdk 6.0.5 → 6.0.8**
- **TurboVNC 3.3 → 3.3.1**
- **micromamba 2.8.1-1 → 2.9.0-0** (re-resolves the conda env on build)
- **hermes-agent v2026.7.30 → v2026.8.19** (version 0.20.5)
  - `agent-client-protocol` is still pinned `==0.9.0` by the `[acp]` extra, so the
    Dockerfile's final ACP pin and the `jupyter-ai-hermes` workaround are unchanged.
  - The two `acp_adapter/server.py` cancel/stop-button sed patches still apply
    (code at the same logical location).
  - `HERMES_NIX_BUILD=1` and the `web_dist` build+copy steps are still required
    (`web_dist/` remains gitignored, not in package-data).
  - Hermes' Matrix extra now pins `mautrix 0.21.1` / `aiohttp-socks 0.11.0` /
    `asyncpg 0.31.0` / `aiosqlite 0.22.1` — identical to the versions the
    Dockerfile installs separately, so no dependency conflict.

### Fixes
- **Obsidian .desktop path**: since 1.13.7 the desktop file is
  `md.obsidian.Obsidian.desktop` (was `obsidian.desktop`). The wrapper
  `sed` now globs `*bsidian*.desktop` under `/usr/share/applications`, so the
  `Exec=` rewrite no longer fails with "No such file or directory".
- **Pin `evcxr_jupyter` to 0.21.1**: the Rust-kernel step previously ran an
  unpinned `cargo install evcxr_jupyter`, which re-resolves to the latest when
  the layer is rebuilt. 0.22.0 depends on rust-analyzer crates requiring
  rustc 1.95, but apt's rustc is 1.93 → build failure. Pinned to 0.21.1
  (the documented working version) to keep the build reproducible.

## 0.1.4 (2026-08-01)

### Fixes
- **ACP version conflict (Hermes chat)**: `hermes-agent[acp]` pins
  `agent-client-protocol==0.9.0` (needs `ModelInfo` in `acp.schema`), but
  `jupyter-ai-hermes` → `jupyter-ai-acp-client` pulls `>=0.11` (removed
  `ModelInfo`). Installing jupyter-ai-hermes AFTER the acp pin overrides it
  back to 0.11.1 → `hermes acp` subprocess fails → jupyter-ai chat broken.
  Fix: pin `agent-client-protocol==0.9.0` as the LAST install step, after
  jupyter-ai-hermes. `JaiAcpClient` works fine with 0.9.0 (adds its own
  `create_session` method; the `>=0.11` constraint is overly strict).
- **Hermes dashboard/proxy not starting**: `jupyter_hermes_proxy` launches
  `hermes dashboard --skip-build`, but `web_dist/` was missing from the
  installed package. Hermes' `pyproject.toml` `package-data` doesn't include
  `web_dist` (only `observability/schemas/*.json` and `gateway/assets/**/*`).
  Fix: `cp -r /tmp/hermes-agent/hermes_cli/web_dist` to site-packages after
  `pip install`, before source cleanup.
- **`%%hermes` magic cell not writing to notebook**: `jupyter-ai-tools`
  `_resolve_cell_id` misidentifies numeric cell IDs as array indices.
  JupyterLab 4+ YDoc cell IDs can be short numeric strings (e.g. "22334524").
  `_is_index_like()` returns True for any numeric string → cell ID treated as
  index 22334524 → "Invalid cell index" → `run_cell`/`select_cell` fail.
  Fix: patch `_resolve_cell_id` to only treat values < 10000 as indices.
  Patch must be applied AFTER all pip installs (jupyter-ai-hermes reinstalls
  jupyter-ai-tools, overwriting earlier patches).

### Changes
- Install `hermes-agent[acp]` (not bare `hermes-agent`) for ACP support.
- Remove `jupyter-collaboration` from Dockerfile (jupyter-ai pulls it transitively).
- Remove custom XFCE panel XML (hardcoded launcher IDs caused empty launchers).
- Remove noVNC viewer.js/index.css sed patches (corrupted minified CSS/JS).
- Remove font/terminal/Xft changes (none resolved spacing issue).
- Add `NoDisplay=true` to `xfce4-session-logout.desktop` (hide logout from menu).
- Patch `xstartup` with `ELECTRON_DISABLE_SANDBOX=1` (Obsidian/VSCode/Chrome).
- Patch `jupyter-server-documents` serverSideExecution to "false" (fix input()).
- Patch `acp_adapter/server.py` interrupt handling.

## 0.1.0 (2026-07-31)

Initial clone of cs1302nb:0.4.23. Identical Dockerfile and dependencies.
Streamlining will happen incrementally after first successful build.

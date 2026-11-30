ARG ROOT_CONTAINER=ubuntu:26.04

FROM $ROOT_CONTAINER AS foundation

# Avoid prompt for user input for installation of dependencies
ENV DEBIAN_FRONTEND=noninteractive

ARG NB_USER="jovyan"
ARG NB_UID="1000"
ARG NB_GID="100"
ARG CONDA_DIR=/opt/conda
ENV CONDA_DIR=${CONDA_DIR} \
    SHELL=/bin/bash \
    NB_USER="${NB_USER}" \
    NB_UID=${NB_UID} \
    NB_GID=${NB_GID} \
    LC_ALL=C.UTF-8 \
    LANG=C.UTF-8 \
    LANGUAGE=C.UTF-8 \
    TZ=Asia/Hong_Kong \
    HOME="/home/${NB_USER}" \
    PATH="${CONDA_DIR}/bin:${PATH}" \
    UV_LINK_MODE=copy

# Fix: https://github.com/hadolint/hadolint/wiki/DL4006
SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# Use system bashrc since /home/jovyan is temporary
RUN mv /etc/skel/.bashrc /etc/bash.bashrc && \
    sed -i 's/^#force_color_prompt=yes/force_color_prompt=yes/' /etc/bash.bashrc

# Fix the UID conflict with user ubuntu
# See https://bugs.launchpad.net/cloud-images/+bug/2005129
RUN touch /var/mail/ubuntu && chown ubuntu /var/mail/ubuntu && \
    userdel -r ubuntu && \
    useradd -l -m -s /bin/bash -N -u "${NB_UID}" "${NB_USER}"

USER root
# ============================================================================
# hermes dashboard frontend build (isolated node:26 stage)
#
# v0.23.5 migrated the dashboard `web/` from npm to pnpm workspaces with hard
# engines: Node >= 26 and pnpm 12.15.0 (npm is refused by a preinstall guard
# in the repo). The base image ships Node 24 (used by JupyterLab/code-server/
# code-server extensions/dsh/agent-browser), so the dashboard is built here in
# an isolated node:26 stage and ONLY the resulting static hermes_cli/web_dist
# is copied into the base image. This keeps the image's runtime Node at 24.
#
# Node 26 ships no corepack, so pnpm (the pm/lock.json pin, 12.15.0) is
# installed via `npm i -g`. generate_icons.py (a hermes core-dep script) needs
# Python + Pillow + resvg-py, so this stage apt/pip installs those too. The
# recipe mirrors upstream hermes-agent's own `frontend_build` Dockerfile stage.
#
# Re-verify this whole stage after any hermes-agent version bump: the pinned
# pnpm, the node-deps/web.mjs CLI contract, and the Node major can all drift.
# Verified against v0.23.5 (2026-11-28): pnpm 12.15.0 on node v26.13.1,
# node-deps ~4s, web.mjs emits 49 files incl. index.html.
# ============================================================================
FROM node:26 AS hermes_frontend
WORKDIR /src
RUN apt-get update -qq && \
    apt-get install -y -qq --no-install-recommends python3 python3-pip && \
    python3 -m pip install --quiet --break-system-packages \
        'Pillow==13.0.0' 'resvg-py==0.5.0' && \
    rm -rf /var/lib/apt/lists/*
# #90068: upstream PR #90170 (not yet in any release tag as of v0.23.5) fixes
# dashboard assets behind a prefixed reverse proxy: base:'./' so rolldown emits
# relative asset URLs, mount_spa anchors them to X-Forwarded-Prefix, plus a
# build-output gate. Ported as a committed patch so it stays reviewable and
# re-applies on a bump (git apply --check fails the build if the tag moves on).
COPY patches/hermes-90068-relative-assets-v0.23.5.patch /tmp/hermes-90068.patch
RUN git clone --depth 1 --branch v0.23.5 https://github.com/NousResearch/hermes-agent.git /src/hermes-agent && \
    git -C /src/hermes-agent apply --check /tmp/hermes-90068.patch && \
    git -C /src/hermes-agent apply /tmp/hermes-90068.patch && \
    cd /src/hermes-agent && \
    npm install -g pnpm@12.15.0 && \
    # 1) prepared icons (web.mjs hard-requires --icons; written in-place to web/public/)
    python3 scripts/generate_icons.py --source /src/hermes-agent --out /src/hermes-agent && \
    test -f /src/hermes-agent/web/public/favicon.ico && \
    # 2) node deps for BOTH workspaces. web is the dashboard (its only workspace
    #    dep is @hermes/shared); ui-tui is the in-browser Chat PTY TUI (Ink/React,
    #    esbuild-bundled). The Chat tab's PTY runs `hermes --tui`, whose launcher
    #    (_make_tui_argv) only works if a prebuilt bundle is shipped — the pip/wheel
    #    install carries no ui-tui/ source workspace, so without this the TUI hard-
    #    exits 1 ("TUI workspace missing") and the Chat terminal shows "missing
    #    node.js" even though node is present.
    node scripts/build/node-deps.mjs --source /src/hermes-agent --workspace web --workspace ui-tui && \
    # 3) build the dashboard -> canonical hermes_cli/web_dist (a supported in-source dev-dest)
    node scripts/build/web.mjs --source /src/hermes-agent --out /src/hermes-agent/hermes_cli/web_dist --icons /src/hermes-agent && \
    test -f /src/hermes-agent/hermes_cli/web_dist/index.html && \
    # 3b) build the Chat TUI -> /opt/products_tui (single-file ESM bundle at
    #     dist/entry.js + dist/scripts/ Python helpers). --out MUST be outside the
    #     source tree (productOutput rejects in-source dests that aren't supported
    #     generated homes); /opt/products_tui mirrors upstream's /opt/products/tui.
    node scripts/build/tui.mjs --source /src/hermes-agent --out /opt/products_tui && \
    test -f /opt/products_tui/dist/entry.js && \
    test -f /opt/products_tui/dist/scripts/gateway_bootstrap.py && \
    # 4) #90068 build-output gate: fail the build if any generated asset file
    #    contains a root-absolute /assets/ URL (would 404 behind a prefix)
    node web/scripts/assert-relative-build.mjs /src/hermes-agent/hermes_cli/web_dist

FROM foundation AS base

# ============================================================
# ALL apt-get packages merged into one layer
# ============================================================
RUN apt-get update --yes && \
    apt-get install --yes --no-install-recommends \
    # -- Core utilities --
    bzip2 ca-certificates locales sudo tini wget less curl \
    git nano-tiny tzdata unzip vim-tiny openssh-client xclip \
    run-one tree ripgrep tmux \
    # -- nbconvert / LaTeX --
    pandoc texlive-xetex texlive-fonts-recommended texlive-plain-generic \
    dvisvgm latexmk biber lmodern \
    # -- Desktop --
    fonts-liberation gpg software-properties-common emacs \
    dbus-x11 xfce4 xfce4-panel xfce4-session xfce4-settings xorg \
    xubuntu-icon-theme x11-utils xfonts-base \
    xdg-user-dirs \
    # -- X server: pin to the -1ubuntu1 point release. Ubuntu 26.04 arm64 (ports)
    #    shipped a .3 point release for xvfb + xserver-xorg-core but NOT for
    #    xserver-common (arch-independent [all]), so the default candidate
    #    xvfb=.3 demands xserver-common>=.3 which does not exist on arm64 and
    #    aborts the entire base apt transaction. amd64 has the .3 for all three,
    #    so it builds fine unpinned -- but pinning all three to -1ubuntu1 (which
    #    exists on BOTH arches) keeps the amd64+arm64 halves of this multi-arch
    #    image on identical versions. Complements the arch-aware Chrome/Obsidian
    #    work in 3d8c1b7, which fixed those two but not this base X dep.
    xserver-common=2:21.1.22-1ubuntu1 \
    xserver-xorg-core=2:21.1.22-1ubuntu1 \
    xvfb=2:21.1.22-1ubuntu1 \
    # -- Programming languages --
    build-essential cmake ninja-build default-jdk default-jre \
    gdb fpc-source sqlite3 pdf2svg \
    # -- misc --
    libzmq3-dev \
    && \
    paperconfig -p a4 && \
    echo "en_US.UTF-8 UTF-8" > /etc/locale.gen && \
    echo "C.UTF-8 UTF-8" >> /etc/locale.gen && \
    locale-gen && \
    ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone && \
    apt-get clean && rm -rf /var/lib/apt/lists/*


# Install Clang 22 via apt (avoids conflicts with ROOT's LLVM when installed via mamba)
RUN wget -O /tmp/llvm.sh https://apt.llvm.org/llvm.sh && \
    chmod +x /tmp/llvm.sh && \
    /tmp/llvm.sh 22 all && \
    rm -f /tmp/llvm.sh && \
    for cmd in $(dpkg -L clang-format-22 clang-tidy-22 clang-22 clangd-22 lld-22 lldb-22 llvm-22 2>/dev/null | grep '^/usr/bin/.*-22$'); do \
        base=$(basename "$cmd"); \
        base=${base%-22}; \
        update-alternatives --install "/usr/bin/$base" "$base" "$cmd" 200; \
    done && \
    apt-get clean && rm -rf /var/lib/apt/lists/*

# fix-permissions script (needed by Emscripten, CosmoCC, and later stages)
COPY fix-permissions /usr/local/bin/fix-permissions
RUN chmod a+rx /usr/local/bin/fix-permissions

# Emscripten for MLC Wasm
RUN curl -fsSL -o /tmp/emsdk.tar.gz https://github.com/emscripten-core/emsdk/archive/refs/tags/6.0.8.tar.gz && \
    tar -xzf /tmp/emsdk.tar.gz -C /opt && \
    mv /opt/emsdk-6.0.8 /opt/emsdk && \
    rm /tmp/emsdk.tar.gz && \
    chmod +x /opt/emsdk/emsdk && \
    /opt/emsdk/emsdk install latest && \
    /opt/emsdk/emsdk activate latest && \
    fix-permissions /opt/emsdk

# Cosmopolitan LibC (cosmocc)
RUN mkdir -p /opt/cosmocc && \
    wget https://github.com/jart/cosmopolitan/releases/download/4.0.2/cosmocc-4.0.2.zip && \
    unzip cosmocc-4.0.2.zip -d /opt/cosmocc && \
    rm cosmocc-4.0.2.zip && \
    fix-permissions /opt/cosmocc

# Install VS Code
RUN wget -qO- https://packages.microsoft.com/keys/microsoft.asc | gpg --dearmor > microsoft.gpg && \
    install -o root -g root -m 644 microsoft.gpg /etc/apt/trusted.gpg.d/ && \
    sh -c 'echo "deb [arch=$(dpkg --print-architecture)] https://packages.microsoft.com/repos/vscode stable main" > /etc/apt/sources.list.d/vscode.list' && \
    apt-get install -y --no-install-recommends apt-transport-https && \
    apt-get update --yes && \
    apt-get install --yes --no-install-recommends code && \
    apt-get clean && rm -rf /var/lib/apt/lists/* microsoft.gpg

# code-server
RUN wget -q https://code-server.dev/install.sh -O /tmp/install.sh && \
    sh /tmp/install.sh --version 4.146.0 && \
    fix-permissions "${HOME}" && \
    fix-permissions /usr/lib/code-server/ && \
    rm -rf ~/.cache/code-server/ && \
    rm -rf /tmp/install.sh

# Install Google Chrome (Chromium-family browser for Hermes CDP + student use)
# Ubuntu's chromium-browser is a snap stub unusable in Docker, so use Google's apt repo
RUN ARCH=$(dpkg --print-architecture) && \
    wget -q https://dl.google.com/linux/linux_signing_key.pub -O /tmp/chrome-key.pub && \
    mkdir -p /etc/apt/keyrings && \
    cat /tmp/chrome-key.pub | gpg --dearmor > /etc/apt/keyrings/google-chrome.gpg && \
    # arch-aware: Google's apt repo publishes BOTH amd64 and arm64 (binary-arm64
    # exists), so build natively per-arch instead of pinning amd64 (which would
    # fail / be unusable on a linux/arm64 target).
    echo "deb [arch=${ARCH} signed-by=/etc/apt/keyrings/google-chrome.gpg] http://dl.google.com/linux/chrome/deb/ stable main" > /etc/apt/sources.list.d/google-chrome.list && \
    apt-get update --yes && \
    apt-get install --yes --no-install-recommends google-chrome-stable && \
    rm /tmp/chrome-key.pub && \
    apt-get clean && rm -rf /var/lib/apt/lists/*

# Disable Chromium/Electron sandbox globally for all Chromium-based apps.
# Containers lack CAP_SYS_ADMIN, so Chromium's namespace sandbox crashes on startup.
# ELECTRON_DISABLE_SANDBOX=1 covers VS Code (code-server) and Obsidian (Electron apps).
# Chrome wrapper handles its own --no-sandbox (Electron env var doesn't affect Chrome).
# Also: the old bash aliases for code/chrome are replaced by this env var + wrapper.
RUN echo "export ELECTRON_DISABLE_SANDBOX=1" >> /etc/bash.bashrc && \
    echo "export ELECTRON_DISABLE_SANDBOX=1" > /etc/profile.d/electron-sandbox.sh && \
    chmod 644 /etc/profile.d/electron-sandbox.sh && \
    # Chrome: /usr/bin/google-chrome-stable is a symlink → replace with wrapper
    mv /usr/bin/google-chrome-stable /usr/bin/google-chrome-stable.real && \
    printf '#!/bin/bash\nexec /usr/bin/google-chrome-stable.real --no-sandbox "$@"\n' > /usr/bin/google-chrome-stable && \
    chmod 755 /usr/bin/google-chrome-stable && \
    # Chrome .desktop: remove hardcoded --no-sandbox (wrapper handles it now)
    sed -i 's|Exec=/usr/bin/google-chrome-stable --no-sandbox|Exec=/usr/bin/google-chrome-stable|g' /usr/share/applications/google-chrome.desktop && \
    sed -i 's|Exec=/usr/bin/google-chrome-stable --no-sandbox|Exec=/usr/bin/google-chrome-stable|g' /usr/share/applications/com.google.Chrome.desktop
    # VS Code (code + code-server) needs NO desktop-file sed: ELECTRON_DISABLE_SANDBOX=1
    # (set above) is the real sandbox-off switch for all Electron apps. A former
    # `sed ... code.desktop` line was a no-op (the VS Code .desktop Exec never
    # carried --no-sandbox) and BROKE on code 1.142.0 (2026-10-18), which RENAMED
    # code.desktop -> com.microsoft.VSCode.desktop (floating, unpinned `code` apt
    # dep). Removed in 0.2.81; do not re-add.

# Replace bwrap with a passthrough wrapper for containers without CAP_SYS_ADMIN.
# Ubuntu 26.04 glycin (GTK image loader) uses bwrap to sandbox image decoders.
# bwrap needs mount namespaces (CAP_SYS_ADMIN), unavailable in K8s pods.
# Without this, XFCE panel crashes on icon load: "bwrap: Failed to make / slave".
# The wrapper strips sandbox flags and execs the target binary directly,
# which is safe because the container itself provides isolation.
COPY bwrap-wrapper.sh /tmp/bwrap-wrapper.sh
RUN mv /usr/bin/bwrap /usr/bin/bwrap.real && \
    cp /tmp/bwrap-wrapper.sh /usr/bin/bwrap && \
    chmod 755 /usr/bin/bwrap && \
    rm /tmp/bwrap-wrapper.sh

# Set Chrome as default browser via alternatives
RUN update-alternatives --install /usr/bin/x-www-browser x-www-browser /usr/bin/google-chrome-stable 200 && \
    update-alternatives --set x-www-browser /usr/bin/google-chrome-stable && \
    update-alternatives --install /usr/bin/gnome-www-browser gnome-www-browser /usr/bin/google-chrome-stable 200 && \
    update-alternatives --set gnome-www-browser /usr/bin/google-chrome-stable

# Install Obsidian (desktop note-taking app)
# Obsidian is Electron-based (Chromium sandbox) — needs --no-sandbox in containers.
# /usr/bin/obsidian → /etc/alternatives/obsidian → /opt/Obsidian/obsidian (symlink chain)
# Replace the /usr/bin symlink with a wrapper that injects --no-sandbox.
# NOTE: 1.13.8 was released without a Linux desktop build (APK only) — use 1.13.7,
# the latest release that still ships obsidian_<ver>_amd64.deb.
# NOTE: since 1.13.7 the .desktop file is md.obsidian.Obsidian.desktop (was
# obsidian.desktop in <=1.13.4); glob over both so the Exec rewrite survives renames.
RUN ARCH=$(dpkg --print-architecture) && \
    if [ "$ARCH" = "amd64" ]; then \
        wget -q "https://github.com/obsidianmd/obsidian-releases/releases/download/v1.14.4/obsidian_1.14.4_amd64.deb" -O /tmp/obsidian.deb && \
        apt-get update --yes && \
        apt-get install --yes --no-install-recommends /tmp/obsidian.deb && \
        rm /tmp/obsidian.deb; \
    else \
        # No arm64 .deb in the v1.14.4 release (only the amd64 .deb is published). \
        # Use the portable arm64 tarball: unpack to /opt/Obsidian and recreate the \
        # /usr/bin/obsidian symlink the .deb would provide, so the wrapper below \
        # works identically on both arches. \
        wget -q "https://github.com/obsidianmd/obsidian-releases/releases/download/v1.14.4/obsidian-1.14.4-${ARCH}.tar.gz" -O /tmp/obsidian.tar.gz && \
        mkdir -p /opt/Obsidian && \
        tar xzf /tmp/obsidian.tar.gz -C /opt/Obsidian --strip-components=1 && \
        rm /tmp/obsidian.tar.gz && \
        ln -sf /opt/Obsidian/obsidian /usr/bin/obsidian; \
    fi && \
    apt-get clean && rm -rf /var/lib/apt/lists/* && \
    # Replace symlink with --no-sandbox wrapper (covers terminal + .desktop launcher)
    mv /usr/bin/obsidian /usr/bin/obsidian.real && \
    printf '#!/bin/bash\nexec /usr/bin/obsidian.real --no-sandbox "$@"\n' > /usr/bin/obsidian && \
    chmod 755 /usr/bin/obsidian && \
    # Point .desktop at the wrapper (deb package points at /opt/Obsidian/obsidian directly).
    # Filename is md.obsidian.Obsidian.desktop since 1.13.7 (obsidian.desktop before).
    find /usr/share/applications -maxdepth 1 -name '*bsidian*.desktop' -exec sed -i 's|Exec=/opt/Obsidian/obsidian|Exec=/usr/bin/obsidian|' {} +

# Install TurboVNC based on the current architecture
RUN ARCH=$(dpkg --print-architecture) && \
    wget -q "https://github.com/TurboVNC/turbovnc/releases/download/3.3.1/turbovnc_3.3.1_${ARCH}.deb" -O /tmp/turbovnc.deb && \
    apt-get update --yes && \
    apt-get install --yes --no-install-recommends /tmp/turbovnc.deb && \
    rm /tmp/turbovnc.deb && \
    ln -s /opt/TurboVNC/bin/* /usr/local/bin/ && \
    apt-get clean && rm -rf /var/lib/apt/lists/*

# Hide logout from XFCE Applications menu (prevents accidental VNC session kill)
RUN sed -i '/^\[Desktop Entry\]/a NoDisplay=true' /usr/share/applications/xfce4-session-logout.desktop

# MIT Scheme
COPY mit-scheme/ /tmp/mit-scheme/
RUN bash /tmp/mit-scheme/buildscript.sh

# PAM / sudoers / group permissions
RUN echo "auth requisite pam_deny.so" >> /etc/pam.d/su && \
    sed -i.bak -e 's/^%admin/#%admin/' /etc/sudoers && \
    sed -i.bak -e 's/^%sudo/#%sudo/' /etc/sudoers && \
    mkdir -p "${CONDA_DIR}" && \
    chown "${NB_USER}:${NB_GID}" "${CONDA_DIR}" && \
    chmod g+w /etc/passwd && \
    fix-permissions "${HOME}" && \
    fix-permissions "${CONDA_DIR}"

USER ${NB_UID}

# Pin python version here, or leave it empty for the latest version
ARG PYTHON_VERSION=3.14

# Pin micromamba version here, or leave it empty for the latest version
ARG MICROMAMBA_VERSION=2.10.0-0

# Download and install Micromamba
COPY --chown="${NB_UID}:${NB_GID}" initial-condarc "${CONDA_DIR}/.condarc"
WORKDIR /tmp
RUN set -x && \
    case "$(uname)" in \
      Linux) PLATFORM="linux" ;; \
      Darwin) PLATFORM="osx" ;; \
      *NT*) PLATFORM="win" ;; \
    esac && \
    ARCH="$(uname -m)" && \
    case "$ARCH" in \
      aarch64|ppc64le|arm64) ;; \
      *) ARCH="64" ;; \
    esac && \
    case "$PLATFORM-$ARCH" in \
        linux-aarch64|linux-ppc64le|linux-64|osx-arm64|osx-64|win-64) ;; \
        *) echo "Failed to detect your OS" >&2 && exit 1 ;; \
    esac && \
    if [ "${MICROMAMBA_VERSION:-}" = "" ]; then \
        RELEASE_URL="https://github.com/mamba-org/micromamba-releases/releases/latest/download/micromamba-${PLATFORM}-${ARCH}" ; \
    else \
        RELEASE_URL="https://github.com/mamba-org/micromamba-releases/releases/download/${MICROMAMBA_VERSION}/micromamba-${PLATFORM}-${ARCH}" ; \
    fi && \
    BIN_FOLDER="${CONDA_DIR}/bin" && \
    mkdir -p "${BIN_FOLDER}" && \
    curl "${RELEASE_URL}" -o "${BIN_FOLDER}/micromamba" -fsSL --compressed && \
    chmod +x "${BIN_FOLDER}/micromamba" && \
    ln -s ${BIN_FOLDER}/micromamba ${BIN_FOLDER}/mamba && \
    ln -s ${BIN_FOLDER}/micromamba ${BIN_FOLDER}/conda

ENV MAMBA_ROOT_PREFIX=${CONDA_DIR}

USER root

# Add call to micromamba init script
RUN cat <<'EOF' >> /etc/bash.bashrc
eval "$(mamba shell hook --shell bash)"
alias conda="micromamba"
alias mamba="micromamba"
mamba activate
EOF

# Install uv for fast pip installs (10-100x faster than pip).
# uv detects the conda env via CONDA_PREFIX and installs into it with --system.
# At runtime, pip is replaced with a uv wrapper (see prod stage) so that
# both interactive `pip install foo` and programmatic calls go through uv.
# `python -m pip` retains the original pip as an escape hatch.
# uv is installed via mamba (conda-forge) into /opt/conda/bin — never /home/jovyan.

# Install CUDA Toolkit 13.3 (ubuntu2604 repo).
# Note: cu133 PyTorch/MLC wheels do not exist yet, so we use cu130 wheels
# (which bundle their own CUDA 13.0 runtime, compatible with the 13.3 toolkit).
# COMMENTED OUT — not needed for divenb (PyTorch wheels bundle their own CUDA runtime).
# RUN ARCH=$(dpkg --print-architecture) && \
#     if [ "$ARCH" = "amd64" ]; then \
#         wget https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2604/x86_64/cuda-ubuntu2604.pin && \
#         mv cuda-ubuntu2604.pin /etc/apt/preferences.d/cuda-repository-pin-600 && \
#         wget https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2604/x86_64/60DF8A40.pub && \
#         gpg --dearmor -o /usr/share/keyrings/cuda-archive-keyring.gpg 60DF8A40.pub && \
#         echo "deb [signed-by=/usr/share/keyrings/cuda-archive-keyring.gpg] https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2604/x86_64/ /" > /etc/apt/sources.list.d/cuda.list && \
#         apt-get update && \
#         apt-get install --yes --no-install-recommends cuda-toolkit-13-3 && \
#         rm -rf /var/lib/apt/lists/* 60DF8A40.pub; \
#     else \
#         echo "Skipping CUDA installation: unsupported architecture ($ARCH)"; \
#     fi

USER ${NB_UID}

# ============================================================
# Python + PyTorch + Jupyter merged into one big install
# ============================================================
# --- SECURITY: eMudhra/emSign CA incident (2026-10-19) ----------------------
# The compromised intermediate CA `emSign ECC Root CA - G3` was revoked. The
# conda SYSTEM bundle (ca-certificates) is already clean, but a later
# `uv pip install` in this stage pulls a VULNERABLE certifi (<=2026.7.22) +
# pip (<=26.2.1, whose vendored certifi also carries G3) into site-packages,
# enabling MITM of TLS to python.org / pypi.org.
#
# Two-part fix (this comment marks part 1):
#   PART 1 (here):  `uv=0.13.5` — uv is a conda BINARY (not a pip pkg); its
#                   bundled root store is refreshed in >=0.13.4 per the
#                   advisory. Pinned in the mamba step because that is where
#                   the uv binary comes from.
#   PART 2 (final
# base-stage block, near end of file): `uv pip install certifi==2026.10.19
#                   pip==26.2.2` + an assert — runs AFTER all other installs
#                   so the safe site-packages versions are the FINAL ones
#                   (a cache-hit build reuses the old layer, so a fresh
#                   no-cache build is required).
# Ref: discuss.python.org t/information-for-python-users-regarding-emudhra
#      -emsign-ca-certificate-security-incident/109576
#
# NOTE: this RUN is why MICROMAMBA_VERSION is pinned to 2.10.0-0 (not 2.9.0-0).
# 2.9.0-0 has an extracted-directory-cache bug in the clean --all -> re-extract
# path: after `mamba clean --all` evicts the EXTRACTED package cache, the NEXT
# `mamba install` re-extracts a package (pip 26.2.2 here) and dies with
#   "critical libmamba Package cache error: Cannot find a valid extracted
#    directory cache for 'pip-26.2.2'"
# while having actually installed/imported everything fine (a spurious non-zero
# exit). Hidden by --quiet, the build log showed only a bare 'exit 1'. 2.10.0-0
# fixed it (verified: identical solve exits 0). Only bite when a layer's mamba
# solve is re-run fresh (a cache miss); a warm cache hides it.
# -----------------------------------------------------------------------------
RUN if [ "${PYTHON_VERSION:-}" = "" ]; then PYTHON_SPECIFIER="python"; else PYTHON_SPECIFIER="python=${PYTHON_VERSION}"; fi && \
    mamba install --yes \
    "${PYTHON_SPECIFIER}" \
    'uv=0.13.5' \
    && \
    mkdir -p "${CONDA_DIR}/conda-meta" && \
    mamba list python | sed 's/^[[:space:]]*//' | grep '^python ' | tr -s ' ' | cut -d ' ' -f 1,2 >> "${CONDA_DIR}/conda-meta/pinned" && \
    mamba clean --all -f -y && \
    fix-permissions "${CONDA_DIR}" && \
    fix-permissions "/home/${NB_USER}" && \
    \
    # -- PyTorch (cu130 — cu133 wheels don't exist yet) --
    ARCH=$(dpkg --print-architecture) && \
    PIP_INDEX="" && \
    [ "$ARCH" = "amd64" ] && PIP_INDEX="--index-url https://download.pytorch.org/whl/cu130"; \
    uv pip install --system --no-cache \
        'torch==2.11.*' \
        'torchvision==0.26.*' \
        'torchaudio==2.11.*' \
        $PIP_INDEX && \
    \
    # -- Jupyter core + Node.js --
    mamba install --yes --quiet \
    'nodejs==24.*' \
    'notebook==7.6.*' \
    'jupyterlab==4.6.*' \
    'jupyterhub==5.5.*' \
    'ipykernel=7.4.*' \
    && \
    mamba clean --all -f -y && \
    npm cache clean --force && \
    jupyter lab clean && \
    npm install -g agent-browser && \
    fix-permissions "${CONDA_DIR}" && \
    fix-permissions "/home/${NB_USER}"

ENV JUPYTER_PORT=8888
EXPOSE $JUPYTER_PORT

USER ${NB_UID}
    
# ============================================================
# Programming language kernels + Course packages + UI extensions
# ============================================================
RUN \
    mamba install --quiet --yes \
    'openjdk=25.*' \
    'ant=1.10.*' \
    'jupyterlab-myst=2.7.*' \
    'jupyterlite=0.8.*' \
    && \
    # jupyterlite-sphinx 0.22.1 pins jupyterlite-core<0.8 (conflicts with jupyterlite 0.8)
    # Install via pip --no-deps to force compatibility; other deps already satisfied by mamba
    uv pip install --system --no-cache --no-deps 'jupyterlite-sphinx==0.22.*' \
    && \
    # yasi (calysto-scheme dep) uses node.s on ast.Constant removed in Python 3.14
    # Patch only .s] and .s) and .s, patterns (AST attribute access), not .sort/.split etc.
    curl -sL "https://files.pythonhosted.org/packages/3a/58/e369cc04c658f6fbf53de6f05163fc6adbb16694ff7ae56886875fe30c07/yasi-2.1.2.tar.gz" -o /tmp/yasi.tar.gz && \
    mkdir -p /tmp/yasi-src && tar xzf /tmp/yasi.tar.gz -C /tmp/yasi-src && \
    find /tmp/yasi-src -name '*.py' -exec sed -i "s/\.s\]/\.value\]/g; s/\.s)/\.value)/g; s/\.s,/\.value,/g; s/\.s$/\.value/g" {} + && \
    uv pip install --system --no-cache /tmp/yasi-src/yasi-2.1.2 && \
    rm -rf /tmp/yasi.tar.gz /tmp/yasi-src && \
    uv pip install --system --no-cache 'calysto-scheme==1.4.*' && \
    python -m calysto_scheme install --sys-prefix && \
    \
    # Java kernel (IJupyter)
    wget 'https://github.com/SpencerPark/IJava/releases/download/v1.3.0/ijava-1.3.0.zip' \
    -O /tmp/ijava.zip && \
    unzip /tmp/ijava.zip -d /tmp/ijava && \
    python /tmp/ijava/install.py --sys-prefix && \
    rm -rf /tmp/ijava && \
    \
    # -- Course packages --
    mamba install --quiet --yes \
    'manim=0.20.*' \
    'manimpango=0.6.*' \
    'pandas=2.3.*' \
    'matplotlib-base=3.11.*' \
    'ipympl=0.10.*' \
    'sympy=1.14.*' \
    && \
    mamba clean --all -f -y && \
    npm cache clean --force && \
    fix-permissions "${CONDA_DIR}"

# Rust kernel (evcxr_jupyter)
# Ubuntu 26.04 ships rustc 1.93 + cargo via apt — no rustup needed.
# evcxr_jupyter v0.21.1 compiles from source via cargo (~3-5 min).
# PINNED: 0.22.0 depends on rust-analyzer crates (ra_ap_*) that require rustc 1.95,
# which apt's rustc 1.93 lacks -> build failure. 0.21.1 is the last version that
# compiles against apt's rustc. Keep the pin; don't let cargo re-resolve to latest.
USER root
RUN apt-get update --yes && \
    apt-get install --yes --no-install-recommends rustc cargo && \
    apt-get clean && rm -rf /var/lib/apt/lists/* && \
    cargo install evcxr_jupyter --version 0.21.1 --root /usr/local && \
    evcxr_jupyter --install && \
    mkdir -p "${CONDA_DIR}/share/jupyter/kernels" && \
    mv "/home/${NB_USER}/.local/share/jupyter/kernels/rust" \
       "${CONDA_DIR}/share/jupyter/kernels/rust" && \
    rm -rf /root/.cargo /home/${NB_USER}/.cargo && \
    fix-permissions "${CONDA_DIR}"
USER ${NB_UID}

# ============================================================
# JupyterLab extensions + LSP + Formatters
# ============================================================
RUN mamba install --quiet --yes \
    'websockify=0.13.*' \
    'jupyter-vscode-proxy=0.7.*' \
    'jupytext=1.18.*' \
    'black=25.1.*' \
    'jupyterlab_code_formatter=3.1.*' \
    'jupyterlab-lsp=5.3.*' \
    'jupyter-resource-usage=1.2.*' \
    'nbgitpuller==1.3.*' \
    'jupyterlab-git==0.55.*' \
    && \
    uv pip install --system --no-cache \
    'python-lsp-server[all]==1.15.*' \
    'astyle==3.6.*' \
    'jupyter-www-proxy' \
    && \
    npm install -g --save-dev \
    bash-language-server \
    dockerfile-language-server-nodejs \
    pyright \
    sql-language-server \
    typescript-language-server \
    unified-language-server \
    vscode-css-languageserver-bin \
    vscode-html-languageserver-bin \
    vscode-json-languageserver-bin \
    yaml-language-server \
    && \
    npm cache clean --force && \
    mamba clean --all -f -y && \
    fix-permissions "${CONDA_DIR}"

# MyST documentation tool
RUN npm install -g mystmd@1.10.1 && \
    npm cache clean --force

# Remote desktop proxy
RUN uv pip install --system --no-cache \
    'jupyter-remote-desktop-proxy==3.0.*' \
    && \
    mamba clean --all -f -y && \
    fix-permissions "${CONDA_DIR}" && \
    # Patch VNC xstartup: export ELECTRON_DISABLE_SANDBOX=1 (prevents VS Code renderer crash)
    # and copy XFCE config from /etc/skel if missing (since /home/jovyan is a mounted PVC).
    sed -i '1a export ELECTRON_DISABLE_SANDBOX=1' \
        "${CONDA_DIR}/lib/python3.14/site-packages/jupyter_remote_desktop_proxy/share/xstartup" && \
    sed -i '2a cp -rn /etc/skel/.config/xfce4 ~/".config/xfce4" 2>/dev/null || true' \
        "${CONDA_DIR}/lib/python3.14/site-packages/jupyter_remote_desktop_proxy/share/xstartup"

# ============================================================
# AI/ML packages — langchain, transformers, MLC, etc.
# ============================================================
RUN mamba install --quiet --yes \
    'git-lfs=3.7.*' \
    'nvitop=1.7.*' \
    'gpustat=1.1.*' \
    'pyarrow=25.0.*' \
    'pypdf=5.*' \
    && \
    uv pip install --system --no-cache \
    --no-build-isolation \
    'langchain==1.3.*' \
    'langchain-openai==1.4.*' \
    'sentence-transformers==5.6.*' \
    'transformers==5.14.*' \
    'accelerate==1.14.*' \
    'bitsandbytes==0.50.*' \
    'tiktoken==0.13.*' \
    'datasets==4.8.*' \
    'optimum==2.2.*' \
    && \
    # COMMENTED OUT — GPTQ quantization tool not needed for divenb.
    # uv pip install --system --no-cache \
    # 'gptqmodel==7.3.*' \
    # 'scikit_build_core' \
    # 'setuptools_scm' \
    # 'cython' \
    # && \
    # COMMENTED OUT — MLC-LLM on-device inference not needed (vLLM serves models).
    # uv pip install --system --no-build-isolation --pre -U \
    #     -f https://mlc.ai/wheels mlc-llm-nightly-cu130 mlc-ai-nightly-cu130 \
    # && \
    mamba clean --all -f -y && \
    fix-permissions "${CONDA_DIR}"

# ============================================================
# Data science + visualization + UI extensions — merged
# ============================================================
RUN mamba install --quiet --yes \
    altair bokeh bottleneck blas cython h5py numba patsy \
    pytables seaborn scikit-learn sqlalchemy statsmodels xlrd \
    && \
    uv pip install --system --no-cache tables \
    && \
    mamba install --quiet --yes \
    'jupyter-archive=3.5.*' \
    && \
    uv pip install --system --no-cache \
    'jupyterlab_theme_solarized_dark' \
    'theme-darcula' \
    && \
    mamba clean --all -f -y && \
    fix-permissions "${CONDA_DIR}"


# Ollama
# COMMENTED OUT — redundant with vLLM serving Socrates.
# USER root
# RUN curl -fsSL https://ollama.com/install.sh | sh

# Hermes Agent needs root for apt-get (libolm-dev)
USER root
# ============================================================
# Hermes Agent (system-wide) + jupyter-ai-hermes + jupyter-hermes-proxy
# ============================================================
# Strategy:
#   1. Clone hermes-agent source once, build web_dist, pip install into conda
#   2. COPY submodule sources and pip install from local paths
# This avoids curl|install.sh (which creates isolated venvs), symlinks,
# and duplicate git clones.  The `hermes` command lands at /opt/conda/bin/
# where both JupyterLab and code-server can find it.

# Clone hermes-agent, build dashboard web_dist, and pip install into conda
COPY patches/hermes-90068-relative-assets-v0.23.5.patch /tmp/hermes-90068.patch
RUN git clone --depth 1 --branch v0.23.5 https://github.com/NousResearch/hermes-agent.git /tmp/hermes-agent && \
    # #90068: same port as the hermes_frontend stage — the installed
    # hermes_cli/web_server_dashboard.py must anchor Vite's relative asset URLs
    # to X-Forwarded-Prefix (or the SPA 404s its chunks behind a prefix).
    git -C /tmp/hermes-agent apply --check /tmp/hermes-90068.patch && \
    git -C /tmp/hermes-agent apply /tmp/hermes-90068.patch && \
    # hermes requires setuptools>=77 for SPDX license expression
    uv pip install --system --no-cache 'setuptools>=77' && \
    # Fix the ACP cancel (stop button) None-crash. NOTE: as of v0.23.5 the
    # upstream server.py already uses `result.get("final_response") or ""` at
    # the turn-finished site, so this sed is a no-op here — it is kept as a
    # guard: if a future hermes reverts to the buggy `.get(..., "")` form the
    # sed patches it again (it only matches that exact buggy string, so it can
    # never corrupt the fixed form). Re-verify after any hermes bump.
    sed -i 's/final_response = result.get("final_response", "")/final_response = result.get("final_response") or ""/' \
        /tmp/hermes-agent/acp_adapter/server.py && \
    # Extract hermes's [tool.uv] override-dependencies into a file, then pass
    # them to the install via UV_OVERRIDE. `uv pip install <dir>` runs in
    # pip-mode and only reads [tool.uv] overrides from the CWD's pyproject.toml;
    # upstream builds from the repo root (or its lockfile) so its overrides
    # apply, but we install from a different CWD, so they'd be silently dropped
    # and the install would fail on browser-harness 0.1.13 (pins pillow==12.3.0)
    # vs hermes's own pillow==13.0.0. Passing them explicitly reproduces
    # upstream's resolution regardless of CWD, and re-deriving them from the
    # clone means they stay correct on any future hermes bump (empty list is a
    # no-op, so this is safe even if a future version drops [tool.uv]).
    python3 -c "import tomllib,pathlib as p; o=tomllib.load(open('/tmp/hermes-agent/pyproject.toml','rb')).get('tool',{}).get('uv',{}).get('override-dependencies',[]); p.Path('/tmp/hermes-overrides.txt').write_text('\n'.join(o)+('\n' if o else ''))" && \
    export UV_OVERRIDE=/tmp/hermes-overrides.txt && \
    # Install hermes-agent into the conda environment
    # hermes setup.py blocks bdist_wheel outside Nix; set HERMES_NIX_BUILD=1 to allow wheel build in Docker
    HERMES_NIX_BUILD=1 uv pip install --system --no-cache '/tmp/hermes-agent[acp]' && \
    unset UV_OVERRIDE && \
    # Install Matrix adapter dependencies (mautrix[encryption], etc.)
    # libolm-dev provides system olm library; CMAKE_POLICY_VERSION_MINIMUM
    # needed because python-olm's CMakeLists requires CMake < 3.5 (removed in 26.04)
    apt-get update --yes && \
    apt-get install --yes --no-install-recommends libolm-dev && \
    apt-get clean && rm -rf /var/lib/apt/lists/* && \
    CMAKE_POLICY_VERSION_MINIMUM=3.5 uv pip install --system --no-cache \
        'mautrix[encryption]==0.21.*' \
        'aiosqlite==0.22.*' \
        'asyncpg==0.31.*' \
        'aiohttp-socks==0.11.*' \
        && \
    fix-permissions "${CONDA_DIR}"

# Dashboard web_dist (built in the isolated hermes_frontend node:26 stage above,
# because v0.23.5's web/ needs Node>=26+pnpm and the base image ships Node 24).
# pip install doesn't include web_dist (not in package-data), so copy it in here.
# Required by jupyter-hermes-proxy which runs `hermes dashboard --skip-build`.
COPY --from=hermes_frontend /src/hermes-agent/hermes_cli/web_dist /opt/conda/lib/python3.14/site-packages/hermes_cli/web_dist
# Own web_dist like the rest of site-packages (the COPY lands after the
# fix-permissions above, so it would otherwise be root-owned). The dashboard
# serves it read-only via --skip-build, but match the surrounding ownership.
RUN chown -R "${NB_UID}:${NB_GID}" /opt/conda/lib/python3.14/site-packages/hermes_cli/web_dist

# Chat PTY TUI bundle (built in the hermes_frontend node:26 stage via
# scripts/build/tui.mjs). Like web_dist, pip install does NOT ship it and the
# wheel has no ui-tui/ source workspace, so the Chat tab's `hermes --tui` PTY
# would otherwise hard-exit 1. Copy the self-contained product (single-file
# ESM bundle at dist/entry.js + dist/scripts/ Python helpers + a
# type:module package.json) to a stable path and point the launcher at it via
# HERMES_TUI_DIR — this makes _make_tui_argv take the prebuilt-bundle fast path
# (`node --expose-gc <dir>/dist/entry.js`) and skip source-dep preparation
# entirely (the nix/packaged-release path it was designed for).
COPY --from=hermes_frontend /opt/products_tui /opt/hermes-tui
RUN chown -R "${NB_UID}:${NB_GID}" /opt/hermes-tui
ENV HERMES_TUI_DIR=/opt/hermes-tui
# Pin the TUI's node binary to the conda node. Without this, _make_tui_argv's
# _tui_node_bin() falls through to ensure("node"), which takes the shared PM
# install lock (/home/jovyan/.hermes/tools/.install.lock) — held by the running
# gateway — so a Chat PTY spawn racing any PM op stalls indefinitely. The
# HERMES_NODE override (checked before ensure) makes the launcher use the node
# already in the image and never touch the lock. Re-verify the path after a
# base-image or conda-node bump.
ENV HERMES_NODE=/opt/conda/bin/node

# Python 3.14 daemon_pool fix: as of v0.22.2 (and unchanged in v0.23.5 —
# tools/daemon_pool.py is byte-identical between the two) upstream ALREADY
# ships both fixes our local override provided (the sys._create_worker_context()
# guard in _adjust_thread_count AND the contextvar-propagating submit()). The
# old hermes_daemon_pool_314.py was a 0.21.3 snapshot and is now STALE — keeping
# it would regress upstream's newer daemon_pool. So we no longer override the
# module.
# The gate below is kept as a build-time regression net: it exercises the
# installed (upstream) tools/daemon_pool on Python 3.14 — submit + results,
# daemon worker flag, _threads_queues absence, initializer path, and a
# wedged-worker exit check — failing the build if a future hermes bump breaks it.
# Re-verify this gate after any hermes-agent version bump.
COPY hermes_daemon_pool_gate.py /tmp/hermes-daemon-pool-gate.py
RUN PYTHONDONTWRITEBYTECODE=1 python3 /tmp/hermes-daemon-pool-gate.py "${CONDA_DIR}/lib/python3.14/site-packages" && \
    rm -f /tmp/hermes-daemon-pool-gate.py

# ------------------------------------------------------------------
# ACP turn-stall watchdog — fixes %%hermes "Redirected the active turn".
#
# Root cause: the `hermes acp` server serializes turns per session via
# state.is_running and folds any prompt arriving during an in-flight turn into
# it ("active-turn redirect"), replying "Redirected the active turn with your
# correction." When the in-flight turn wedges (dropped/hung LLM stream, or a
# stuck approval/tool call), NOTHING clears is_running — the exception path
# only covers exceptions, not hangs — so every later prompt is permanently
# swallowed and answered with nothing; the magic then wrote that ack into the
# notebook as the "answer" (the "%%hermes is broken" symptom).
#
# Fix (hermes-agent / acp_adapter, installed above): a server-side watchdog
# thread that hard-interrupts a session with no client-visible activity for
# HERMES_ACP_TURN_STALL_TIMEOUT seconds (default 300), reusing the existing
# cancel() path (cancel_event + request_hard_interrupt). Activity-based, so a
# long healthy streaming turn is never touched. The companion magic-side
# changes (redirect-ack cancel+retry-once, stderr drain, meaningful timeout)
# ship via the jupyter-ai-hermes-magics build context below.
#
# Re-verify this whole step after any hermes-agent version bump: the patch
# script is assertion-guarded and fails the build if any anchor drifted.
# Re-verified against v0.23.5 (2026-11): session.py 2 hunks + server.py 8 hunks
# apply cleanly, AST-valid, and all hooked symbols (stream_delta_cb,
# _TurnCallbacks, request_hard_interrupt, cancel_event, is_running, ...) are
# present with identical counts. v0.23.5's server.py refactors (ModelInfo ->
# model_catalog, modes -> modes.py, content-refused handling) are additive and
# do not touch the turn lifecycle the watchdog hooks.
COPY patch_acp_adapter.py /tmp/hermes-acp-watchdog-patch.py
COPY hermes_acp_watchdog_gate.py /tmp/hermes-acp-watchdog-gate.py
RUN SP="${CONDA_DIR}/lib/python3.14/site-packages" && \
    # 1) apply the assertion-guarded patch (non-zero exit => build fails if
    #    the upstream file drifted and the patch needs re-review).
    python3 /tmp/hermes-acp-watchdog-patch.py "$SP" && \
    # 2) functional gate: drive the REAL patched acp_adapter with a fake agent
    #    (no LLM) — a wedged turn must be rescued by the watchdog (redirect
    #    ack -> hard-interrupt -> retry succeeds) and a healthy streaming turn
    #    must NOT be interrupted. Exits non-zero => build fails.
    HERMES_HOME=/tmp/hermes-wd-home PYTHONDONTWRITEBYTECODE=1 \
        python3 /tmp/hermes-acp-watchdog-gate.py && \
    # 3) hand ownership of the patched files (and their .orig-hermes-wd
    #    rollback backups) to the notebook user — a later fix-permissions
    #    runs as ${NB_USER} and cannot chown root-owned files.
    chown "${NB_UID}:${NB_GID}" \
        "$SP/acp_adapter/server.py" \
        "$SP/acp_adapter/session.py" \
        "$SP/acp_adapter/server.py.orig-hermes-wd" \
        "$SP/acp_adapter/session.py.orig-hermes-wd" && \
    rm -f /tmp/hermes-acp-watchdog-patch.py /tmp/hermes-acp-watchdog-gate.py

USER ${NB_UID}

# Code-server extensions (built-in --install-extension)
RUN for ext in \
        llvm-vs-code-extensions.vscode-clangd \
        kylinideteam.cmake-intellisence \
        ms-python.python \
        ms-python.pylint \
        ms-toolsai.jupyter \
        ms-toolsai.vscode-jupyter-powertoys \
        ms-python.black-formatter \
        hediet.vscode-drawio \
        donjayamanne.githistory \
        mhutchie.git-graph \
        waderyan.gitblame \
        codezombiech.gitignore \
        ziyasal.vscode-open-in-github \
        alefragnani.project-manager \
        mads-hartmann.bash-ide-vscode \
        ; do \
        code-server --extensions-dir /usr/lib/code-server/lib/vscode/extensions --install-extension "$ext"; \
    done

# install-vscode-extension script (needed for versioned VSIX downloads from Marketplace)
# --chmod=755 sets the exec bit at COPY time (BuildKit), so no separate chmod is
# needed. A separate `chmod` here would run as ${NB_UID} (jovyan, set at line 653)
# on a root-owned COPYed file and fail with EPERM ("Operation not permitted") on
# both amd64 and arm64.
COPY --chmod=755 install-vscode-extension /usr/local/bin/install-vscode-extension

# Code-server extensions (via install-vscode-extension for versioned downloads)
RUN for ext in \
    formulahendry.acp-client@0.2.0 \
    ; do \
    install-vscode-extension "$ext" --extensions-dir /usr/lib/code-server/lib/vscode/extensions; \
    done && \
    sed -i 's/bn=ln(dn,\["navigator"\])/bn=function(){return navigator}/' \
        /usr/lib/code-server/lib/vscode/extensions/formulahendry.acp-client-*/dist/extension.js

# DeepSeek Harness for VS Code (Jager.dsh-vscode) — community extension providing
# the @dsh chat participant in code-server. Shipped as a checked-in VSIX (the
# marketplace vspackage download is gzip-wrapped; a plain `code-server
# --install-extension <publisher>.<name>` also fails because code-server does not
# query the VS Marketplace by default). The VSIX is version-pinned in the repo
# (extensions/dsh-vscode-0.13.17.vsix); bump the file + this line together.
COPY --chown=${NB_USER}:${NB_GID} extensions/dsh-vscode-0.13.17.vsix /tmp/dsh-vscode.vsix
COPY --chown=${NB_USER}:${NB_GID} assets/dsh-icon-whale.png /tmp/dsh-icon-whale.png
RUN code-server --extensions-dir /usr/lib/code-server/lib/vscode/extensions \
        --install-extension /tmp/dsh-vscode.vsix --force \
    && rm -f /tmp/dsh-vscode.vsix \
    && DSH_EXT=$(ls -d /usr/lib/code-server/lib/vscode/extensions/jager.dsh-vscode-* | head -1) \
    # The bundled media/icon.png is a FULL-COLOR app icon (blue gradient, opaque
    # canvas). VS Code renders activity-bar / sidebar-view icons as MONOCHROME
    # CSS masks using only the alpha channel, tinted with the theme color — so
    # an opaque-canvas app icon shows as a solid filled square ("blank" icon).
    # Swap in assets/dsh-icon-whale.png: a transparent-background whale glyph
    # (alpha = the whale only) extracted from the original icon. It tints
    # correctly on dark AND light themes. Re-extract if the extension's brand
    # changes; keep the name stable so this line doesn't need updating.
    && cp -f /tmp/dsh-icon-whale.png "$DSH_EXT/media/icon.png" \
    && chown ${NB_USER}:${NB_GID} "$DSH_EXT/media/icon.png" \
    && rm -f /tmp/dsh-icon-whale.png \
    && echo "dsh-vscode extension: $(basename "$DSH_EXT")" \
    && echo "dsh icon: $(wc -c < "$DSH_EXT/media/icon.png") bytes (monochrome whale glyph)"

# Jupyter AI
# jupyterlab-notebook-awareness is the frontend that publishes the focused cell
# into server-side YDoc awareness — exactly what jupyter-ai's get_active_cell_id /
# run_cell / run_all_cells read. jupyter-ai 3.1.x shipped it as a MAIN dependency,
# so it was installed and cell execution worked. jupyter-ai 3.2.x (shipped in image
# 0.2.78) demoted it to an optional extra (rtc / rtc-jsd), so a plain `jupyter-ai`
# install no longer pulls it in. Without it, run_cell hard-fails with "No active
# cell found. Make sure the notebook is focused." even when a cell IS focused in
# the browser, and hermes falls back to running the cell's source in its own REPL
# (output in chat, notebook cell never runs). Pin to the range jupyter-ai 3.2.x
# itself declares so the native path works again.
RUN uv pip install --system --no-cache \
    'jupyter-ai==3.2.*' \
    'jupyterlab-notebook-awareness>=0.2.0,<0.3.0' \
    # 'jupyter-ai-jupyternaut' \
    # 'jupyter-ai-magic-commands' \
    && \
    mamba clean --all -f -y && \
    fix-permissions "${CONDA_DIR}"

# Pin jupyter_server_documents to 0.3.0 (jupyter-ai has no version constraint and
# uv resolves to 0.2.5 by default). 0.3.0 hardcodes serverSideExecution="true",
# which routes cell execution through a server-side handler with allow_stdin=False,
# breaking input(). Patch to "false" to use the standard kernel WebSocket instead.
RUN uv pip install --system --no-cache 'jupyter-server-documents==0.3.*' && \
    sed -i 's/page_config\["serverSideExecution"\] = "true"/page_config\["serverSideExecution"\] = "false"/' "$(python3 -c 'import jupyter_server_documents.app as a; print(a.__file__)')" && \
    fix-permissions "${CONDA_DIR}"

# Install jupyter-ai-hermes and jupyter-hermes-proxy from build contexts
# The Makefile passes --build-context for each submodule, avoiding symlinks
# and the "too many links" buildkit error.
COPY --from=jupyter-ai-hermes --chown=${NB_USER}:${NB_GID} . /tmp/jupyter-ai-hermes
COPY --from=jupyter-hermes-proxy --chown=${NB_USER}:${NB_GID} . /tmp/jupyter-hermes-proxy
RUN uv pip install --system --no-cache \
    /tmp/jupyter-ai-hermes \
    /tmp/jupyter-hermes-proxy \
    && \
    # Pin agent-client-protocol to 0.9.0 AFTER jupyter-ai-hermes install.
    # jupyter-ai-hermes -> jupyter-ai-acp-client -> agent-client-protocol>=0.11,
    # but Hermes acp_adapter requires 0.9.0 (needs ModelInfo in acp.schema).
    # 0.9.0 works for both — jupyter-ai-acp-client's >=0.11 constraint is overly strict.
    uv pip install --system --no-cache 'agent-client-protocol==0.9.0' && \
    rm -rf /tmp/jupyter-ai-hermes /tmp/jupyter-hermes-proxy && \
    fix-permissions "${CONDA_DIR}"

# Install jupyter-dsh-proxy (JupyterLab launcher tile for the dsh web UI) from
# its build context. URL-mode proxy: it points at the dsh web server started by
# the 41-dsh-web boot hook (shared with the VS Code extension instance). The
# entry point is auto-discovered by jupyter-server-proxy — no extra config.
COPY --from=jupyter-dsh-proxy --chown=${NB_USER}:${NB_GID} . /tmp/jupyter-dsh-proxy
RUN uv pip install --system --no-cache /tmp/jupyter-dsh-proxy && \
    rm -rf /tmp/jupyter-dsh-proxy && \
    fix-permissions "${CONDA_DIR}"

# Patch jupyter-ai-tools AFTER all installs (jupyter-ai-hermes reinstalls it).
# _resolve_cell_id misidentifies numeric cell IDs as indices: JupyterLab 4+ YDoc
# cell IDs can be short numeric strings (e.g. "22334524"). _is_index_like() returns
# True for any numeric string, so such cell IDs are treated as array indices →
# "Invalid cell index" → run_cell/select_cell fail. Fix: only treat as index if
# value < 10000 (larger numbers are cell IDs, not indices).
RUN NBKIT="$(python3 -c 'import jupyter_ai_tools.toolkits.notebook as m; print(m.__file__)')" && \
    sed -i 's/    elif _is_index_like(cell_id_or_index):/    elif _is_index_like(cell_id_or_index) and int(cell_id_or_index) < 10000:/' "$NBKIT" && \
    fix-permissions "${CONDA_DIR}"

# Install cppmanlite from build context (submodule, same pattern as jupyter-ai-hermes)
COPY --from=cppmanlite --chown=${NB_USER}:${NB_GID} . /tmp/cppmanlite
RUN uv pip install --system --no-cache /tmp/cppmanlite && \
    rm -rf /tmp/cppmanlite && \
    fix-permissions "${CONDA_DIR}"

# Install jupyterlab-pwa from build context (PWA support: manifest, service worker, installability)
COPY --from=jupyterlab-pwa --chown=${NB_USER}:${NB_GID} . /tmp/jupyterlab-pwa
RUN uv pip install --system --no-cache /tmp/jupyterlab-pwa && \
    rm -rf /tmp/jupyterlab-pwa && \
    fix-permissions "${CONDA_DIR}"

# Install jupyter-ai-hermes-magics from build context (%%hermes cell magic)
COPY --from=jupyter-ai-hermes-magics --chown=${NB_USER}:${NB_GID} . /tmp/jupyter-ai-hermes-magics
RUN uv pip install --system --no-cache /tmp/jupyter-ai-hermes-magics && \
    rm -rf /tmp/jupyter-ai-hermes-magics && \
    fix-permissions "${CONDA_DIR}"

# Install sliveshow (animated-slideshow JupyterLab extension) + anywidget
# (JS-rendered widget library). Plain PyPI wheels, NOT build contexts.
#  - sliveshow 0.2.5 is a statically-BUNDLED labextension (bundled static/*.js
#    + a remoteEntry.<hash>.js federation manifest, main: lib/index.js,
#    @jupyterlab ^4.4.0 deps) — structurally identical to the in-repo
#    jupyter-divewidgets, which already loads in this prebuilt lab. So a plain
#    `uv pip install` (which drops the frontend into
#    /opt/conda/share/jupyter/labextensions/sliveshow/) is picked up by the
#    prebuilt lab at runtime — NO `jupyter lab build` needed.
#  - anywidget 0.11.0 is a JS-rendered widget (no labextension at all; renders
#    in the browser via static imports). NOTE: the PyPI name is `anywidget`
#    (the bare "anywidgets" 404s).
# Version-asserted so the build fails loudly if a pinned version disappears.
RUN uv pip install --system --no-cache \
        'sliveshow==0.2.5' \
        'anywidget==0.11.0' \
    && /opt/conda/bin/python -c "import importlib.metadata as m; v1=m.version('sliveshow'); v2=m.version('anywidget'); assert v1=='0.2.5', v1; assert v2=='0.11.0', v2; print('sliveshow', v1, '| anywidget', v2)" \
    && /opt/conda/bin/python -c "import anywidget; print('anywidget import ok:', anywidget.__version__)" \
    && /opt/conda/bin/python -c "import sliveshow; print('sliveshow import ok')" \
    && fix-permissions "${CONDA_DIR}"

# ------------------------------------------------------------------
# HTTP-MCP client compat patch — fixes %%hermes "turn runs but writes no cell".
#
# Root cause (v0.23.5 regression): hermes's HTTP-MCP transport calls
#   streamable_http_client(url, http_client=..., max_sse_event_size=...)
# but the image ships **mcp 1.30.0**, whose streamable_http_client does NOT
# accept max_sse_event_size (an mcp>=2.0 kwarg). The result: TypeError on every
# HTTP-MCP connect -> 3 retries (1+2+4s) exceed the 5s connect_timeout ->
# asyncio.wait_for cancels the connect (CancelledError) -> the Jupyter editor
# MCP server (fastmcp-slim 3.4.11 on localhost:3001/mcp) is dropped -> the
# jupyter tools (add_cell / run_cell / read_notebook_cells) never register ->
# the agent has no way to write/execute a cell and the turn stalls.
#
# The mcp version CANNOT be bumped to hermes's 2.3.0: the editor MCP *server*
# (fastmcp-slim 3.4.11) pins `mcp<2.0,>=1.24.0`, so the client (mcp 2.3.0) and
# the server (mcp <2.0) cannot both be satisfied in one shared site-packages.
# The fix is a compatibility patch: pass max_sse_event_size only when the
# installed SDK's signature supports it (else the SDK's default SSE cap, which
# is fine for cell content). Same blocker class as the pnpm/Node26 frontend
# build and the pillow/browser-harness override.
#
# Placement: AFTER the jupyter-ai==3.2.* install above (the step that pulls
# mcp 1.30.0 in via fastmcp-slim) and AFTER all later `uv pip install` steps
# that could otherwise re-resolve mcp — so the gate validates the transport
# against the FINAL installed mcp SDK. (Running it earlier fails: `No module
# named 'mcp'` — the package is not on disk yet at the hermes-install stage.)
# Runs as ${NB_UID} (no chown needed: the patch script edits the already-NB_UID-
# owned file in place and its backup is created by the same user).
#
# Re-verify patch_mcp_transport.py + hermes_mcp_transport_gate.py after any
# hermes-agent version bump (the patch is assertion-guarded and the gate is a
# regression net; both fail the build if the call site / SDK drift).
COPY --chown=${NB_USER}:${NB_GID} patch_mcp_transport.py /tmp/hermes-mcp-transport-patch.py
COPY --chown=${NB_USER}:${NB_GID} hermes_mcp_transport_gate.py /tmp/hermes-mcp-transport-gate.py
RUN SP="${CONDA_DIR}/lib/python3.14/site-packages" && \
    chmod 644 /tmp/hermes-mcp-transport-patch.py /tmp/hermes-mcp-transport-gate.py && \
    python3 /tmp/hermes-mcp-transport-patch.py "$SP" && \
    python3 /tmp/hermes-mcp-transport-gate.py "$SP" && \
    rm -f /tmp/hermes-mcp-transport-patch.py /tmp/hermes-mcp-transport-gate.py

# ──────────────────────────────────────────────────────────────────────────
# DeepSeek Harness (dsh) + dsh-openai-shim
#
# Layering (IMPORTANT): the dsh runtime (~262MB, self-contained Node SEA) and
# the shim are installed into the CONDA ENV (/opt/conda) — the ephemeral image
# layer — using `uv pip install --system` (shim) and `npm i -g` (dsh runtime).
# Never `--user`, never ~/.local. Nothing in this block touches the user home.
# Only DSH_HOME ($HOME/.dsh) is written by dsh itself at RUNTIME (profiles/
# sessions/user plugins) on the NFS-mounted home. A fresh home is fine: dsh
# auto-initializes its profile skeleton on first use.
#
#   @deepseek-ai/dsh (npm) → the complete dsh CLI + Web UI + ACP + 262MB runtime
#                            (replaces deepseek-harness-sdk 0.1.5rc1 which was
#                            the SDK-focused build missing web-app frontend)
#   dsh-openai-shim        → zero-dep OpenAI-compatible proxy (build context);
#                            remaps reasoning_effort + clamps max_tokens so dsh's
#                            DeepSeek route works against Socrates/LiteLLM/sglang
#   pnpm                   → needed ONLY for `dsh plugin add`; running dsh needs no pnpm
#
# The npm `dsh` reads DEEPSEEK_BASE_URL + DEEPSEEK_API_KEY env at runtime
# (confirmed in source: "DEEPSEEK_BASE_URL wins when set"), so routing env
# auto-directs all dsh LLM calls through the in-pod shim without any profile
# patch. Both values are image ARCHITECTURE constants, not deployment policy:
#   DEEPSEEK_BASE_URL = the loopback shim endpoint. The shim's port is
#     DSH_SHIM_PORT (default 8090) and no deployment overrides it, so the
#     URL is constant. "deepseek-official" is dsh's stock provider NAME —
#     the base-url redirect is what makes it a transport to the shim.
#   DEEPSEEK_API_KEY  = a placeholder. dsh's deepseek provider hard-refuses
#     to run without a key env present; the shim ignores the inbound key
#     (loopback-only, no auth) — the REAL upstream key is the provider's
#     api_key in ~/.dsh/proxy.conf. Value is arbitrary; any non-empty string
#     works.
# Baking them as ENV (instead of per-hub extraEnv) makes local
# `docker run` behave identically to the hub (singleuser pods inherit image
# ENV), with zero duplication. A deployment that ever needs a different shim
# port overrides at RUNTIME (pod extraEnv / `docker run -e`), which wins over
# image ENV — no ARG needed.
ENV DEEPSEEK_BASE_URL=http://127.0.0.1:8090/v1
ENV DEEPSEEK_API_KEY=***
# ──────────────────────────────────────────────────────────────────────────
COPY --from=dsh-openai-shim --chown=${NB_USER}:${NB_GID} . /tmp/dsh-openai-shim
# Hard install: shim (pip) + the dsh @deepseek-ai family (STAGED npm ci) + pnpm,
# all into the conda env (ephemeral layer). Node 24 is already in conda (~line 319).
#
# ── VERSION LOCK (the 0.2.67 bug and its fix) ──────────────────────────────
# A bare `npm install -g @deepseek-ai/dsh@0.1.5-rc.2` pins ONLY the top-level
# `dsh` package; its ~240 internal `@deepseek-ai/*` deps use CARET ranges, so a
# fresh install resolves them to whatever is newest at build time. When the
# 0.1.5-rc.3 family was published (after 0.2.64 was built) those carets
# floated to rc.3, which restructures the npm tree so `dsh-sandbox-local` (a
# devDep of `dsh`, a prod dep of `dsh-base`) becomes NESTED where dsh's plugin
# loader (createRequire(...).resolve) cannot find it -> `dsh web` crashes at
# boot ("plugin(s) failed to load: dsh-sandbox-local") -> the JupyterLab
# "DeepSeek harness" launcher page hangs. This was the 0.2.67 regression.
#
# FIX: install dsh as a STAGED project (a private package.json depending on
# @deepseek-ai/dsh, with `overrides` pinning the ENTIRE @deepseek-ai family to
# the exact versions the staged files specify — currently 0.2.2-rc.5 — see
# dsh-stage-package.json) and lock the whole resolved tree in
# a committed package-lock.json. `npm ci` (lockfile-driven, exact) reproduces
# that tree bit-for-bit on every build — no caret range can ever float again. The staged
# (project) layout is also the one dsh's plugin loader + HMR service accept under
# the bare production launch (`nohup setsid dsh web --port 3080`): the flat
# GLOBAL layout of `npm install -g <241 pkgs>` instead over-discovers
# cordis-plugin-hmr, which requires `node --expose-internals` (not allowed in
# NODE_OPTIONS) and crashes the bare launch. Verified end-to-end in-image:
# npm ci -> tokenless patch -> bare `dsh web` -> HTTP 200 real UI. (Subpath
# support is NATIVE in dsh >=0.2.0-rc.1 — no build patch; see the note below.)
#
# To bump dsh: regenerate dsh-stage-package.json (overrides) + run `npm install`
# to refresh dsh-stage-package-lock.json from a known-good tree, confirm `dsh web`
# serves, and rebuild. Do NOT hand-edit individual pins.
#   --cache /tmp/dsh-npm-cache: the in-image /home/${NB_USER}/.npm is left
#   root-owned by an earlier root step, so npm's default cache EACCES as ${NB_UID};
#   using an ephemeral cache sidesteps it.
#   dsh is symlinked onto PATH so the 41-dsh-web boot hook (`dsh web`) needs no
#   change; DSH_ROOT is the staged dsh package dir the patchers + gates target.
COPY --chown=${NB_USER}:${NB_GID} dsh-stage-package.json dsh-stage-package-lock.json /tmp/
RUN mkdir -p /opt/conda/lib/dsh-stage \
    && cp /tmp/dsh-stage-package.json /opt/conda/lib/dsh-stage/package.json \
    && cp /tmp/dsh-stage-package-lock.json /opt/conda/lib/dsh-stage/package-lock.json \
    && cd /opt/conda/lib/dsh-stage \
    && npm ci --no-fund --no-audit --cache /tmp/dsh-npm-cache \
    && ln -sf /opt/conda/lib/dsh-stage/node_modules/.bin/dsh /opt/conda/bin/dsh \
    && uv pip install --system --no-cache /tmp/dsh-openai-shim \
    && npm install -g --no-fund --no-audit --cache /tmp/dsh-npm-cache pnpm \
    && rm -rf /tmp/dsh-openai-shim /tmp/dsh-npm-cache /tmp/dsh-stage-package*.json \
    && fix-permissions "${CONDA_DIR}"
# Non-fatal sanity: surface the resolved paths/versions in the build log.
RUN echo "dsh CLI:  $(command -v dsh || echo 'MISSING — check PATH') v$(dsh --version 2>/dev/null | head -1)" \
    && echo "dsh root: /opt/conda/lib/dsh-stage/node_modules/@deepseek-ai/dsh" \
    && echo "dsh web: $(dsh web --help 2>&1 | head -1)" \
    && echo "pnpm:   $(pnpm --version 2>/dev/null || echo 'MISSING')" \
    && echo "shim:   $(command -v dsh-openai-shim || echo 'MISSING')"
# GATE: the shim must stay deployment-agnostic — NO hardcoded provider
# endpoints/URLs in the package. All providers (deployment + student custom)
# live in the student's ~/.dsh/proxy.conf; the deployment refreshes its own
# entries there via `dsh-proxy sync` (in-pod, from the DIVEAI_* / LITELLM_*
# spawner env). Fails the build if a deployment host or the old hardcoded
# catalog constants reappear, and functionally verifies file-based
# (env-inert) resolution + the sync-never-clobbers contract.
# Re-verify this gate after any dsh-openai-shim refactor.
COPY --chown=${NB_USER}:${NB_GID} dsh_shim_deployment_agnostic_gate.py /tmp/dsh-shim-gate.py
RUN PYTHONDONTWRITEBYTECODE=1 python3 /tmp/dsh-shim-gate.py \
    && rm -f /tmp/dsh-shim-gate.py

# ──────────────────────────────────────────────────────────────────────────
# dsh web UI: DISABLE the launch-token/cookie requirement (divendb-only).
# `dsh --profile web` mints a random launch token and gates the page + every
# /api + WebSocket call behind a token->signed-cookie exchange; there is no
# flag/env/config to turn it off. In this image the server binds 127.0.0.1
# only and is reachable ONLY via the code-server port-forward, which is itself
# behind JupyterHub auth (and implies full pod shell) — so the token adds no
# real security, only friction. The patch removes the token/cookie requirement
# while KEEPING the loopback host-fence (isTrustedApiRequest -> 403), the real
# network boundary. Deterministic + loud: if a future dsh version bumps change
# the source shape, the assertions below fail the build rather than silently
# shipping a token-gated image. (Divendb-specific; not a dsh upstream change.)
# ──────────────────────────────────────────────────────────────────────────
COPY --chown=${NB_USER}:${NB_GID} dsh-web-tokenless.py /tmp/dsh-web-tokenless.py
RUN DSH_ROOT=/opt/conda/lib/dsh-stage/node_modules/@deepseek-ai/dsh \
    && python /tmp/dsh-web-tokenless.py \
    && rm -f /tmp/dsh-web-tokenless.py \
    && [ "$(find /opt/conda/lib/dsh-stage/node_modules/@deepseek-ai \
              -path '*dsh-client-connection/lib/index.js' \
              -exec grep -l 'dsh-web-tokenless' {} + 2>/dev/null | wc -l)" -ge 1 ]

# ──────────────────────────────────────────────────────────────────────────
# dsh web UI: HIDE the "open in <app>" surface (divnedb-only).
# The top-right "open in VS Code" split button (dsh-client-ui-open-in-app)
# SPAWNS a native desktop app (code/Cursor/Zed/JetBrains) via
# dsh-host-open-in-app — it needs a display manager, which the headless
# singleuser pod lacks. So the icon is DEAD here; the working editor is the
# JupyterLab "VS Code" launcher tile (jupyter-vscode-proxy -> code-server,
# with the dsh extension baked in). This patch no-ops the client plugin's
# apply() so the dead surface never renders. Deterministic + loud: if a dsh
# version bump changes the apply() shape, the assertion fails the build
# rather than silently shipping an image that still shows a broken icon.
# (Divendb-specific; not a dsh upstream change.)
# ──────────────────────────────────────────────────────────────────────────
COPY --chown=${NB_USER}:${NB_GID} dsh-web-openinapp-hidden.py /tmp/dsh-web-openinapp-hidden.py
RUN DSH_ROOT=/opt/conda/lib/dsh-stage/node_modules/@deepseek-ai/dsh \
    && python /tmp/dsh-web-openinapp-hidden.py \
    && rm -f /tmp/dsh-web-openinapp-hidden.py \
    && [ "$(find /opt/conda/lib/dsh-stage/node_modules/@deepseek-ai \
              -path '*dsh-client-ui-open-in-app/lib/client.js' \
              -exec grep -l 'dsh-web-openinapp-hidden' {} + 2>/dev/null | wc -l)" -ge 1 ]

# ──────────────────────────────────────────────────────────────────────────
# dsh web UI subpath support — now NATIVE in dsh (no build patch).
# dsh ships the web SPA already base-aware: <base href="./"> is hardcoded in
# dsh-host-frontend-static, and the RPC / api / WS / export routes use
# document.baseURI + leading-slash stripping (.slice(1)). The
# divendb image is reached only through the code-server proxy subpath
# (…/vscode/proxy/3080/); upstream now resolves every client-side URL
# base-aware, so the former dsh-web-subpath.py build patcher is REMOVED
# (dead code for >=0.2.0-rc.1 — its exact-match patches target pre-0.2.0
# source and fail the build; do NOT re-add it). The gate below is the
# regression guard: if a future dsh bump ever regresses to an origin-absolute
# SPA (re-introducing the subpath 404/blank-page break), the build FAILS
# loudly instead of shipping a broken student UI.
RUN DSH_BASE=/opt/conda/lib/dsh-stage/node_modules/@deepseek-ai \
    && grep -q 'base href="\./"' "$DSH_BASE/dsh-host-frontend-static/lib/index.js" \
      || { echo "dsh subpath REGRESSED: <base href=\"./\"> missing from host-frontend-static (origin-absolute SPA? re-add a subpath patcher)"; exit 1; } \
    && grep -q 'document.baseURI' "$DSH_BASE/dsh-api-gateway/lib/client.browser.js" \
      || { echo "dsh subpath REGRESSED: document.baseURI missing from api-gateway client.browser (WS base no longer base-aware)"; exit 1; } \
    && echo "dsh subpath gate: OK — web SPA is base-aware (native, no patch)"
# ──────────────────────────────────────────────────────────────────────────

# ──────────────────────────────────────────────────────────────────────────
# dsh web BOOT gate — the end-to-end guard that a per-file patch gate cannot
# provide. A patch matching a file proves nothing about `dsh web`
# actually STARTING. This gate launches `dsh web` (throwaway DSH_HOME/port) and
# requires the tokenless-patched server to answer the index with HTTP 2xx/3xx.
# A boot crash — e.g. "plugin(s) failed to load: dsh-sandbox-local" from an npm
# layout that nests a plugin where dsh's loader can't resolve it — means no
# response, so the build fails LOUDLY instead of shipping an image whose
# "DeepSeek harness" launcher page hangs. (This is the exact 0.2.67 failure
# that the earlier patch gates failed to catch.)
# ──────────────────────────────────────────────────────────────────────────
COPY --chown=${NB_USER}:${NB_GID} dsh_web_boot_gate.sh /tmp/dsh-web-boot-gate.sh
RUN bash /tmp/dsh-web-boot-gate.sh \
    && rm -f /tmp/dsh-web-boot-gate.sh

# ──────────────────────────────────────────────────────────────────────────
# NOTE: the jupyter-ai-dsh ACP *persona* was removed (0.2.49). dsh is now used
# via the dsh-openai-shim proxy + the `Jager.dsh-vscode` code-server extension
# (in-editor @dsh chat, installed in the code-server extensions block below),
# not as a Jupyter AI persona.
# ──────────────────────────────────────────────────────────────────────────

# Install jupyter-python-tutor from build context (%%pytutor cell magic)
COPY --from=jupyter-python-tutor --chown=${NB_USER}:${NB_GID} . /tmp/jupyter-python-tutor
RUN uv pip install --system --no-cache /tmp/jupyter-python-tutor && \
    rm -rf /tmp/jupyter-python-tutor && \
    fix-permissions "${CONDA_DIR}"

# Install jupyter-cpp-tutor from build context (%%cpptutor cell magic)
COPY --from=jupyter-cpp-tutor --chown=${NB_USER}:${NB_GID} . /tmp/jupyter-cpp-tutor
RUN uv pip install --system --no-cache /tmp/jupyter-cpp-tutor && \
    rm -rf /tmp/jupyter-cpp-tutor && \
    fix-permissions "${CONDA_DIR}"

# Plotly + data viz + marimo + JupyterLab extensions + nbgrader + course widgets
#
# --build-constraints: hatchling<=1.32.1. hatchling is a build-ISOLATION dep (not
# a runtime dep — absent from the final env) pulled in to build nbgrader/marimo
# from source, whose build hook is hatch-jupyter-builder (stuck at 0.9.1, 2024).
# hatchling 1.32.3 (released 2026-09-17, after the 0.2.50 build) changed
# BuildHookInterface to a 2-param generic, so the old 1-param
# `JupyterBuildHook(BuildHookInterface[JupyterBuildConfig])` subclass raises
# "Too few arguments" at build time. 1.32.1 is the last compatible release and
# is what the working 0.2.50 image resolved. Pin is a build-constraint (not -c,
# which would leak hatchling into the runtime env).
RUN printf 'hatchling<=1.32.1\n' > /tmp/hatchling-build-constraints.txt && \
    mamba install --quiet --yes \
    'plotly=6.9.*' \
    'sqlglot=28.10.*' \
    'polars=1.43.*' \
    'duckdb=1.5.*' \
    && \
    uv pip install --system --no-cache \
    --build-constraints /tmp/hatchling-build-constraints.txt \
    'divewidgets' \
    'nbgrader@git+https://github.com/dive4dec/nbgrader.git@8e0b69a6da48856e6f180d27041b6e1c96602934' \
    'jdc' \
    'marimo[recommended]==0.23.*' \
    'git+https://github.com/dive4dec/jupyter-marimo-proxy@a493c16de8e47a29c8f82ff65b10ee9ae393606c' \
    'kaleido==0.2.*' \
    'jupyterlab-execute-time==3.3.*' \
    && \
    # xtensor 0.9.0 exists ONLY on linux-64 (never built for linux-aarch64; the
    # oldest arm64 xtensor is 0.21.10), so the pinned 'xtensor=0.9.*' makes the
    # solver fail on arm64 with "xtensor=0.9* does not exist". Nothing in
    # root=6.40/xeus-cpp=0.10 actually depends on xtensor, so it is optional.
    # Keep the amd64 pin byte-for-byte (matches the already-published amd64
    # image); omit it on arm64. Complements the arch-aware work in 3d8c1b7.
    XTENSOR_PIN=$(if [ "$(dpkg --print-architecture)" = "amd64" ]; then echo 'xtensor=0.9.*'; fi) && \
    i=0 && until timeout -k 60 900 mamba install --quiet --yes \
        'xeus-cpp=0.10.*' \
        ${XTENSOR_PIN} \
        'root=6.40.*' \
        'root_cxx_standard=23' \
        'gxx_linux-64'; do \
        i=$((i+1)); [ $i -ge 5 ] && exit 1; sleep 10; \
    done \
    && \
    mamba clean --all -f -y && \
    fix-permissions "${CONDA_DIR}"

# Thonny 5 — Tkinter-based rewrite (apt's `thonny` is stuck at 4.1.7 / Qt).
# The conda env already ships tkinter 8.6 + jedi/pylint/docutils/asttokens/
# send2trash; uv pip pulls the remaining 5.0.0 deps (mypy, pyserial, wheel).
# Runs as ${NB_UID} like every other `uv pip install --system` block in this
# stage (the conda env is ${NB_UID}-owned).
RUN uv pip install --system --no-cache 'thonny==5.0.*' \
    && /opt/conda/bin/python -c "import importlib.metadata as m; v=m.version('thonny'); assert v.startswith('5.0'), v; print('thonny', v)" \
    && fix-permissions "${CONDA_DIR}"

# Thonny 5 desktop entry + icon. The PyPI wheel ships neither, and the system
# dirs /usr/share/{pixmaps,applications} are root-owned, so this needs root
# (the block above runs as ${NB_UID} and cannot write them).
USER root
RUN SP=$(/opt/conda/bin/python -c "import site; print(site.getsitepackages()[0])") \
    && mkdir -p /usr/share/pixmaps \
    && cp "${SP}/thonny/res/thonny.png" /usr/share/pixmaps/thonny.png \
    && printf '%s\n' \
        '[Desktop Entry]' 'Type=Application' 'Version=1.0' 'Name=Thonny' \
        'Comment=Python IDE for beginners' \
        'Exec=/opt/conda/bin/thonny %F' 'Icon=thonny' 'Terminal=false' \
        'Categories=Development;IDE;Python;' 'MimeType=text/x-python;' \
      > /usr/share/applications/org.thonny.Thonny.desktop \
    && (update-desktop-database /usr/share/applications 2>/dev/null || true)
USER ${NB_UID}

# === SECURITY (final, authoritative) — eMudhra/emSign CA incident (2026-10-19) ===
# Every earlier `uv pip install` in this stage may have pulled certifi (and
# transitive pip) as a dep into site-packages, SHADOWING the conda copy
# (observed: conda certifi 2026.7.22 overwrites by a pip certifi 2026.5.20).
# The compromised `emSign ECC Root CA - G3` root is in certifi<=2026.7.22 and
# pip<=26.2.1 (MITM of python.org/pypi.org TLS). This runs AFTER all other
# installs so the safe versions are the FINAL ones in the image, and asserts
# on the *imported* certifi (not conda-meta) so a shadow can't slip through.
# (uv itself is a conda binary — fixed by the `uv=0.13.5` mamba pin above, not
# here; `uv pip install uv` would drop a PyPI `uv` into site-packages.)
# Ref: discuss.python.org t/information-for-python-users-regarding-emudhra
#      -emsign-ca-certificate-security-incident/109576
RUN uv pip install --system --no-cache \
        'certifi==2026.10.19' \
        'pip==26.2.2' \
    && /opt/conda/bin/python -c "import certifi,importlib.metadata as m; assert certifi.__version__=='2026.10.19', certifi.__version__; assert m.version('pip')=='26.2.2', m.version('pip'); assert 'emSign ECC Root CA - G3' not in open(certifi.where(),errors='ignore').read(); print('certfix OK:', certifi.__version__)" \
    && fix-permissions "${CONDA_DIR}"

# Copy local files (scripts + configs)
COPY start.sh /usr/local/bin/
COPY start-notebook.sh start-singleuser.sh /usr/local/bin/
COPY jupyter_server_config.py docker_healthcheck.py /etc/jupyter/
COPY --chown="${NB_UID}:${NB_GID}" ipython_config.py "${CONDA_DIR}/etc/ipython/ipython_config.py"
# dsh OpenAI proxy boot hook — start.sh's run-hooks() runs /usr/local/bin/
# before-notebook.d/* as the notebook user right before exec'ing the server.
# CRITICAL: run-hooks() *sources* *.sh files but *executes* other executable
# files, so this hook is `40-dsh-proxy` (NO .sh) — an `exit` in a sourced .sh
# would kill start.sh before the Jupyter server starts. It must be committed
# executable (100755) so COPY preserves the exec bit (no chmod step — the
# active user is NB_UID and can't chmod the root-owned COPY output). Starts the
# shim from ~/.dsh/proxy.conf (default LiteLLM — DiveAI 404s on
# /chat/completions so it is not a valid default; student-overridable via
# dsh-proxy use ...). See the hook header.
COPY before-notebook.d /usr/local/bin/before-notebook.d

FROM base AS prod

# Configure container startup
ENTRYPOINT ["tini", "-g", "--", "micromamba", "run", "-n", "base"]
CMD ["start-notebook.sh"]

# NbGrader
ENV NBGRADER_UID=2000 \
    NBGRADER_USER=nbgrader

USER root

# Create NBGRADER_USER
RUN useradd -l -M -s /bin/bash -N -u "${NBGRADER_UID}" "${NBGRADER_USER}"

USER ${NB_UID}

# nbgrader deploy
RUN mkdir -p ${CONDA_DIR}/srv/exchange && chmod ugo+rw $_

RUN jupyter server extension disable --sys-prefix nbgrader.server_extensions.formgrader && \
    jupyter labextension disable nbgrader:formgrader && \
    jupyter labextension disable nbgrader:course-list && \
    jupyter labextension disable nbgrader:create-assignment

# Configuration files
COPY --chown="${NB_UID}:${NB_GID}" initial-condarc "${CONDA_DIR}/.condarc"
COPY --chown=${NB_USER}:${NB_GID} nbgrader_config.py ${CONDA_DIR}/etc/jupyter/nbgrader_config.py
COPY --chown="${NB_UID}:${NB_GID}" jupyterlab_code_formatter_settings.json "${CONDA_DIR}/share/jupyter/labextensions/jupyterlab_code_formatter/schemas/jupyterlab_code_formatter/settings.json"
COPY --chown="${NB_UID}:${NB_GID}" jupyterlab_code_formatter_settings.json "${CONDA_DIR}/share/jupyter/labextensions/@jupyter-lsp/jupyterlab-lsp/schemas/@jupyter-lsp/jupyterlab-lsp/diagnostics.json"
COPY --chown="${NB_UID}:${NB_GID}" jupyter_server_config.d/ "${CONDA_DIR}/etc/jupyter/jupyter_server_config.d/"

# Disable news and update announcements
RUN jupyter labextension disable "@jupyterlab/apputils-extension:announcements"

RUN fix-permissions "/usr/lib/code-server/lib/vscode/extensions"

# Add Emscripten, CosmoCC to PATH (CUDA removed from PATH — toolkit commented out)
ENV PATH="/opt/emsdk:/opt/emsdk/upstream/emscripten:${PATH}:/opt/cosmocc/bin"
RUN chmod a+w /opt/emsdk/upstream/emscripten/cache

# --- Fix jupyterlab-myst on JupyterLab 4.6 (ydoc 4 singleton) -------------------
# Upstream fix (manifest-only, no JS change) landed on main in 97be567 (2026-06-20)
# but is unreleased as of 2026-09-05 (latest PyPI: 2.7.0, still declares ydoc ^3).
# Bug: https://github.com/jupyter-book/jupyterlab-myst/issues/296
#
# Lab 4.6's @jupyter/ydoc is a module-federation singleton pinned to ^4.0.0-b1
# (resolves to 4.0.0). myst 2.7.0 declares ^3.0.0, so the server-side compat gate
# (get_app_info -> _validate_compatibility, pure semver overlap vs core singletons)
# reports the extension `status: "error"`, its view factory never registers, and
# every .md notebook spins forever on the loading screen. The shipped JS bundles
# carry no ydoc version of their own (0 federation refs in static/*.js) — they
# consume the Lab core ydoc 4 singleton at runtime, exactly the ydoc-3-era case
# Lab's 4.6 migration docs say works. So the fix is the range declaration only.
#
# Placed at the END of the base stage (after all labextension installs) so the
# guard below validates the COMPLETE federated-extension set, not a subset.
#
# (1) Patch the installed extension manifest's ydoc range to accept 3 or 4.
# (2) Gate the build: fail loudly if ANY federated extension (other than the
#     deliberately-excluded @jupyter/nbgrader, see §8 below) still reports an
#     incompatibility, so a future Lab or myst bump can't silently ship a
#     broken .md path again.
#
# When jupyterlab-myst ships a release containing 97be567 (expected 2.8.0+),
# delete the manifest patch and simply pin jupyterlab-myst>=2.8; keep the guard.
RUN python - "$CONDA_DIR/share/jupyter/labextensions/jupyterlab-myst/package.json" <<'PYEOF'
import json, os, shutil, sys
mf = sys.argv[1]
if not os.path.exists(mf + ".orig"):
    shutil.copy(mf, mf + ".orig")           # auditable backup + instant revert
d = json.load(open(mf))
old = d["dependencies"]["@jupyter/ydoc"]
d["dependencies"]["@jupyter/ydoc"] = "^3.0.0||^4.0.0"
with open(mf, "w") as fh:
    json.dump(d, fh, indent=2); fh.write("\n")
print(f"jupyterlab-myst ydoc range: {old} -> {d['dependencies']['@jupyter/ydoc']}")
PYEOF
# Build-time guard: assert every federated extension passes the Lab compat check
# (nbgrader excluded on purpose — it needs a real upstream fix, not a manifest
# nudge; see §8). Fails the build with the exact conflict tuple otherwise.
RUN python - <<'PYEOF'
import os
from jupyterlab.commands import get_app_info, _validate_compatibility
lab_ext_path = os.path.join(os.environ["CONDA_DIR"], "share/jupyter/labextensions")
i = get_app_info(app_options={"labextensions_path": [lab_ext_path]})
bad = {}
for n, d in i["federated_extensions"].items():
    if n == "@jupyter/nbgrader":            # known-broken, non-blocking (see §8)
        continue
    e = _validate_compatibility(n, d["dependencies"], i["core_data"])
    if e:
        bad[n] = e
assert not bad, f"JupyterLab extension(s) incompatible with Lab core: {bad}"
print(f"OK: {len(i['federated_extensions']) - 1} federated extensions pass Lab compat (nbgrader excluded)")
PYEOF
# ---------------------------------------------------------------------------

# --- Fix MyST per-cell rendering on jupyter-ai 3.2 (IContentFactory conflict) --
# Symptom (student-facing): MyST course notebooks render each markdown cell as an
# INDEPENDENT document — frontmatter/title banner repeats, section headers show
# twice (an H1 copy + the real heading), and the "Exercise N" counter resets to 1
# in every cell (all exercises read "Exercise 1"). The known-good jupyter-ai 3.0
# image renders whole-notebook (frontmatter once, exercises 1,2,3...).
#
# Root cause: jupyterlab-myst renders a notebook as ONE document only when its own
# `NotebookPanel.IContentFactory` provider (MySTContentFactory -> MySTMarkdownCell)
# is the winning provider for that token. jupyter-ai 3.2 pulls
#   jupyterlab-ai-commands -> jupyterlab-diff -> jupyterlab-cell-input-footer,
# and cell-input-footer ALSO provides `NotebookPanel.IContentFactory` (with a BASE
# plain-markdown factory). When both are present, cell-input-footer wins the token
# and displaces MyST's whole-notebook renderer -> every cell renders per-cell.
# (This is the upstream bug jupyterlab-myst #300 "Markdown headings duplicated as
# large titles at the top of cells", cause named in #301 "IContentFactory
# conflicts". The #301 fix is UNRELEASED as of jupyterlab-myst 2.7.0, so a version
# bump is not an option yet.)
#
# Fix: drop the two extensions that carry the conflicting provider. This keeps
# jupyter-ai 3.2 (and its run_cell / get_active_cell_id hermes path) intact. The
# prebuilt lab loads labextensions at runtime, so uninstall + removing the
# labextension dirs is sufficient — NO `jupyter lab build` needed (validated
# in-container: with these two removed, a MyST notebook renders whole-notebook,
# byte-identical metrics to the known-good image).
#   - jupyterlab-cell-input-footer : the offending IContentFactory provider.
#   - jupyterlab-diff              : its only in-tree parent; pulled purely to feed
#                                    cell-input-footer, and nothing else in this
#                                    image needs it. Removing it severs the chain.
#
# The trailing guard makes the build FAIL LOUDLY if a future jupyter-ai bump
# re-adds either, so a MyST regression cannot silently ship again.
RUN uv pip uninstall --system --no-cache -y \
        jupyterlab-cell-input-footer \
        jupyterlab-diff \
    && rm -rf "${CONDA_DIR}/share/jupyter/labextensions/jupyterlab-cell-input-footer-extension" \
             "${CONDA_DIR}/share/jupyter/labextensions/jupyterlab-diff" \
    && fix-permissions "${CONDA_DIR}"
# Build-time guard: assert the conflicting IContentFactory provider is gone.
# (jupyterlab-ai-commands itself is harmless — it stays installed; only the
# cell-input-footer token conflict breaks MyST, and that comes in via jupyterlab-diff.)
RUN python - <<'PYEOF'
import importlib.util
for pkg in ("jupyterlab-cell-input-footer", "jupyterlab-diff"):
    assert importlib.util.find_spec(pkg.replace("-", "_")) is None, \
        f"{pkg} is still installed — it conflicts with jupyterlab-myst's " \
        f"IContentFactory and breaks whole-notebook MyST rendering (see #300/#301)"
print("OK: jupyterlab-cell-input-footer + jupyterlab-diff removed (MyST IContentFactory conflict fixed)")
PYEOF
# ---------------------------------------------------------------------------


# ============================================================
# Runtime pip → uv: replace pip with a uv wrapper so that both
# interactive `pip install foo` and programmatic calls go through uv.
# `python -m pip` retains the original pip as an escape hatch.
# conda/mamba install are completely unaffected.
# ============================================================
RUN mv /opt/conda/bin/pip /opt/conda/bin/pip.real && \
    printf '#!/bin/bash\nexec uv pip "${1:-install}" --system "${@:2}"\n' > /opt/conda/bin/pip && \
    chmod +x /opt/conda/bin/pip && \
    mv /opt/conda/bin/pip3 /opt/conda/bin/pip3.real 2>/dev/null || true && \
    ln -sf /opt/conda/bin/pip /opt/conda/bin/pip3

# Add pip→uv wrapper for interactive shells.
# In base env: use uv (faster; base pip is already replaced with a uv wrapper).
# In a user conda env: defer to that env's real pip so uv is not forced.
# UV_LINK_MODE=copy in ENV: suppress hardlink warnings (cache on NFS, target may be overlay or NFS).
USER root
RUN cat <<'EOF' >> /etc/bash.bashrc
pip() {
    if [[ "$CONDA_DEFAULT_ENV" == "base" || -z "$CONDA_DEFAULT_ENV" ]]; then
        local cmd="$1"; shift
        command uv pip "$cmd" --system --python "$(command -v python)" "$@"
    else
        command pip "$@"
    fi
}
pip3() {
    if [[ "$CONDA_DEFAULT_ENV" == "base" || -z "$CONDA_DEFAULT_ENV" ]]; then
        local cmd="$1"; shift
        command uv pip "$cmd" --system --python "$(command -v python)" "$@"
    else
        command pip3 "$@"
    fi
}
EOF
USER ${NB_UID}

# Install jupyter-storage-usage from pre-built wheel (server extension)
# 0.1.2 = no-limit default: HARD_LIMIT_BYTES default 0 (standalone `docker run`
# shows "no limit"); the hub always injects its resolved per-user limit, so hubs
# are unaffected. See jupyter-storage-usage v0.1.2.
COPY jupyter_storage_usage-0.1.2-py3-none-any.whl /tmp/
RUN uv pip install --system --no-cache /tmp/jupyter_storage_usage-0.1.2-py3-none-any.whl && \
    fix-permissions "${CONDA_DIR}"

# Remove the 8 BUILT-IN ACP agent personas shipped by the third-party
# `jupyter-ai-acp-client` package (claude/codex/copilot/goose/kilo/kiro/
# mistral-vibe/opencode). Only Hermes is actually wired up; the built-ins are
# registered as `jupyter_ai.personas` entry points that jupyter-ai's
# PersonaManager loads unconditionally, so they all show in the @-mention
# dropdown next to Hermes. (Copilot is especially confusing: the image ships
# VS Code, which drops a /usr/bin/copilot *shim* that satisfies copilot's
# shutil.which("copilot") guard, so that persona loads even though the real
# GitHub Copilot CLI/ACP agent is absent.)
#
# We strip the 8 lines from jupyter-ai-acp-client's OWN dist-info
# entry_points.txt. Hermes' entry point lives in a SEPARATE dist-info
# (jupyter_ai_hermes / hermes_agent), so it is untouched. This must run AFTER
# every `uv pip install` in this stage — a later reinstall of
# jupyter-ai-acp-client would regenerate the file and re-add them — hence it is
# placed here, after the last install (jupyter-storage-usage). Metadata-only
# edit (rewrites a small text file in site-packages), no data layer.
# Idempotent: re-running simply removes nothing.
RUN python3 - <<'PY'
import glob, re
BUILTIN = re.compile(
    r"^\s*(claude|codex|copilot|goose|kilo|kiro|mistral-vibe|opencode)-acp\s*="
)
removed_any = False
for epf in glob.glob("/opt/conda/lib/python*/site-packages/jupyter_ai_acp_client-*.dist-info/entry_points.txt"):
    kept, removed = [], []
    for ln in open(epf, errors="replace").read().splitlines():
        if BUILTIN.match(ln):
            removed.append(ln.split("=")[0].strip())
            continue
        kept.append(ln)
    open(epf, "w").write("\n".join(kept).rstrip() + "\n")
    removed_any = removed_any or bool(removed)
print("persona filter: removed", "OK" if removed_any else "(none — already filtered)")
PY
# Verify Hermes is still registered (its entry point is in a separate dist-info,
# never touched above) so a bad filter can't silently drop the one persona we want.
RUN grep -rq "hermes-acp" /opt/conda/lib/python*/site-packages/*jupyter_ai_hermes*.dist-info/entry_points.txt \
    && echo "hermes persona entry point: OK" \
    && fix-permissions "${CONDA_DIR}"

# Ensure the notebook user OWNS its home directory (user, not just group).
# Several steps earlier in this image run as `USER root` (the wget, cmake,
# npm/hermes, and dsh install steps). HOME stays /home/jovyan even under
# USER root, so those steps drop ROOT-OWNED dotfiles/dotdirs into the home
# (e.g. .wget-hsts, .cmake, .cache, .hermes). fix-permissions only fixes
# GROUP ownership (chgrp ${NB_GID} + g+rwX) — it never fixes the owning
# USER — so the notebook user still cannot write into those dirs (the
# "jovyan can't write to ~/.hermes" symptom). This final chown runs after
# every root step in the image and re-attributes the whole home tree to
# jovyan, so the notebook user can write its own dotdirs. (Metadata-only:
# creates a tiny layer, not a copy of the data.)
USER root
RUN chown -R "${NB_UID}:${NB_GID}" "/home/${NB_USER}" && \
    chmod 750 "/home/${NB_USER}"
USER ${NB_UID}

WORKDIR "${HOME}"


FROM prod AS default

USER ${NB_USER}


FROM prod AS collab

USER ${NB_UID}

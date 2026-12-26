# Omega Seats (`omega-seats`)

**Parallel virtual displays, virtual mice, and virtual keyboards for AI computer-use agents on your real computer — zero VM, zero C/Python/Node runtime, 100% pure seeded Omega (`.om`).**

Run 2, 8, or 32 computer-use agents simultaneously driving real native applications on your host machine — sharing your real files, git checkouts, and localhost servers — **without stealing your mouse, moving your windows, hijacking your focus, or colliding with each other.**

> **New to Omega (`.om`)?** Read the [**60-Second Omega Rosetta Card**](docs/OMEGA-IN-60-SECONDS.md) — if you read C, Rust, or Python, you will be reading `src/` fluently in one minute.
>
> **Connected Repository:** Built and pinned against [`omega-mv`](https://interplane.io/drakestapleton/omega-mv) (`PIN`: commit `745c1e4e7775cee456181af754523151d10d2642`, `seed/out/omc` SHA-256 `85b84c6de85083e4d9d2368015c1ddcab3d863aada922be0e63d774dddf23134`). Zero telemetry, zero analytics, zero phone-home, strictly loopback-only (`127.0.0.1`) control plane.

---

## Why This Exists

Today, letting an AI agent drive your desktop means choosing between two bad options:

1. **Share your real desktop** — the agent steals your cursor (even with a "ghost mouse" overlay), moves windows across your screens, steals keyboard focus, and **cannot run two agents in parallel** because they fight over one mouse and one display.
2. **Spin up heavy VMs / Docker containers** — gigabytes of RAM per agent, duplicate filesystems, broken local dev servers, sluggish nested graphics, and painful credential syncing.

**`omega-seats` solves this at the display-seat layer** — giving each agent its own isolated virtual display, virtual pointer, virtual keyboard, cryptographic lease token, and live PNG screenshot pipeline directly on your host OS, compiled into a **`141 KiB` static binary (`ldd: not a dynamic executable`)**.

```text
                    +-------------------------------------------+
   Your Human Seat  | Physical Monitor + Mouse + Keyboard       |  <-- NEVER TOUCHED
   (:0 / wayland-0) | (Hard guardrail: refused with HTTP 403)   |      (zero cursor theft)
                    +-------------------------------------------+

                    +-------------------------------------------+
                    | omega-seatsd (141 KiB pure-Omega ELF)     |
                    | 127.0.0.1:18610 REST JSON + MCP JSON-RPC  |
                    | Per-seat 128-bit CSPRNG lease token auth  |
                    +------+-----------------------------+------+
                           |                             |
          +----------------+------------+   +------------+----------------+
          | Seat 0 ("alpha")            |   | Seat 1 ("beta")             |
          | WAYLAND_DISPLAY=agent-0     |   | WAYLAND_DISPLAY=agent-1     |
          |   (or DISPLAY=:90 + xauth)  |   |   (or DISPLAY=:91 + xauth)  |
          | Own virtual pointer (x,y)   |   | Own virtual pointer (x,y)   |
          | Own virtual keyboard        |   | Own virtual keyboard        |
          | Own ARGB8888 FB -> PNG      |   | Own ARGB8888 FB -> PNG      |
          +-----------------------------+   +-----------------------------+
```

---

## Three-Tier Multi-Platform Architecture (Honest Status & Boundaries)

`omega-seats` covers all three OS tiers with strict honesty about what each host windowing architecture allows without a VM:

| Tier | Target Platform | Mechanism | Production Footprint | Honest Status & Boundaries |
|---|---|---|---|---|
| **Tier 1** | **Linux (`aarch64` / `x86_64`)** *(DGX Spark, Ubuntu/Fedora/Arch workstations)* | **Headless Multi-Seat Wayland Compositor** (`WAYLAND_DISPLAY=agent-N`, `SO_PEERCRED` UID check, native `SCM_RIGHTS` `wl_shm.create_pool` + `wl_keyboard.keymap` via `recvfd`/`sendfd`, non-blocking sockets, zero root, zero `/dev/uinput`) **+** **Pure-Omega X11 Wire Client** (`Xvfb` `:90+`, per-seat CSPRNG `MIT-MAGIC-COOKIE-1`, raw `XTEST` + `GetImage` -> pure-Omega PNG) | `160 KiB` `omega-seatsd` + `31 KiB` `omega-seats` static ELF (zero `libc`, zero `libwayland`, zero `libX11`) | **EXERCISED & VERIFIED on DGX Spark AArch64** (`x86_64` static ELF cross-compiled + `gate-core` 14/14 passed under `qemu-x86_64` user-mode emulation; native x86 hardware `NOT_RUN`). Pure-Omega Wayland speaks wire-exact Wayland verified by upstream `libwayland-client.so.0` + `libxkbcommon.so.0` (`wl_shm.create_pool` `SCM_RIGHTS` `memfd` composited directly into pure-Omega PNG + `wl_keyboard.keymap` `sendfd` + file-backed `omega_seat_shm_v1`; [RFC](docs/OMC-SCM-RIGHTS-RFC.md)); real third-party Linux GUI apps (`xeyes`, `xev`, browsers, Electron) also run via the pure-Omega X11 backend (`-extension GLX`). |
| **Tier 2** | **macOS Apple Silicon (`arm64`)** | Pure-Omega `@ng a64 macho` offscreen drawer worker (`macos/omega-seats-mac.om`): `CoreGraphics` (`CGVirtualDisplay*`, `CGEventPostToPid`), `ScreenCaptureKit`, `ApplicationServices` (`AXUIElement*`), negative-X offscreen display parking | `50 KiB` arm64 Mach-O (zero C/Swift/ObjC; dynamically links Apple system frameworks via `dlopen`/`dlsym`) | **EXERCISED on Apple Silicon macOS** (`OMEGA_SEATS_MAC_CHECK_PASS`). **Honest WindowServer limit:** macOS WindowServer has **one global HID pointer & focus owner** — global `CGEventPost` still warps focus! Zero-mouse-theft native automation uses offscreen display parking + `ScreenCaptureKit` + `AXUIElement`/`CGEventPostToPid`; use `Virtualization.framework` for stubborn focus-hogging apps ([details](docs/MACOS-BOUNDARIES.md)). |
| **Tier 3** | **Native Aienux OS** | Capability-gated `SLAB` framebuffer (`W^X` `RW_NX`, 64-bit generation rotation, dirty rects) + lock-free SPSC private input ring + zero-pixel Semantic UI Tree (`aienux/*.om`) | Pure seeded OM-2 kernel-model units (zero socket/pixel serialization) | **SPECIFIED + HOST-EXERCISED** (`gate-core` passes all SLAB/Ring/UITree positive & negative controls); bare-metal Aienux kernel integration is `NOT_RUN` pending FR-8 bare-metal kernel primitives in `omega-mv`. |

---

## 30-Second Quickstart (Linux)

### 1. Build from Source with Pinned `omc`

```sh
# On an AArch64 Linux host (or offloaded to Spark via `make spark-build`):
OMC=~/canon/omega-mv/seed/out/omc sh src/build.sh

# Confirm zero C/libc/libwayland/libX11 dependencies:
ldd bin/omega-seatsd bin/omega-seats
# -> not a dynamic executable
```

*(Cross-compile static Linux `x86_64` binaries from AArch64 in one command: `ARCH_TARGET=x86linux OUT_DIR=build/x86_64 sh src/build.sh`.)*

### 2. Start the Daemon (Zero Root, Loopback Only)

```sh
./bin/omega-seatsd --port 18610 --runtime-dir /tmp/omega-seats
```

### 3. Spin Up Two Parallel Isolated Agent Seats

```sh
# Seat 0 — native headless Wayland seat (WAYLAND_DISPLAY=agent-0)
./bin/omega-seats create alpha wayland 1280 720
# -> {"seat_id":0,"name":"alpha","backend":"wayland",...,"wayland_display":"agent-0","token":"<TOK_0>"}

# Seat 1 — isolated X11 virtual display (:90) for running any real Linux GUI app (Chrome, Firefox, xeyes, VSCode)
./bin/omega-seats create beta x11 1280 720
# -> {"seat_id":1,"name":"beta","backend":"x11",...,"x11_display":":90","token":"<TOK_1>"}

# Launch a real host app on Seat 1 (sees your real files & localhost, invisible to your physical monitor!)
./bin/omega-seats launch 1 "xeyes -geometry 300x240+50+50" "<TOK_1>"

# Drive both seats in parallel — zero cross-seat interference!
./bin/omega-seats move 0 111 155 "<TOK_0>"
./bin/omega-seats move 1 640 360 "<TOK_1>"
./bin/omega-seats click 1 1 "<TOK_1>"
./bin/omega-seats type 1 "hello from isolated seat 1" "<TOK_1>"

# Capture a live RFC 2083 PNG screenshot (encoded in pure Omega, zero libpng/zlib/scrot)
./bin/omega-seats screenshot 1 /tmp/seat1.png "<TOK_1>"

# Trying to use Seat 0's token against Seat 1 is refused (HTTP 403 Forbidden)
./bin/omega-seats move 1 10 10 "<TOK_0>"
# -> {"ok":false,"error":"forbidden: invalid or cross-seat token"}

# Clean teardown (kills seat child apps, stops Xvfb / unlinks Wayland socket & framebuffer)
./bin/omega-seats destroy 0 "<TOK_0>"
./bin/omega-seats destroy 1 "<TOK_1>"
```

### 4. Built-in MCP Server for AI Agents (`POST http://127.0.0.1:18610/mcp`)

Every running `omega-seatsd` exposes a native Model Context Protocol (JSON-RPC 2.0) endpoint on `POST /mcp` (`initialize`, `tools/list`, `tools/call` for `seat_create`, `seat_list`, `seat_move`, `seat_click`, `seat_type`, `seat_pointer`, `seat_launch`, `seat_destroy`):

```sh
curl -s http://127.0.0.1:18610/mcp \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

---

## Verification Receipts (Spark + Apple Silicon macOS)

All builds and full integration tests run offloaded on DGX Spark (`make spark-test`) and Apple Silicon macOS (`make mac-test`):

```sh
make spark-test   # Pinned omc check + wrong-omc exit-69 negative control + static ELF check +
                  # gate-core (13/13) + x86_64 cross-compile + qemu-x86_64 gate-core +
                  # 2-pass bit-exact reproducibility + dual Wayland seats + upstream
                  # libwayland-client.so.0 roundtrip + malformed-packet wl_display.error +
                  # full 8-tool MCP JSON-RPC suite + 13 security/concurrency/Wayland/CLI
                  # hardening regressions + 32-seat HTTP 503 saturation/reclaim + dual
                  # X11/Xvfb + live xev keysym receipt + xeyes + QueryPointer + live PNGs +
                  # install.sh Linux scratch-prefix verification

make mac-test     # Cross-compiles macos/omega-seats-mac.om on Spark via @ng a64 macho (PIN-checked),
                  # verifies SHA-256 + ad-hoc signs arm64 Mach-O, verifies CoreGraphics/CGVirtualDisplay/
                  # SCK/AX self-ref/guardrails (positive + CHECK=0 negative) + install.sh macOS flow
```

Full verbatim receipts and SHA-256 digests are recorded under [`evidence/`](evidence/README.md).

---

## Documentation Index

- [**Omega in 60 Seconds (Rosetta Card)**](docs/OMEGA-IN-60-SECONDS.md) — Side-by-side C / Rust / Python -> Pure Omega (`.om`) guide for newcomers.
- [**3-Tier Architecture**](docs/ARCHITECTURE.md) — How Tier 1 (Linux Wayland/X11), Tier 2 (macOS), and Tier 3 (Aienux) fit together.
- [**Wire & API Protocol Reference**](docs/PROTOCOL.md) — REST, MCP JSON-RPC 2.0, Wayland wire, `omega_seat_shm_v1`, X11 `XTEST`/`GetImage`, and streaming PNG specs.
- [**macOS WindowServer Boundaries**](docs/MACOS-BOUNDARIES.md) — Honest capabilities and single-seat HID constraints on macOS.
- [**Aienux Tier-3 Native Seat Specification**](docs/AIENUX-SEAT-SPEC.md) — Normative spec for `SLAB` framebuffer, private SPSC input ring, and zero-pixel Semantic UI Tree.
- [**RFC: `SCM_RIGHTS` (`sendfd`/`recvfd`) in `omc`**](docs/OMC-SCM-RIGHTS-RFC.md) — Exact compiler addition needed for third-party `wl_shm` fd-passing on Tier 1 Wayland.

---

## Repository Layout

```text
omega-seats/
├── PIN                         # Pinned omega-mv commit & seed/out/omc SHA-256
├── Makefile                    # Offloaded Spark build/test & @ng a64 macho targets
├── install.sh                  # Zero-telemetry SHA-256-verified installer
├── src/                        # Tier 1: Pure seeded OM-2 Linux daemon + CLI
│   ├── state.om                # Global seat/client/process tables & static texts
│   ├── util.om                 # LE/BE codecs, safe MSG_NOSIGNAL I/O, JSON helpers
│   ├── png.om                  # Pure-Omega RFC 2083 streaming PNG + CRC-32 + Adler-32
│   ├── seat_core.om            # CSPRNG lease tokens, human-seat guardrails, FB canvas
│   ├── wayland_wire.om         # Exact binary Wayland wire framing & object tables
│   ├── wayland_comp.om         # Headless multi-seat Wayland server (WAYLAND_DISPLAY=agent-N)
│   ├── x11_wire.om             # Pure-Omega X11 Core + MIT-MAGIC-COOKIE-1 + XTEST + GetImage
│   ├── proc.om                 # Isolated Xvfb & host app launcher (fork/execenv + reaper)
│   ├── http_mcp.om             # Loopback 127.0.0.1 HTTP/1.1 REST + MCP JSON-RPC 2.0 router
│   ├── daemon_main.om          # `omega-seatsd` single-threaded pollfds event loop
│   ├── cli_main.om             # `omega-seats` standalone zero-dep CLI client
│   └── build.sh                # Pinned-omc deterministic build script (a64linux & x86linux)
├── macos/                      # Tier 2: Pure-Omega Apple Silicon Mach-O offscreen worker
│   ├── omega-seats-mac.om      # `target macos` + `om2` (@ng a64 macho)
│   └── build-mac.sh            # Spark @ng cross-compile + macOS ad-hoc codesign
├── aienux/                     # Tier 3: Pure-Omega Aienux native kernel-model units
│   ├── seat_slab.om            # Capability-gated W^X SLAB framebuffer + dirty rects
│   ├── seat_ring.om            # Lock-free SPSC per-seat private input ring
│   └── seat_uitree.om          # Zero-pixel Semantic UI Tree + SENSITIVE redaction
├── tests/                      # Pure-Omega verification gates + independent oracles
│   ├── gate_core.om            # 9-suite pure-Omega unit, protocol, & Tier-3 gate
│   ├── wayland_client.om       # Live pure-Omega Wayland client for dual-seat testing
│   ├── verify-spark.sh         # Full end-to-end Spark verification harness
│   └── verify_libwayland.py    # Test-only independent oracle (libwayland-client + zlib PNG)
└── evidence/                   # Verbatim Spark + macOS verification receipts & SHA-256 sums
```

Licensed under the [MIT License](LICENSE).

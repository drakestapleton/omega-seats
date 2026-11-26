# Omega Seats — Verification Evidence & Receipts

This directory preserves verbatim verification transcripts and SHA-256 hashes from live runs on **DGX Spark (Linux AArch64)** and **Apple Silicon macOS (arm64)**.

## Source & Compiler Pin

- **`omega-mv` commit:** `868d02f926344fe85a51e11566b1d86f7148403c`
- **`seed/out/omc` SHA-256:** `28fca13d44054e26f78c33d1753fd5c005d08e9144d95985c90bd75b60885072`

## Recorded Artifacts (2026-11-26)

| Receipt | Host | Command | Key Verified Claims |
|---|---|---|---|
| [`spark-verify-20261126.log`](spark-verify-20261126.log) | NVIDIA DGX Spark (`Linux 7.0.0-1019-nvidia aarch64`) | `make spark-test` (`sh tests/verify-spark.sh`) | Wrong-`omc` SHA-256 refused (exit 69); 4 static zero-dep AArch64 ELFs (`omega-seatsd` `124,768 B`, `4c5b314c...`; `omega-seats` `36,356 B`, `dbaf1e75...`); `gate-core` 9/9 PASS; Linux `x86_64` static ELF cross-compile PASS; dual parallel Wayland seats (`agent-0`, `agent-1`) verified by upstream `libwayland-client.so.0` (`r_a=2, r_b=2`) + parallel pure-Omega clients (`x=111,y=155,btn=272,key=30` vs `x=275,y=145,btn=273,key=44`); coordinate clamp + malformed Wayland packet `wl_display.error`; live pure-Omega PNGs verified pixel-exact by independent Python `zlib`/CRC-32 oracle; MCP JSON-RPC 2.0 + HTTP 403 cross-seat auth refusal; 32-seat HTTP `503` admission-control saturation + slot reclaim; dual parallel X11/Xvfb (`:90`, `:91`) with real `xeyes`, independent live `QueryPointer` `(64,128)` vs `(250,170)`, and live `GetImage` PNGs; bit-exact 2-pass build reproducibility (`cmp` exit 0) + `install.sh` Linux verification. |
| [`macos-arm64-check-20261126.log`](macos-arm64-check-20261126.log) | Apple Silicon MacBook (`arm64` macOS) | `make mac-test` (`OMEGA_SEATS_MAC_CHECK=1 ./bin/omega-seats-mac`) | Cross-compiled on Spark via `@ng a64 macho` (`50 KiB` arm64 Mach-O), ad-hoc signed; loaded `CoreGraphics`, `ApplicationServices`, `ScreenCaptureKit`, `AppKit`, `Foundation`; resolved `CGVirtualDisplay*` classes, `SCShareableContent`, `CGEventPostToPid`, `AXUIElement*`; queried `active_displays: 2`, permission preflights, offscreen drawer origin `x=-1280 y=0`, and passed cross-seat + main-display guardrails (`OMEGA_SEATS_MAC_CHECK_PASS`). |

## Honest `NOT_RUN` / Disclosed Boundaries

- **Native Linux `x86_64` execution:** `build/x86_64/{omega-seatsd,omega-seats}` were verified as valid `ELF 64-bit LSB executable, x86-64` binaries via `target x86linux`, but native x86 hardware execution is **`NOT_RUN`** on Spark (AArch64).
- **Third-party Wayland `wl_shm` fd-passing:** Pure-Omega Wayland seats pass upstream `libwayland-client.so.0` roundtrips and full input/pixel workflows via `omega_seat_shm_v1`; passing third-party `wl_shm.create_pool` fds over `SCM_RIGHTS` awaits `sendfd`/`recvfd` in `omega-mv`'s `omc` ([`docs/OMC-SCM-RIGHTS-RFC.md`](../docs/OMC-SCM-RIGHTS-RFC.md)).
- **macOS live `CGVirtualDisplay` creation & AX injection:** Verified dynamic resolution, guardrails, display listing, and permission preflights (`accessibility_trusted: NO`, `screen_capture_preflight: NO`); live virtual-display creation with granted Accessibility/Screen Recording permissions and multi-window AX interaction is **`NOT_RUN`** in this headless check run.
- **Tier 3 Aienux bare-metal kernel:** `aienux/seat_{slab,ring,uitree}.om` are **host-exercised** in `bin/gate-core`; bare-metal Aienux kernel execution is **`NOT_RUN`**.

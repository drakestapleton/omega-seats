# Omega Seats — Verification Evidence & Receipts

This directory preserves verbatim verification transcripts and SHA-256 hashes from live runs on **DGX Spark (Linux AArch64)** and **Apple Silicon macOS (arm64)**.

## Source & Compiler Pin

- **`omega-mv` commit:** `868d02f926344fe85a51e11566b1d86f7148403c`
- **`seed/out/omc` SHA-256:** `28fca13d44054e26f78c33d1753fd5c005d08e9144d95985c90bd75b60885072`

## Recorded Artifacts (2026-11-26)

| Receipt | Host | Command | Key Verified Claims |
|---|---|---|---|
| [`spark-verify-20261126.log`](spark-verify-20261126.log) | NVIDIA DGX Spark (`Linux 7.0.0-1019-nvidia aarch64`) | `make spark-test` (`sh tests/verify-spark.sh`) | Initial baseline run (`gate-core` 9/9, dual Wayland + `libwayland-client.so.0`, dual X11/Xvfb + `xeyes`, PNG oracle, 32-seat 503). |
| [`macos-arm64-check-20261126.log`](macos-arm64-check-20261126.log) | Apple Silicon MacBook (`arm64` macOS) | `make mac-test` (`OMEGA_SEATS_MAC_CHECK=1 ./bin/omega-seats-mac`) | Initial `@ng a64 macho` check run (`OMEGA_SEATS_MAC_CHECK_PASS`). |
| [`spark-verify-20261126-r2.log`](spark-verify-20261126-r2.log) | NVIDIA DGX Spark (`Linux 7.0.0-1019-nvidia aarch64`) | `make spark-test` (`sh tests/verify-spark.sh`) | Hardened review pass: wrong-`omc` SHA-256 refused (exit 69); 4 static zero-dep AArch64 ELFs (`omega-seatsd` `143,484 B`, `c9827200...`; `omega-seats` `30,736 B`, `3f6eed3b...`); `gate-core` 13/13 PASS; Linux `x86_64` static ELF cross-compile + `qemu-x86_64` emulated `gate-core` 13/13 PASS; 2-pass bit-exact reproducibility (`cmp` exit 0); startup arg guardrails (`--port 70000`, 120B `--runtime-dir` refused); dual Wayland + upstream `libwayland-client.so.0` roundtrip + full 8-tool MCP JSON-RPC suite (with `id` echo & `inputSchema`) + 13 security/concurrency/Wayland/CLI hardening regressions (`slowloris_ms=0.7`, `wedged_300B_ms=6.3`, `orphans=0`, JSON-injection 403, header CI/spoof 200, strict HTTP 405, 260-burst survival, OOB `set_title` refusal); 32-seat HTTP `503` saturation + reclaim; dual X11/Xvfb + live `xev` keysym receipt (`H`, `i`, `!`, shifted `/key` -> `A`) + `xeyes` + `QueryPointer` + live PNGs; `install.sh` Linux scratch-prefix verification. |
| [`macos-arm64-check-20261126-r2.log`](macos-arm64-check-20261126-r2.log) | Apple Silicon MacBook (`arm64` macOS) | `make mac-test` | PIN-checked Spark `@ng a64 macho` cross-compile + SHA-256 verified transfer + ad-hoc sign (`50 KiB`, `839df78b...`); `ax_self_app_ref: AVAILABLE` (`AXUIElementCreateApplication(getpid())` + `CFRelease`), `OMEGA_SEATS_MAC_CHECK=1` PASS, `OMEGA_SEATS_MAC_CHECK=0` negative control PASS, and end-to-end `install.sh --from-source` + `--verify-only` on macOS Apple Silicon PASS. |

## Honest `NOT_RUN` / Disclosed Boundaries

- **Native Linux `x86_64` hardware execution:** `build/x86_64/{omega-seatsd,omega-seats,gate-core}` were verified as valid `ELF 64-bit LSB executable, x86-64` binaries via `target x86linux` and `build/x86_64/gate-core` passed 13/13 under `qemu-x86_64` user-mode emulation; execution on native x86 hardware is **`NOT_RUN`**.
- **Third-party Wayland `wl_shm` fd-passing:** Pure-Omega Wayland seats pass upstream `libwayland-client.so.0` roundtrips and full input/pixel workflows via `omega_seat_shm_v1`; passing third-party `wl_shm.create_pool` fds over `SCM_RIGHTS` awaits `sendfd`/`recvfd` in `omega-mv`'s `omc` ([`docs/OMC-SCM-RIGHTS-RFC.md`](../docs/OMC-SCM-RIGHTS-RFC.md)).
- **macOS live `CGVirtualDisplay` creation & AX injection:** Verified dynamic resolution, guardrails, display listing, and permission preflights (`accessibility_trusted: NO`, `screen_capture_preflight: NO`); live virtual-display creation with granted Accessibility/Screen Recording permissions and multi-window AX interaction is **`NOT_RUN`** in this headless check run.
- **Tier 3 Aienux bare-metal kernel:** `aienux/seat_{slab,ring,uitree}.om` are **host-exercised** in `bin/gate-core`; bare-metal Aienux kernel execution is **`NOT_RUN`**.

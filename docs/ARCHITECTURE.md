# Omega Seats — 3-Tier Architecture

`omega-seats` isolates parallel AI computer-use agents at the **display-seat boundary** rather than the virtual-machine boundary. Every agent runs directly against the host filesystem, git checkouts, and `localhost` services, while its display output, pointer coordinates, button clicks, keyboard focus, and window tree stay strictly confined to its own leased virtual seat.

---

## Tier 1: Linux / DGX Spark Headless Multi-Seat Daemon (`src/`)

Compiled by `omega-mv/seed/out/omc` into two static zero-dependency ELF binaries:
- `omega-seatsd` (`141 KiB` AArch64 / `875 KiB` x86-64 static ELF) — single-threaded non-blocking `pollfds` event-loop daemon multiplexing the loopback control plane (`127.0.0.1`, 16-slot non-blocking HTTP connection pool with 2 s slowloris sweep) and all active per-seat Wayland listeners & non-blocking clients.
- `omega-seats` (`31 KiB` AArch64 / `189 KiB` x86-64 static ELF) — standalone zero-dep CLI client speaking HTTP/1.1 directly to `omega-seatsd`.

### Core Security & Isolation Invariants
1. **Zero root, zero `/dev/uinput`:** `omega-seatsd` never opens `/dev/uinput` or injects events into the global host kernel HID stack. All input isolation is strictly per-seat in user space over authenticated Unix domain sockets (`0600` inside a `0700` runtime dir, validated `<= 90` bytes at startup).
2. **Human-Seat Guardrails (`src/seat_core.om`):** Refuses display numbers `< 10` (`:0`..`:9`), refuses `"wayland-0"` / `"wayland-1"`, restricts seat names strictly to `[A-Za-z0-9._-]` with no leading dot and no `".."` (blocking path traversal and JSON injection with HTTP `403`), and enforces strict HTTP methods (`405 Method Not Allowed`) and exact paths (`404`).
3. **Cryptographic Per-Seat Leases:** Each seat receives a 128-bit CSPRNG hex lease token from Linux `getrandom` (`random` host word) and a monotonic `generation` counter. Every mutating or screenshot call verifies the token in constant time (`seat_verify_token`) via RFC 9110 case-insensitive, line-anchored `X-Seat-Token` header or JSON `"token"`; cross-seat tokens are refused with HTTP `403` and counted in `auth_denials`.
4. **Fixed-Slot Admission Control (`HTTP 503`):** The static seat table holds `MAX_SEATS = 32` concurrent seats. When saturated, the 33rd creation request fails cleanly with `HTTP 503 Service Unavailable` rather than overrunning memory or degrading active seats; destroying any seat immediately kills its entire `setsid` process group and reclaims its slot.
5. **SIGPIPE-Immune, Non-Blocking Transport:** Every socket write uses `sendmsg` (`MSG_NOSIGNAL`) on `SOCK_NONBLOCK | SOCK_CLOEXEC` client sockets, so an abrupt disconnect, slowloris HTTP client, or wedged Wayland client drops only its own slot without blocking or affecting `omega-seatsd` or any other seat.

### Backend 1A: Native Pure-Omega Headless Wayland Compositor (`src/wayland_wire.om`, `src/wayland_comp.om`)
- Each Wayland seat binds its own Unix socket `<runtime_dir>/agent-<seat_id>` (`mode 0600`), exposing `WAYLAND_DISPLAY=agent-<seat_id>` + `XDG_RUNTIME_DIR=<runtime_dir>`.
- Every connecting client is authenticated via Linux kernel `SO_PEERCRED` (`peercred` host word): connections from a different UID are rejected immediately.
- Implements the exact binary Wayland wire protocol (`wl_display`, `wl_registry`, `wl_compositor`, `wl_shm`, `wl_output`, `wl_seat`, `wl_pointer`, `wl_keyboard`, `wl_surface`, `xdg_wm_base`, `xdg_surface`, `xdg_toplevel`) plus the zero-`SCM_RIGHTS` file-backed `omega_seat_shm_v1` extension.
- Each seat owns a private file-backed `ARGB8888` framebuffer (`<runtime_dir>/agent-<seat_id>.fb`) with a per-seat header accent bar and live ghost-cursor overlay encoded into RFC 2083 PNG (`src/png.om`).
- **Compiler Gap Disclosure:** Because `omc` (`28fca13d...`) does not yet expose `SCM_RIGHTS` ancillary fd-passing (`sendfd`/`recvfd`), third-party Wayland clients cannot pass `wl_shm.create_pool` memory fds over the socket yet (protocol control, globals, roundtrips, and seat input work live with upstream `libwayland-client.so.0`; pixel sharing uses `omega_seat_shm_v1` for pure-Omega clients). See [`docs/OMC-SCM-RIGHTS-RFC.md`](OMC-SCM-RIGHTS-RFC.md).

### Backend 1B: Pure-Omega X11 Wire Protocol + `XTEST` + `GetImage` (`src/x11_wire.om`, `src/proc.om`)
- Enables **any existing third-party Linux GUI application today** (browsers, Electron, VSCode, `xeyes`, GTK, Qt) to run in completely isolated parallel virtual displays (`:90`, `:91`, ...) with zero `libX11`, zero `xdotool`, and zero `scrot`.
- Spawns per-seat `/usr/bin/Xvfb :<disp> -screen 0 <W>x<H>x24 -auth <xauth> -nolisten tcp -noreset -extension GLX` (disabling GLX prevents both NVIDIA libglx crashes on DGX Spark and accidental GPU contention during compute/training windows).
- Generates a per-seat 16-byte CSPRNG `MIT-MAGIC-COOKIE-1` `.Xauthority` file (`mode 0600`) and speaks the raw X11 wire protocol directly over `/tmp/.X11-unix/X<disp>`: Setup auth, `QueryExtension("XTEST")`, `GetKeyboardMapping`, `XTEST FakeInput` (pointer motion, clicks, shifted/unshifted typing), live `QueryPointer` readback, and row-by-row `GetImage` streamed straight into the pure-Omega PNG encoder!

---

## Tier 2: macOS Apple Silicon Offscreen Drawer (`macos/omega-seats-mac.om`)

Cross-compiled on DGX Spark via Omega NG (`@ng front-ir -> @ng opt -> @ng a64 macho`) into a `50 KiB` arm64 Mach-O binary and ad-hoc signed on macOS.
- Dynamically loads `CoreGraphics`, `ApplicationServices`, `ScreenCaptureKit`, `AppKit`, and `Foundation` via `libfn 0` (`dlopen`) and `libfn 1` (`dlsym`).
- Resolves `CGVirtualDisplay*` Objective-C classes, `SCShareableContent`, `CGEventPostToPid`, `AXIsProcessTrusted`, `AXUIElementCreateApplication`, and `AXUIElementPerformAction`.
- Plans isolated offscreen drawer origins (`x = -(slot + 1) * width`, `y = 0`) outside physical display bounds and enforces primary-display + cross-seat token guardrails.
- **See [`docs/MACOS-BOUNDARIES.md`](MACOS-BOUNDARIES.md)** for the full honest account of macOS WindowServer's single global HID cursor/focus limitation.

---

## Tier 3: Native Aienux Multi-Seat Primitives (`aienux/`)

On Aienux, there is no legacy X11/Wayland socket bottleneck and no single-seat WindowServer lock. `aienux/` provides executable pure-Omega reference models aligned with `omega-mv/aienux/capability/` and `aienux/allen/surface.om`:
1. **`aienux/seat_slab.om`** — Capability-gated `SLAB` framebuffer descriptor (`W^X` `RW_NX` enforcement, 64-bit generation rotation, bounds-checked dirty-rect union).
2. **`aienux/seat_ring.om`** — Lock-free SPSC per-seat private input ring (strict capability-generation check on push/pop, explicit `ARING_ERR_FULL` backpressure, zero cross-seat leakage).
3. **`aienux/seat_uitree.om`** — Zero-pixel Semantic UI Tree (topmost visible+enabled hit-testing, capability-gated action dispatch, mandatory `SENSITIVE` password/credential readback redaction).

See [`docs/AIENUX-SEAT-SPEC.md`](AIENUX-SEAT-SPEC.md) for the normative specification.

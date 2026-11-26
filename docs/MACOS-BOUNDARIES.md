# Tier 2: macOS Offscreen Drawer & Honest WindowServer Boundaries

This document states **exactly** what macOS allows — and what macOS **forbids** — when running parallel AI computer-use agents natively on Apple Silicon without a virtual machine. We do not hide WindowServer constraints behind marketing claims.

---

## 1. The Hard macOS WindowServer Constraint

Unlike Linux Wayland (where each headless compositor socket owns an independent `wl_seat`, `wl_pointer`, `wl_keyboard`, and focus graph) or Aienux (where each seat owns a private `SLAB` framebuffer and input ring), **macOS `WindowServer` enforces a single global HID seat per graphical login session**:

- There is **one global mouse cursor** and **one global frontmost/first-responder application focus** shared across all physical and virtual displays.
- Calling global `CGEventPost(kCGHIDEventTap, ...)` or `CGWarpMouseCursorPosition(...)` **WILL steal the user's physical cursor and/or shift application focus** — even when the target coordinate lies on an offscreen `CGVirtualDisplay`.
- Therefore, **`CGVirtualDisplay` + global `CGEventPost` does NOT create true parallel multi-cursor isolation on macOS.** Anyone claiming otherwise is either hiding cursor contention behind a brief warp-and-restore mutex or using a VM.

---

## 2. What DOES Work Natively on macOS Without Stealing Your Mouse or Rearranging Your Screens

`macos/omega-seats-mac.om` (`bin/omega-seats-mac`, `50 KiB` pure-Omega arm64 Mach-O compiled via `@ng a64 macho`) targets the three macOS primitives that genuinely avoid disturbing the human user:

1. **Offscreen Display Parking (`CGVirtualDisplay`)**
   - Creates virtual displays anchored in negative offscreen virtual desktop space (`x = -(seat_slot + 1) * width`, `y = 0`) so agent windows stay parked off your visible physical monitors and never rearrange your workspace.
   - `omega-seats-mac` resolves `CGVirtualDisplay`, `CGVirtualDisplayDescriptor`, `CGVirtualDisplaySettings`, and `CGVirtualDisplayMode` dynamically via `dlopen(CoreGraphics)` + `objc_getClass` + `objc_msgSend` (zero C, Swift, or Objective-C).
   - *Note:* `CGVirtualDisplay` is a private Apple CoreGraphics API whose availability depends on the running macOS version and session entitlements; `omega-seats-mac` probes it safely at runtime and reports `AVAILABLE` / `UNAVAILABLE` without crashing.

2. **Independent Offscreen Frame Capture (`ScreenCaptureKit`)**
   - Resolves `SCShareableContent` from `ScreenCaptureKit.framework` to capture per-display or per-window frames independently of window focus or occlusion (requires user-granted Screen Recording permission, probed non-intrusively via `CGPreflightScreenCaptureAccess`).

3. **Zero-Mouse-Theft Background Input (`AXUIElement` + `CGEventPostToPid`)**
   - **Accessibility Semantic Actions (`ApplicationServices.framework`):** `AXUIElementCreateApplication(pid)` + `AXUIElementPerformAction(elem, kAXPressAction)` / `AXUIElementSetAttributeValue` drives buttons, menus, and text fields in background applications **without moving the human cursor or activating the window** (requires user-granted Accessibility permission, probed via `AXIsProcessTrusted`).
   - **PID-Targeted Events (`CGEventPostToPid`):** Delivers synthetic keyboard/scroll events directly to a specific background process PID without warping the global pointer (works for apps that accept non-frontmost `CGEvent` delivery; some Chromium/Electron/game apps ignore background events until activated).

---

## 3. When You Need True Multi-Cursor GUI Isolation on macOS

For stubborn macOS GUI applications that **refuse** both `AXUIElement` actions and background `CGEventPostToPid` (e.g., canvas-only apps or apps that drop mouse events unless frontmost):

- **Option A (Recommended for Linux-compatible apps — zero VM overhead on Spark/Linux):** Run those agent seats on a Linux host (e.g. DGX Spark) over `omega-seatsd` Tier 1 (`WAYLAND_DISPLAY=agent-N` or `Xvfb`), where true N-cursor isolation works with zero VM.
- **Option B (When a macOS-only GUI app requires global HID clicks):** Isolate that stubborn app in a lightweight Apple `Virtualization.framework` guest (out of scope for `omega-seats`'s zero-VM native worker) rather than pretending `CGEventPost` is multi-seat.

---

## 4. `@ng a64 macho` Compiler & Runtime Properties (Disclosed)

`macos/omega-seats-mac.om` is compiled on Spark by Omega NG (`@ng front-ir -> @ng opt -> @ng a64 macho`) and ad-hoc signed on Apple Silicon (`codesign --force --sign -`):
- **Dynamic linkage to Apple OS frameworks:** Unlike Linux static ELF `omega-seatsd`, macOS prohibits raw stable syscalls; `omega-seats-mac` uses `@ng`'s `libfn`/`libptr`/`libcall` ABI to call `dlopen`/`dlsym` against Apple system frameworks (`CoreGraphics`, `ApplicationServices`, `ScreenCaptureKit`, `AppKit`, `Foundation`).
- **Single-threaded, fixed static globals:** `@ng a64 macho` is currently single-threaded with static globals (no dynamic runtime pools or `argcnt`/`argread`, using `dlsym("getenv")` for configuration such as `OMEGA_SEATS_MAC_CHECK=1` and `OMEGA_SEATS_MAC_MODE=drawer`).
- **Zero telemetry & zero Apple signing fees:** Ad-hoc signed locally; never contacts Apple servers or external endpoints.

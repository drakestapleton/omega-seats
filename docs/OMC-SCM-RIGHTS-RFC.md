# RFC: Adding `SCM_RIGHTS` File-Descriptor Passing (`sendfd` / `recvfd`) to `omega-mv` `seed/omc`

**Status:** `PROPOSED` (required to unlock zero-bridge third-party Wayland `wl_shm.create_pool` pixel buffers inside pure-Omega Wayland compositors such as `omega-seatsd`).

---

## 1. Current Compiler Boundary at Pin `868d02f9` (`omc` `28fca13d...`)

In `omega-mv/seed/omc/omc.om`:
- `sendmsg fd A off n flags` (keyword `222`, `fn hsendmsg`) builds a single-iovec `struct msghdr` on the stack with `msg_control = NULL` and `msg_controllen = 0` (`MSG_NOSIGNAL`), then invokes Linux syscall `211` (`sendmsg` on AArch64; `46` on x86-64).
- `recv fd A off n flags` invokes Linux syscall `207` (`recvfrom` on AArch64; `45` on x86-64) — there is no `recvmsg` host word.

As a consequence, a pure-Omega Wayland server can already handle 100% of control, registry, output, seat, pointer, keyboard, and `xdg-shell` messages (verified live against upstream `libwayland-client.so.0`), and pure-Omega clients share framebuffers via file-backed `omega_seat_shm_v1`. However, upstream GTK/Qt/Chromium/Firefox Wayland clients pass `memfd` pixel pools using Unix domain socket ancillary data (`SOL_SOCKET` / `SCM_RIGHTS`) in `wl_shm.create_pool(id, fd, size)` and expect an `SCM_RIGHTS` keymap fd in `wl_keyboard.keymap(format, fd, size)`.

---

## 2. Proposed Minimal Typed Host Words for `seed/omc/omc.om`

Following Omega's zero-pointer, explicit-slice host-word doctrine (no raw `struct msghdr` pointer exposed to user code):

1. **`sendfd sock fd A off n`** -> `long`
   - Sends `A[off .. off+n)` (`n >= 1`, slice-checked -> trap 3) alongside **one** ancillary file descriptor `fd` (`cmsg_level = SOL_SOCKET (1)`, `cmsg_type = SCM_RIGHTS (1)`, `cmsg_len = 20`, padded to 24 bytes on 64-bit Linux) via `sendmsg(..., MSG_NOSIGNAL)`.
   - Returns bytes sent (`> 0`) or `-errno`.
   - Sufficient for `wl_keyboard.keymap` (server -> client) and `wl_shm.create_pool` (client -> server).

2. **`recvfd sock A off n OUT_FD off2 4`** -> `long`
   - Calls Linux `recvmsg` (AArch64 syscall `212`, x86-64 syscall `47`) with `MSG_CMSG_CLOEXEC (0x40000000)` and a single-fd `SCM_RIGHTS` stack control buffer.
   - Writes payload bytes into `A[off .. off+n)` (slice-checked -> trap 3).
   - Writes the received `int32` fd (or `-1` if no ancillary fd accompanied the message) in little-endian into `OUT_FD[off2 .. off2+4)` (slice-checked -> trap 3).
   - Returns payload byte count (`>= 0`) or `-errno`.

---

## 3. Impact on `omega-seatsd` Once Landed

Once `sendfd` / `recvfd` land in `omega-mv` and `PIN` is bumped:
- `src/wayland_comp.om` replaces `recv` in `wl_client_read` with `recvfd`, attaches received `wl_shm.create_pool` fds to `s_shm_pool_fd`, maps client surfaces via `mapnew` / `pread`, and composites unmodified third-party GTK/Qt/Wayland apps directly into `src/png.om` — eliminating even the optional `Xvfb` dependency on Linux!
- `wl_keyboard.keymap` sends a minimal static `memfd` XKB US-QWERTY keymap via `sendfd` so `libxkbcommon` inside Chromium/Firefox/GTK decodes injected `wl_keyboard.key` scancodes out of the box.

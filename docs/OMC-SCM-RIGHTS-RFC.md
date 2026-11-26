# RFC: `SCM_RIGHTS` File-Descriptor Passing (`sendfd` / `recvfd`) in `omega-mv` `seed/omc` & `omega-seats`

**Status:** `IMPLEMENTED (HOST_VERIFIED)` — landed in `omega-mv` `seed/omc` pin `745c1e4e7775cee456181af754523151d10d2642` (`seed/out/omc` SHA-256 `85b84c6de85083e4d9d2368015c1ddcab3d863aada922be0e63d774dddf23134`) and wired end-to-end into `omega-seats` (`src/wayland_wire.om`, `src/wayland_comp.om`, `src/state.om`, `src/seat_core.om`).

---

## 1. Compiler Primitive Summary (`omega-mv` `seed/omc/omc.om`)

Following Omega's zero-pointer, explicit-slice host-word doctrine (no raw `struct msghdr` or `struct cmsghdr` pointers exposed to user code; private 112-byte stack buffers only):

1. **`sendfd sock fd A off n`** -> `long` (keyword `245`, Linux AArch64 syscall `211` `sendmsg`, Linux x86-64 syscall `46` `sendmsg`)
   - Sends `A[off .. off+n)` (`n >= 1`, slice-checked -> trap 3) alongside **one** ancillary file descriptor `fd` (`cmsg_level = SOL_SOCKET (1)`, `cmsg_type = SCM_RIGHTS (1)`, `cmsg_len = 20`, `msg_controllen = 24`) with `MSG_NOSIGNAL`.
   - Returns bytes sent (`> 0`) or `-errno`.
   - Used by `omega-seatsd` (`wlm_send_fd` -> `wl_send_keymap`) to deliver a real US-QWERTY `XKB_V1` `memfd` keymap on `wl_keyboard.keymap(format=1, fd, size)`.

2. **`recvfd sock A off n OUT_FD off2 n2`** -> `long` (keyword `246`, Linux AArch64 syscall `212` `recvmsg`, Linux x86-64 syscall `47` `recvmsg`)
   - Calls Linux `recvmsg` with `MSG_CMSG_CLOEXEC (0x40000000)` and a single-fd `SCM_RIGHTS` stack control buffer.
   - Writes payload bytes into `A[off .. off+n)` (slice-checked -> trap 3).
   - Writes the received `int32` fd (or `-1` / `0xffffffff` if no ancillary fd accompanied the message) little-endian into `OUT_FD[off2 .. off2+4)` (`n2 >= 4`, slice-checked -> trap 3).
   - Returns payload byte count (`>= 0`) or `-errno`.
   - Used by `omega-seatsd` (`wl_client_read`) to receive `memfd` pixel pools on `wl_shm.create_pool(id, fd, size)`.

---

## 2. Implemented Compositor Wiring in `omega-seats`

- **`src/wayland_wire.om` (`wlm_send_fd`)**: flushes a Wayland event together with one `SCM_RIGHTS` file descriptor via `sendfd` (non-blocking `EAGAIN` safe, falling back to `sendmsg` for any partial tail bytes).
- **`src/wayland_comp.om` (`wl_client_read`, `wl_handle_shm_create_pool`, `wl_handle_pool_create_buf`, `wl_handle_pool_resize`, `wl_handle_pool_destroy`, `wl_handle_buf_destroy`, `wl_handle_surf_attach`, `wl_composite_attached`, `wl_send_keymap`)**:
  - Receives `wl_shm.create_pool(id, fd, size)` over `recvfd`, validates non-missing fd, `0 < size <= 64 MiB`, and `fseek(fd, 0, SEEK_END) >= size` (fail-closed: closes fd, emits `wl_display.error`, drops offending client).
  - Tracks `wl_shm_pool` refcounts across `wl_buffer` objects so pools destroyed early remain alive while referenced by buffers and all fds close cleanly on buffer destroy or client disconnect (zero fd leaks).
  - Validates `wl_shm_pool.create_buffer` format (`ARGB8888=0` / `XRGB8888=1`), bounds (`width/height <= 8192`, `stride >= width*4`, `offset + height*stride <= pool_size`) fail-closed.
  - Composites attached `wl_buffer` pixel rows directly into the seat ARGB8888 framebuffer (`s_fb_fd`) on `wl_surface.commit` (streamed natively into `src/png.om`) and emits `wl_buffer.release()`.
  - Sends a real 1,983-byte NUL-terminated US-QWERTY `XKB_V1` keymap `memfd` on `wl_seat.get_keyboard` via `sendfd`.

---

## 3. Verification (`HOST_VERIFIED` on DGX Spark AArch64 + `EXERCISED_EMULATED` `qemu-x86_64`)

- **Upstream `libwayland-client.so.0` + `libxkbcommon.so.0` live oracle (`tests/verify_libwayland.py shm` + `tests/verify-spark.sh` Step `6c2`)**:
  - Real `libwayland-client.so.0` allocates a `320x200` ARGB8888 `memfd` filled with RGB `(17, 180, 245)`, passes it via `wl_shm.create_pool` (`SCM_RIGHTS`), creates a `wl_buffer`, attaches/damages/commits on `wl_surface`, receives `wl_buffer.release`, and `omega-seats screenshot` produces a valid RFC 2083 PNG verified bit-exact at pixel `(10, 24) == (17, 180, 245)`.
  - Real `libwayland-client.so.0` receives `wl_keyboard.keymap(format=1, fd, size=1983)` via `sendfd` and real upstream `libxkbcommon.so.0` parses the keymap with zero errors and decodes `a=0x61`, `z=0x7a`.
  - All 3 fail-closed negative controls caught (`missing_fd -> WL_SHM_ERROR_INVALID_FD(2)`, `truncated_pool -> err 2`, `oob_buffer -> WL_SHM_ERROR_INVALID_STRIDE(1)`) while the daemon remains healthy.
- **Pure-Omega `gate-core` (14/14)** passes both natively on DGX Spark AArch64 (`HOST_VERIFIED`) and cross-compiled to `x86_64` under `qemu-x86_64` (`EXERCISED_EMULATED`; native x86-64 hardware `NOT_RUN`).

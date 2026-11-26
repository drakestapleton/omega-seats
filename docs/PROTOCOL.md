# Omega Seats — Wire & API Protocol Reference

All control endpoints bind strictly to loopback **`127.0.0.1`** (default port `18610`).

---

## 1. HTTP/1.1 REST API (`src/http_mcp.om`)

### Authorization
- `POST /v1/seats/create` returns a one-time secret 32-char hex `"token"` (128-bit CSPRNG).
- `GET /v1/seats` intentionally omits `"token"` so observers cannot hijack leased seats.
- Every per-seat route `/v1/seats/<id>/*` enforces strict HTTP method matching (`405 Method Not Allowed` on wrong verb, `404` on unknown route) and requires the matching seat token via either:
  - HTTP header `X-Seat-Token: <32-hex-token>` (RFC 9110 case-insensitive, line-anchored, recommended), or
  - JSON body field `"token": "<32-hex-token>"`.
- Missing, malformed, or cross-seat tokens return **`HTTP 403 Forbidden`**.
- Oversized requests (`> 8100` bytes) return **`HTTP 413 Payload Too Large`**; idle/slowloris HTTP clients are swept after 2 s without stalling active connections.

### Endpoints

| Method & Path | Auth | Request JSON | Response |
|---|---|---|---|
| `GET /v1/health` | none | — | `{"ok":true,"service":"omega-seatsd","version":"0.1.0","pure_omega":true,"active_seats":N,"auth_denials":N,"guard_blocks":N,"runtime_dir":"..."}` |
| `GET /v1/seats` | none | — | `{"ok":true,"seats":[ ... ]}` (tokens redacted) |
| `POST /v1/seats/create` | none | `{"name":"alpha","backend":"wayland"\|"x11","width":1280,"height":720}` | `200` Seat object **with `"token"`**, `403` guardrail refusal (`wayland-0`/`../`), `503` table full (`32` active seats) |
| `GET /v1/seats/<id>/pointer` | Seat token | — | Live Seat JSON (`x11` executes live `QueryPointer` over Unix socket) |
| `POST /v1/seats/<id>/move` | Seat token | `{"x":111,"y":155}` | Clamped to `[0, width-1] x [0, height-1]`, injects `wl_pointer.motion+frame` or `XTEST MotionNotify` |
| `POST /v1/seats/<id>/click` | Seat token | `{"button":1\|2\|3}` or `"left"\|"middle"\|"right"` | Injects press + release (`BTN_LEFT=272`, `BTN_RIGHT=273`, `BTN_MIDDLE=274` on Wayland; `1/2/3` on X11) |
| `POST /v1/seats/<id>/type` | Seat token | `{"text":"hello"}` | Translates ASCII to evdev scancodes (Wayland) or live `GetKeyboardMapping` keycodes + Shift (X11) |
| `POST /v1/seats/<id>/key` | Seat token | `{"keycode":28,"shift":0\|1}` | Injects raw key press + release |
| `GET /v1/seats/<id>/screenshot.png` | Seat token | — | `200 image/png` streamed RFC 2083 8-bit RGB PNG with exact `Content-Length` |
| `POST /v1/seats/<id>/launch` | Seat token | `{"cmd":"xeyes"}` | Spawns host app with isolated `WAYLAND_DISPLAY` / `DISPLAY` + `XAUTHORITY` + `OMEGA_SEAT_ID`; returns `{"ok":true,"pid":...}` |
| `POST /v1/seats/<id>/destroy` | Seat token | `{}` | Kills seat child processes (`SIGTERM` -> `SIGKILL`), closes Xvfb / Wayland socket & unlinks framebuffer |

---

## 2. MCP JSON-RPC 2.0 Endpoint (`POST /mcp`)

Supports standard Model Context Protocol JSON-RPC 2.0 requests (echoing the caller's exact `"id"` and parsing nested `params`/`arguments` with a depth-aware, string-escape-aware JSON object scanner):
- `{"jsonrpc":"2.0","id":1,"method":"initialize"}`
- `{"jsonrpc":"2.0","id":2,"method":"tools/list"}` — advertises all 8 tools with full JSON Schema `inputSchema`: `seat_create`, `seat_list`, `seat_pointer`, `seat_move`, `seat_click`, `seat_type`, `seat_launch`, `seat_destroy`.
- `{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"<tool>","arguments":{...}}}`
  - All 8 advertised tools execute end-to-end and return JSON-escaped structured tool output inside `result.content[0].text`.
  - Enforces identical per-seat lease token authorization (`arguments.token` or `X-Seat-Token` header; `HTTP 403` + JSON-RPC `-32001` on wrong/cross-seat token), guardrail refusal (`HTTP 403` + `-32002`), and 32-seat admission limit (`HTTP 503` + `-32003`).

---

## 3. Native Pure-Omega Wayland Wire Protocol (`src/wayland_wire.om`, `src/wayland_comp.om`)

- Transport: `AF_UNIX`, `SOCK_STREAM` at `<runtime_dir>/agent-<seat_id>` (`mode 0600`), verified with `SO_PEERCRED` (`peer.uid == daemon.euid`).
- Framing: 8-byte little-endian header `[u32 object_id, u32 (msg_bytes << 16) | opcode]`. Malformed lengths (`< 8`, `> 4096`, or unaligned) emit `wl_display.error(oid, 1, "protocol error")` and disconnect the offending client cleanly.
- Advertised `wl_registry` globals:
  1. `wl_compositor` v4 (`create_surface`, `create_region`)
  2. `wl_shm` v1 (`ARGB8888`, `XRGB8888`)
  3. `wl_output` v2 (`geometry`, `mode` at seat `W x H @ 60 Hz`, `scale=1`, `done`)
  4. `wl_seat` v5 (`capabilities = POINTER | KEYBOARD (3)`, `name = "agent-<id>"`, `get_pointer`, `get_keyboard`)
  5. `xdg_wm_base` v2 (`get_xdg_surface`, `xdg_surface.get_toplevel`, `xdg_toplevel.set_title`, `configure`)
  6. `omega_seat_shm_v1` v1 (zero-`SCM_RIGHTS` file-backed SHM extension):
     - Event `0` `fb_info(path: string, width: u32, height: u32, stride: u32, format: u32)` — sends the seat's `0600` file-backed `ARGB8888` framebuffer path.
     - Request `0` `commit_rect(x: u32, y: u32, w: u32, h: u32)` — signals updated pixels in the shared framebuffer.

---

## 4. Pure-Omega X11 Wire Protocol (`src/x11_wire.om`)

- Auth: Per-seat 16-byte `getrandom` cookie written in binary `FamilyWild (0xffff)` `.Xauthority` format (`0600`), passed to `Xvfb -auth <file> -nolisten tcp -noreset -extension GLX`.
- Client Setup: 48-byte little-endian (`'l'`, v11.0, `"MIT-MAGIC-COOKIE-1"`, 16-byte cookie) over `/tmp/.X11-unix/X<disp>`.
- Extensions & Core Ops:
  - `QueryExtension("XTEST")` (op `98`) -> dynamic `xtest_major`.
  - `GetKeyboardMapping` (op `101`) -> live ASCII + special-key -> `(keycode, shift)` table.
  - `XTEST FakeInput` (`xtest_major`, minor `2`, 36 bytes) -> `KeyPress (2)`, `KeyRelease (3)`, `ButtonPress (4)`, `ButtonRelease (5)`, `MotionNotify (6)`.
  - `QueryPointer` (op `38`) -> live `(root_x, root_y, mask)` from Xvfb.
  - `GetImage` (op `73`, `ZPixmap=2`) -> row-by-row `BGRX` readback streamed into `src/png.om`.

---

## 5. Pure-Omega Streaming PNG Format (`src/png.om`)

Produces strictly RFC 2083 + RFC 1950 compliant 8-bit RGB (`color_type=2`) PNG files using stored DEFLATE blocks:
- 8-byte PNG signature (`89 50 4E 47 0D 0A 1A 0A`)
- `IHDR` (13 bytes, big-endian `width`, `height`, depth `8`, RGB `2`, deflate `0`, filter `0`, interlace `0`) + IEEE 802.3 CRC-32 (`0xedb88320`)
- Initial 2-byte `IDAT` containing the RFC 1950 zlib header (`0x78 0x01`)
- `height` streaming `IDAT` chunks, each wrapping one scanline (`0x00` filter byte + `width * 3` RGB bytes) in a stored DEFLATE block (`BFINAL=0/1`, `LEN`, `~LEN`), accumulating running Adler-32 (`mod 65521`) and appending the 4-byte big-endian Adler-32 checksum to the final `IDAT`
- `IEND` (`00 00 00 00 49 45 4E 44 AE 42 60 82`)
- Exact pre-computed byte length: `59 + height * (18 + width * 3) + 4` bytes, enabling zero-RAM-buffering HTTP `Content-Length` streaming at any resolution.

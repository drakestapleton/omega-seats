#!/usr/bin/env python3
"""Independent verification oracle (TEST-ONLY; never on the production path).

1. Connects upstream Linux libwayland-client.so.0 simultaneously to TWO live
   pure-Omega omega-seatsd Wayland display sockets (WAYLAND_DISPLAY=agent-0
   and WAYLAND_DISPLAY=agent-1) and verifies wl_display_roundtrip() succeeds
   on both with zero protocol errors!
2. Independently parses and verifies PNG files produced by omega-seats's
   pure-Omega RFC 2083 PNG encoder (signature, IHDR dimensions, IEEE CRC-32
   on every chunk, RFC 1950 zlib.decompress of concatenated IDAT chunks, and
   exact pixel RGB checks).
"""

import ctypes
import json
import os
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zlib


def _http_raw(port: int, raw: bytes) -> bytes:
    s = socket.create_connection(("127.0.0.1", port), timeout=5)
    s.sendall(raw)
    out = []
    while True:
        chunk = s.recv(4096)
        if not chunk:
            break
        out.append(chunk)
    s.close()
    return b"".join(out)


def _http_req(port: int, method: str, path: str, data=None, headers=None):
    r = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=data,
        headers=headers or {},
        method=method,
    )
    try:
        with urllib.request.urlopen(r, timeout=5) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def verify_hardening(port: int, rtdir: str, cli_bin: str) -> None:
    """Comprehensive regression suite covering MCP 8/8 tools, JSON/header/route security,
    Wayland protocol edge cases, wedged-client non-deadlock, slowloris non-blocking,
    CLI error-path safety, and process-group orphan cleanup."""
    # 1. MCP initialize + tools/list (JSON-RPC id echo + inputSchema) + ALL 8 tools/call
    st, b = _http_req(port, "POST", "/mcp", b'{"jsonrpc":"2.0","id":42,"method":"initialize"}')
    if st != 200 or json.loads(b).get("id") != 42:
        raise RuntimeError(f"mcp initialize failed: {st} {b}")
    st, b = _http_req(port, "POST", "/mcp", b'{"jsonrpc":"2.0","id":43,"method":"tools/list"}')
    jl = json.loads(b)
    tools = jl.get("result", {}).get("tools", [])
    if st != 200 or jl.get("id") != 43 or len(tools) != 8 or not all("inputSchema" in t for t in tools):
        raise RuntimeError(f"mcp tools/list invalid: {st} {b}")

    st, b = _http_req(
        port,
        "POST",
        "/mcp",
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 44,
                "method": "tools/call",
                "params": {
                    "name": "seat_create",
                    "arguments": {"name": "mcp-alpha", "backend": "wayland", "width": 240, "height": 160},
                },
            }
        ).encode(),
    )
    mc = json.loads(json.loads(b)["result"]["content"][0]["text"])
    if st != 200 or mc.get("name") != "mcp-alpha" or len(mc.get("token", "")) != 32:
        raise RuntimeError(f"mcp seat_create failed: {st} {b}")
    msid, mtok = mc["seat_id"], mc["token"]

    st, b = _http_req(
        port,
        "POST",
        "/mcp",
        b'{"jsonrpc":"2.0","id":45,"method":"tools/call","params":{"name":"seat_list","arguments":{}}}',
    )
    ml = json.loads(json.loads(b)["result"]["content"][0]["text"])
    if not ml.get("ok") or not any(s["seat_id"] == msid and "token" not in s for s in ml.get("seats", [])):
        raise RuntimeError(f"mcp seat_list failed: {ml}")

    st, b = _http_req(
        port,
        "POST",
        "/mcp",
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 46,
                "method": "tools/call",
                "params": {"name": "seat_move", "arguments": {"seat_id": msid, "x": 999, "y": 888, "token": mtok}},
            }
        ).encode(),
    )
    mm = json.loads(json.loads(b)["result"]["content"][0]["text"])
    if mm["pointer"]["x"] != 239 or mm["pointer"]["y"] != 159:
        raise RuntimeError(f"mcp seat_move clamp failed: {mm}")

    st, b = _http_req(
        port,
        "POST",
        "/mcp",
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 47,
                "method": "tools/call",
                "params": {"name": "seat_pointer", "arguments": {"seat_id": msid, "token": mtok}},
            }
        ).encode(),
    )
    if st != 200 or json.loads(json.loads(b)["result"]["content"][0]["text"])["pointer"]["x"] != 239:
        raise RuntimeError(f"mcp seat_pointer failed: {st} {b}")

    st, b = _http_req(
        port,
        "POST",
        "/mcp",
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 48,
                "method": "tools/call",
                "params": {"name": "seat_click", "arguments": {"seat_id": msid, "button": "right", "token": mtok}},
            }
        ).encode(),
    )
    if st != 200:
        raise RuntimeError(f"mcp seat_click failed: {st} {b}")

    st, b = _http_req(
        port,
        "POST",
        "/mcp",
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 49,
                "method": "tools/call",
                "params": {"name": "seat_type", "arguments": {"seat_id": msid, "text": ":/?!", "token": mtok}},
            }
        ).encode(),
    )
    if st != 200:
        raise RuntimeError(f"mcp seat_type failed: {st} {b}")

    st, b = _http_req(
        port,
        "POST",
        "/mcp",
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 50,
                "method": "tools/call",
                "params": {"name": "seat_launch", "arguments": {"seat_id": msid, "cmd": "true", "token": mtok}},
            }
        ).encode(),
    )
    if st != 200 or json.loads(json.loads(b)["result"]["content"][0]["text"]).get("pid", 0) <= 0:
        raise RuntimeError(f"mcp seat_launch failed: {st} {b}")

    # Cross-seat/wrong-token refusal via MCP
    st, _ = _http_req(
        port,
        "POST",
        "/mcp",
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 51,
                "method": "tools/call",
                "params": {"name": "seat_move", "arguments": {"seat_id": msid, "x": 1, "y": 2, "token": "0" * 32}},
            }
        ).encode(),
    )
    if st != 403:
        raise RuntimeError(f"expected HTTP 403 on bad MCP token, got {st}")

    # 2. JSON injection refusal, header CI/spoof, strict HTTP methods (405) & exact routes (404)
    st, _ = _http_req(
        port,
        "POST",
        "/v1/seats/create",
        b'{"name":"evil\\",\\"pwned\\":true","backend":"wayland","width":128,"height":128}',
    )
    if st != 403:
        raise RuntimeError(f"expected 403 on JSON-injection seat name, got {st}")
    if _http_req(port, "POST", "/v1/seats/create", b'{"name":".","backend":"wayland"}')[0] != 403:
        raise RuntimeError("expected 403 on dot seat name")
    if not _http_raw(
        port,
        f"GET /v1/seats/{msid}/pointer HTTP/1.1\r\nHost: 127.0.0.1\r\nX-SEAT-TOKEN: {mtok}\r\nConnection: close\r\n\r\n".encode(),
    ).startswith(b"HTTP/1.1 200 OK"):
        raise RuntimeError("case-insensitive X-SEAT-TOKEN failed")
    if not _http_raw(
        port,
        f"GET /v1/seats/{msid}/pointer HTTP/1.1\r\nHost: 127.0.0.1\r\nEvil-X-Seat-Token: bad\r\nX-Seat-Token: {mtok}\r\nConnection: close\r\n\r\n".encode(),
    ).startswith(b"HTTP/1.1 200 OK"):
        raise RuntimeError("spoofed prefix header broke auth")
    if _http_req(port, "GET", "/v1/seats/notanumber")[0] != 404:
        raise RuntimeError("expected 404 on /v1/seats/notanumber")
    if _http_req(port, "GET", f"/v1/seats/{msid}/destroy", headers={"X-Seat-Token": mtok})[0] != 405:
        raise RuntimeError("expected 405 on GET /destroy")

    # 3. Wayland enter order (surface->ptr->kbd), punctuation+shift, malformed set_title OOB, 260-burst, wedged client
    ws = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    ws.settimeout(0.5)
    ws.connect(f"{rtdir}/agent-{msid}")

    def wpack_str(s: str) -> bytes:
        b = s.encode() + b"\x00"
        return struct.pack("<I", len(b)) + b + (b"\x00" * ((4 - (len(b) % 4)) % 4))

    def mk(oid: int, op: int, payload: bytes = b"") -> bytes:
        return struct.pack("<II", oid, ((8 + len(payload)) << 16) | op) + payload

    ws.sendall(
        mk(1, 1, struct.pack("<I", 2))
        + mk(2, 0, struct.pack("<I", 1) + wpack_str("wl_compositor") + struct.pack("<II", 4, 3))
        + mk(2, 0, struct.pack("<I", 4) + wpack_str("wl_seat") + struct.pack("<II", 5, 4))
        + mk(2, 0, struct.pack("<I", 5) + wpack_str("xdg_wm_base") + struct.pack("<II", 2, 8))
        + mk(3, 0, struct.pack("<I", 5))
        + mk(4, 0, struct.pack("<I", 6))
        + mk(4, 1, struct.pack("<I", 7))
        + mk(8, 2, struct.pack("<II", 9, 5))
        + mk(9, 1, struct.pack("<I", 10))
    )
    time.sleep(0.15)
    # Linux AF_UNIX SOCK_STREAM splits recv() at SCM_RIGHTS cmsg boundaries (wl_keyboard.keymap fd)
    rx = b""
    ws.settimeout(0.05)
    while True:
        try:
            chunk = ws.recv(8192)
            if not chunk:
                break
            rx += chunk
        except socket.timeout:
            break
    ws.settimeout(0.5)
    pos = 0
    ptr_enter = kbd_enter = kbd_keymap = False
    while pos + 8 <= len(rx):
        oid, hdr = struct.unpack("<II", rx[pos : pos + 8])
        if oid == 6 and (hdr & 0xFFFF) == 0:
            ptr_enter = True
        if oid == 7 and (hdr & 0xFFFF) == 0:
            kbd_keymap = True
        if oid == 7 and (hdr & 0xFFFF) == 1:
            kbd_enter = True
        pos += hdr >> 16
    if not (ptr_enter and kbd_enter and kbd_keymap):
        raise RuntimeError(f"wl_maybe_enter failed: ptr={ptr_enter} kbd={kbd_enter} keymap={kbd_keymap}")

    _http_req(port, "POST", f"/v1/seats/{msid}/type", b'{"text":":/?!"}', {"X-Seat-Token": mtok})
    time.sleep(0.15)
    rx2 = ws.recv(8192)
    pos, keys_seen, shifts = 0, [], 0
    while pos + 8 <= len(rx2):
        oid, hdr = struct.unpack("<II", rx2[pos : pos + 8])
        op, sz = hdr & 0xFFFF, hdr >> 16
        if oid == 7 and op == 3 and sz >= 24:
            _, _, kc, st_k = struct.unpack("<IIII", rx2[pos + 8 : pos + 24])
            if st_k == 1:
                keys_seen.append(kc)
        if oid == 7 and op == 4 and sz >= 28:
            _, dep, _, _, _ = struct.unpack("<IIIII", rx2[pos + 8 : pos + 28])
            if dep == 1:
                shifts += 1
        pos += sz
    if keys_seen != [39, 53, 53, 2] or shifts != 3:
        raise RuntimeError(f"Wayland punctuation failed: keys={keys_seen} shifts={shifts}")

    ws.sendall(mk(10, 2, struct.pack("<I", 24)) + mk(99, 0, b"SECRET_OOB_LEAK!"))
    time.sleep(0.15)
    if json.loads(_http_req(port, "GET", f"/v1/seats/{msid}/pointer", headers={"X-Seat-Token": mtok})[1])["title"] != "":
        raise RuntimeError("malformed set_title leaked OOB data")

    ws.sendall(mk(5, 6) * 260)
    time.sleep(0.15)
    if json.loads(_http_req(port, "GET", f"/v1/seats/{msid}/pointer", headers={"X-Seat-Token": mtok})[1])["frames"] < 260:
        raise RuntimeError("260-message Wayland burst failed")

    # 4. Slowloris non-blocking concurrency check
    slow = socket.create_connection(("127.0.0.1", port), timeout=5)
    slow.sendall(b"GET /v1/health")

    def trickle():
        for _ in range(8):
            time.sleep(0.06)
            try:
                slow.sendall(b" ")
            except Exception:
                break
        slow.close()

    th = threading.Thread(target=trickle)
    th.start()
    time.sleep(0.04)
    t0 = time.monotonic()
    st_h, _ = _http_req(port, "GET", "/v1/health")
    lat_ms = (time.monotonic() - t0) * 1000.0
    th.join()
    if st_h != 200 or lat_ms >= 100.0:
        raise RuntimeError(f"slowloris blocked health check: st={st_h} lat_ms={lat_ms:.1f}")

    # 5. CLI safety: bad-token screenshot leaves path absent; click "right" -> BTN_RIGHT(273); 300-byte arg with wedged client
    bad_png = f"/tmp/omega-bad-shot-{os.getpid()}.png"
    if os.path.exists(bad_png):
        os.unlink(bad_png)
    r_bad = subprocess.run([cli_bin, "--port", str(port), "screenshot", str(msid), bad_png, "0" * 32], capture_output=True, text=True)
    if r_bad.returncode != 2 or os.path.exists(bad_png):
        raise RuntimeError(f"CLI bad-token screenshot corrupted file: rc={r_bad.returncode}")

    while True:
        try:
            ws.recv(4096)
        except Exception:
            break
    r_clk = subprocess.run([cli_bin, "--port", str(port), "click", str(msid), "right", mtok], capture_output=True, text=True)
    time.sleep(0.1)
    rx3 = ws.recv(4096)
    pos, btns = 0, []
    while pos + 8 <= len(rx3):
        oid, hdr = struct.unpack("<II", rx3[pos : pos + 8])
        if oid == 6 and (hdr & 0xFFFF) == 3 and (hdr >> 16) >= 24:
            _, _, btn, st_b = struct.unpack("<IIII", rx3[pos + 8 : pos + 24])
            if st_b == 1:
                btns.append(btn)
        pos += hdr >> 16
    if r_clk.returncode != 0 or btns != [273]:
        raise RuntimeError(f"CLI click right failed: rc={r_clk.returncode} btns={btns}")

    t_w0 = time.monotonic()
    r_big = subprocess.run([cli_bin, "--port", str(port), "type", str(msid), "A" * 300, mtok], capture_output=True, text=True)
    t_wms = (time.monotonic() - t_w0) * 1000.0
    if r_big.returncode != 0 or t_wms >= 500.0:
        raise RuntimeError(f"wedged client deadlock or CLI >256 fail: rc={r_big.returncode} ms={t_wms:.1f}")
    ws.close()

    # 6. Process-group grandchild cleanup on MCP seat_destroy
    tag = f"omega_pg_{os.getpid()}"
    _http_req(
        port,
        "POST",
        f"/v1/seats/{msid}/launch",
        json.dumps({"cmd": f'sh -c "sleep 25 # {tag}"'}).encode(),
        {"X-Seat-Token": mtok},
    )
    time.sleep(0.2)
    st, b = _http_req(
        port,
        "POST",
        "/mcp",
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 52,
                "method": "tools/call",
                "params": {"name": "seat_destroy", "arguments": {"seat_id": msid, "token": mtok}},
            }
        ).encode(),
    )
    if st != 200 or not json.loads(json.loads(b)["result"]["content"][0]["text"]).get("ok"):
        raise RuntimeError(f"mcp seat_destroy failed: {st} {b}")
    time.sleep(0.2)
    pg = subprocess.run(["pgrep", "-af", tag], capture_output=True, text=True).stdout.strip()
    if pg:
        raise RuntimeError(f"orphan grandchild survived seat_destroy: {pg}")

    print(
        f"PASS oracle_hardening_all_13_checks mcp_tools=8 slowloris_ms={lat_ms:.1f} wedged_300B_ms={t_wms:.1f} orphans=0"
    )


def verify_wayland_malformed(sock_path: str) -> None:
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(2.0)
    s.connect(sock_path)
    # Malformed Wayland packet: object_id=1, size=3 (< 8 and unaligned), opcode=0
    s.sendall(struct.pack("<II", 1, (3 << 16) | 0))
    resp = s.recv(256)
    s.close()
    if len(resp) < 16:
        raise RuntimeError(f"expected wl_display.error event, got {len(resp)} bytes")
    oid, size_op, err_obj, err_code = struct.unpack("<IIII", resp[:16])
    if oid != 1 or (size_op & 0xFFFF) != 0:
        raise RuntimeError(f"unexpected reply header: oid={oid} op={size_op & 0xffff}")
    print(f"PASS oracle_wayland_malformed_emits_wl_display_error err_obj={err_obj} err_code={err_code}")


def verify_admission_503(port: int) -> None:
    base = f"http://127.0.0.1:{port}"
    created = []
    try:
        for i in range(32):
            req = urllib.request.Request(
                f"{base}/v1/seats/create",
                data=f'{{"name":"cap-{i}","backend":"wayland","width":64,"height":64}}'.encode(),
                method="POST",
            )
            body = urllib.request.urlopen(req).read().decode()
            sid = int(body.split('"seat_id":')[1].split(",")[0])
            tok = body.split('"token":"')[1].split('"')[0]
            created.append((sid, tok))

        # 33rd seat MUST be refused with HTTP 503 Service Unavailable
        req33 = urllib.request.Request(
            f"{base}/v1/seats/create",
            data=b'{"name":"cap-overflow","backend":"wayland","width":64,"height":64}',
            method="POST",
        )
        got_503 = False
        try:
            urllib.request.urlopen(req33)
        except urllib.error.HTTPError as e:
            if e.code == 503 and b"503" in e.read():
                got_503 = True
        if not got_503:
            raise RuntimeError("expected HTTP 503 on 33rd seat creation")

        # Destroy 1 seat and confirm slot reclamation succeeds immediately
        sid0, tok0 = created.pop(0)
        dreq = urllib.request.Request(
            f"{base}/v1/seats/{sid0}/destroy",
            data=b"{}",
            headers={"X-Seat-Token": tok0},
            method="POST",
        )
        urllib.request.urlopen(dreq).read()

        req_reclaim = urllib.request.Request(
            f"{base}/v1/seats/create",
            data=b'{"name":"cap-reclaim","backend":"wayland","width":64,"height":64}',
            method="POST",
        )
        body_r = urllib.request.urlopen(req_reclaim).read().decode()
        sid_r = int(body_r.split('"seat_id":')[1].split(",")[0])
        tok_r = body_r.split('"token":"')[1].split('"')[0]
        created.append((sid_r, tok_r))
        print(f"PASS oracle_admission_503_and_reclaim slots=32 reclaimed_seat_id={sid_r}")
    finally:
        for sid, tok in created:
            try:
                dreq = urllib.request.Request(
                    f"{base}/v1/seats/{sid}/destroy",
                    data=b"{}",
                    headers={"X-Seat-Token": tok},
                    method="POST",
                )
                urllib.request.urlopen(dreq).read()
            except Exception:
                pass


def verify_libwayland(runtime_dir: str, seat_a: str, seat_b: str) -> None:
    os.environ["XDG_RUNTIME_DIR"] = runtime_dir
    wl = ctypes.CDLL("libwayland-client.so.0")
    wl.wl_display_connect.argtypes = [ctypes.c_char_p]
    wl.wl_display_connect.restype = ctypes.c_void_p
    wl.wl_display_roundtrip.argtypes = [ctypes.c_void_p]
    wl.wl_display_roundtrip.restype = ctypes.c_int
    wl.wl_display_get_error.argtypes = [ctypes.c_void_p]
    wl.wl_display_get_error.restype = ctypes.c_int
    wl.wl_display_disconnect.argtypes = [ctypes.c_void_p]
    wl.wl_display_disconnect.restype = None

    d_a = wl.wl_display_connect(seat_a.encode("ascii"))
    d_b = wl.wl_display_connect(seat_b.encode("ascii"))
    if not d_a or not d_b:
        raise RuntimeError(f"libwayland-client failed to connect: d_a={d_a} d_b={d_b}")

    r_a = wl.wl_display_roundtrip(d_a)
    r_b = wl.wl_display_roundtrip(d_b)
    e_a = wl.wl_display_get_error(d_a)
    e_b = wl.wl_display_get_error(d_b)

    wl.wl_display_disconnect(d_a)
    wl.wl_display_disconnect(d_b)

    if r_a < 0 or r_b < 0 or e_a != 0 or e_b != 0:
        raise RuntimeError(f"roundtrip failed: r_a={r_a} e_a={e_a} r_b={r_b} e_b={e_b}")
    print(f"PASS oracle_libwayland_dual_roundtrip seat_a={seat_a} seat_b={seat_b} r_a={r_a} r_b={r_b}")


class _WlArg(ctypes.Union):
    _fields_ = [
        ("i", ctypes.c_int32),
        ("u", ctypes.c_uint32),
        ("f", ctypes.c_int32),
        ("s", ctypes.c_char_p),
        ("o", ctypes.c_void_p),
        ("n", ctypes.c_uint32),
        ("a", ctypes.c_void_p),
        ("h", ctypes.c_int32),
    ]


def _send_raw_shm_negative_controls(sock_path: str) -> None:
    """Three fail-closed negative controls against wl_shm / wl_shm_pool:
    1. wl_shm.create_pool WITHOUT an SCM_RIGHTS fd -> wl_display.error(code=2)
    2. wl_shm.create_pool with oversized/truncated size (> actual memfd size) -> wl_display.error
    3. wl_shm_pool.create_buffer with out-of-bounds dimensions (256x256 in 4 KiB pool) -> wl_display.error
    """
    def wpack_str(s: str) -> bytes:
        b = s.encode() + b"\x00"
        return struct.pack("<I", len(b)) + b + (b"\x00" * ((4 - (len(b) % 4)) % 4))

    def mk(oid: int, op: int, payload: bytes = b"") -> bytes:
        return struct.pack("<II", oid, ((8 + len(payload)) << 16) | op) + payload

    def expect_wl_error(resp: bytes, label: str) -> int:
        pos = 0
        while pos + 8 <= len(resp):
            oid, hdr = struct.unpack("<II", resp[pos : pos + 8])
            sz, op = hdr >> 16, hdr & 0xFFFF
            if oid == 1 and op == 0 and sz >= 16:
                _, code = struct.unpack("<II", resp[pos + 8 : pos + 16])
                return code
            if sz < 8:
                break
            pos += sz
        raise RuntimeError(f"{label}: expected wl_display.error event, got {resp!r}")

    bind_shm = (
        mk(1, 1, struct.pack("<I", 2))
        + mk(2, 0, struct.pack("<I", 2) + wpack_str("wl_shm") + struct.pack("<II", 1, 3))
    )

    # Control 1: wl_shm.create_pool with NO ancillary fd attached
    s1 = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s1.settimeout(2.0)
    s1.connect(sock_path)
    s1.sendall(bind_shm + mk(3, 0, struct.pack("<II", 4, 4096)))
    time.sleep(0.1)
    c1 = expect_wl_error(s1.recv(4096), "neg_missing_fd")
    s1.close()
    if c1 != 2:
        raise RuntimeError(f"neg_missing_fd: expected WL_SHM_ERROR_INVALID_FD (2), got {c1}")

    # Control 2: wl_shm.create_pool claiming 1 MiB on a 64-byte memfd (truncated/oversized)
    s2 = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s2.settimeout(2.0)
    s2.connect(sock_path)
    mfd2 = os.memfd_create("neg_trunc")
    os.ftruncate(mfd2, 64)
    try:
        s2.sendall(bind_shm)
        time.sleep(0.05)
        _ = s2.recv(4096)
        s2.sendmsg(
            [mk(3, 0, struct.pack("<II", 4, 1048576))],
            [(socket.SOL_SOCKET, socket.SCM_RIGHTS, struct.pack("<i", mfd2))],
        )
        time.sleep(0.1)
        c2 = expect_wl_error(s2.recv(4096), "neg_truncated_pool")
    finally:
        os.close(mfd2)
        s2.close()

    # Control 3: valid 4 KiB pool, then create_buffer with 256x256 (262 KiB > 4 KiB)
    s3 = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s3.settimeout(2.0)
    s3.connect(sock_path)
    mfd3 = os.memfd_create("neg_oob")
    os.ftruncate(mfd3, 4096)
    try:
        s3.sendall(bind_shm)
        time.sleep(0.05)
        _ = s3.recv(4096)
        s3.sendmsg(
            [mk(3, 0, struct.pack("<II", 4, 4096))],
            [(socket.SOL_SOCKET, socket.SCM_RIGHTS, struct.pack("<i", mfd3))],
        )
        time.sleep(0.05)
        s3.sendall(mk(4, 0, struct.pack("<IIIIII", 5, 0, 256, 256, 1024, 0)))
        time.sleep(0.1)
        c3 = expect_wl_error(s3.recv(4096), "neg_oob_buffer")
    finally:
        os.close(mfd3)
        s3.close()
    if c3 != 1:
        raise RuntimeError(f"neg_oob_buffer: expected WL_SHM_ERROR_INVALID_STRIDE (1), got {c3}")

    print(f"PASS oracle_wl_shm_negative_controls missing_fd=err{c1} truncated_pool=err{c2} oob_buffer=err{c3}")


def verify_libwayland_shm(runtime_dir: str, seat_display: str, w: int, h: int, rgb: tuple) -> None:
    """Real upstream libwayland-client.so.0 end-to-end SCM_RIGHTS test:
    1. Connects via libwayland-client.so.0, binds wl_compositor, wl_shm, wl_seat.
    2. Calls wl_seat.get_keyboard -> receives wl_keyboard.keymap(format=1, fd, size) via omega-seatsd sendfd,
       reads keymap bytes from fd, and verifies parse + evdev keycodes ('a', 'z') via real libxkbcommon.so.0!
    3. Allocates a real Linux memfd filled with ARGB8888 pixel color `rgb`, passes it via real
       libwayland-client wl_shm.create_pool (SCM_RIGHTS) -> wl_shm_pool.create_buffer ->
       wl_surface.attach -> wl_surface.damage -> wl_surface.commit, and verifies wl_buffer.release!
    4. Runs 3 fail-closed negative controls (missing fd, truncated pool, OOB buffer dimensions).
    """
    os.environ["XDG_RUNTIME_DIR"] = runtime_dir
    wl = ctypes.CDLL("libwayland-client.so.0")
    wl.wl_display_connect.argtypes = [ctypes.c_char_p]
    wl.wl_display_connect.restype = ctypes.c_void_p
    wl.wl_display_roundtrip.argtypes = [ctypes.c_void_p]
    wl.wl_display_roundtrip.restype = ctypes.c_int
    wl.wl_display_get_error.argtypes = [ctypes.c_void_p]
    wl.wl_display_get_error.restype = ctypes.c_int
    wl.wl_display_disconnect.argtypes = [ctypes.c_void_p]
    wl.wl_display_disconnect.restype = None
    wl.wl_proxy_marshal_array_constructor.argtypes = [
        ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_WlArg), ctypes.c_void_p
    ]
    wl.wl_proxy_marshal_array_constructor.restype = ctypes.c_void_p
    wl.wl_proxy_marshal_array_constructor_versioned.argtypes = [
        ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_WlArg), ctypes.c_void_p, ctypes.c_uint32
    ]
    wl.wl_proxy_marshal_array_constructor_versioned.restype = ctypes.c_void_p
    wl.wl_proxy_marshal_array.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_WlArg)]
    wl.wl_proxy_marshal_array.restype = None
    wl.wl_proxy_add_listener.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    wl.wl_proxy_add_listener.restype = ctypes.c_int
    wl.wl_proxy_destroy.argtypes = [ctypes.c_void_p]
    wl.wl_proxy_destroy.restype = None

    iface_reg = ctypes.c_void_p.in_dll(wl, "wl_registry_interface")
    iface_comp = ctypes.c_void_p.in_dll(wl, "wl_compositor_interface")
    iface_shm = ctypes.c_void_p.in_dll(wl, "wl_shm_interface")
    iface_pool = ctypes.c_void_p.in_dll(wl, "wl_shm_pool_interface")
    iface_buf = ctypes.c_void_p.in_dll(wl, "wl_buffer_interface")
    iface_surf = ctypes.c_void_p.in_dll(wl, "wl_surface_interface")
    iface_seat = ctypes.c_void_p.in_dll(wl, "wl_seat_interface")
    iface_kbd = ctypes.c_void_p.in_dll(wl, "wl_keyboard_interface")

    dpy = wl.wl_display_connect(seat_display.encode("ascii"))
    if not dpy:
        raise RuntimeError(f"wl_display_connect({seat_display}) failed")

    bound = {"comp": None, "shm": None, "seat": None}
    state = {"keymap_fmt": -1, "keymap_bytes": b"", "buf_released": False}

    # wl_registry listener
    GLOBAL_CB = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_uint32)
    REMOVE_CB = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32)

    def _bind(reg, name, iface_name, iface_ptr, ver):
        args = (_WlArg * 4)()
        args[0].u = name
        args[1].s = iface_name
        args[2].u = ver
        args[3].n = 0
        return wl.wl_proxy_marshal_array_constructor_versioned(reg, 0, args, ctypes.byref(iface_ptr), ver)

    def on_global(_data, reg, name, iface_b, ver):
        if iface_b == b"wl_compositor":
            bound["comp"] = _bind(reg, name, b"wl_compositor", iface_comp, min(ver, 4))
        elif iface_b == b"wl_shm":
            bound["shm"] = _bind(reg, name, b"wl_shm", iface_shm, 1)
        elif iface_b == b"wl_seat":
            bound["seat"] = _bind(reg, name, b"wl_seat", iface_seat, min(ver, 5))

    def on_remove(_data, _reg, _name):
        pass

    reg_cb0, reg_cb1 = GLOBAL_CB(on_global), REMOVE_CB(on_remove)
    reg_listener = (ctypes.c_void_p * 2)(ctypes.cast(reg_cb0, ctypes.c_void_p), ctypes.cast(reg_cb1, ctypes.c_void_p))

    a1 = (_WlArg * 1)()
    a1[0].n = 0
    reg = wl.wl_proxy_marshal_array_constructor(dpy, 1, a1, ctypes.byref(iface_reg))
    wl.wl_proxy_add_listener(reg, reg_listener, None)
    if wl.wl_display_roundtrip(dpy) < 0:
        raise RuntimeError("roundtrip 1 failed")
    if not (bound["comp"] and bound["shm"] and bound["seat"]):
        raise RuntimeError(f"missing globals: {bound}")

    # Keyboard listener -> captures wl_keyboard.keymap(format, fd, size) sent via omega-seatsd sendfd!
    KEYMAP_CB = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int32, ctypes.c_uint32)
    ENTER_CB = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p)
    LEAVE_CB = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p)
    KEY_CB = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32)
    MODS_CB = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32)
    REP_CB = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int32, ctypes.c_int32)

    def on_keymap(_data, _kbd, fmt, fd, size):
        state["keymap_fmt"] = fmt
        try:
            state["keymap_bytes"] = os.pread(fd, size, 0)
        finally:
            os.close(fd)

    kcb = [
        KEYMAP_CB(on_keymap),
        ENTER_CB(lambda *a: None),
        LEAVE_CB(lambda *a: None),
        KEY_CB(lambda *a: None),
        MODS_CB(lambda *a: None),
        REP_CB(lambda *a: None),
    ]
    kbd_listener = (ctypes.c_void_p * 6)(*[ctypes.cast(f, ctypes.c_void_p) for f in kcb])
    kbd = wl.wl_proxy_marshal_array_constructor(bound["seat"], 1, a1, ctypes.byref(iface_kbd))
    wl.wl_proxy_add_listener(kbd, kbd_listener, None)

    # Create surface
    surf = wl.wl_proxy_marshal_array_constructor(bound["comp"], 0, a1, ctypes.byref(iface_surf))

    # Create real memfd filled with ARGB8888 (little-endian [B, G, R, A])
    stride = w * 4
    pool_size = stride * h
    mfd = os.memfd_create("libwayland_shm_test")
    r_v, g_v, b_v = rgb
    px = bytes([b_v, g_v, r_v, 255])
    os.pwrite(mfd, px * (w * h), 0)

    # wl_shm.create_pool(id, fd, size) -> sends mfd over kernel SCM_RIGHTS!
    apool = (_WlArg * 3)()
    apool[0].n = 0
    apool[1].h = mfd
    apool[2].i = pool_size
    pool = wl.wl_proxy_marshal_array_constructor(bound["shm"], 0, apool, ctypes.byref(iface_pool))
    os.close(mfd)

    # wl_shm_pool.create_buffer(id, offset=0, width=w, height=h, stride=stride, format=0 ARGB8888)
    abuf = (_WlArg * 6)()
    abuf[0].n = 0
    abuf[1].i = 0
    abuf[2].i = w
    abuf[3].i = h
    abuf[4].i = stride
    abuf[5].u = 0
    buf = wl.wl_proxy_marshal_array_constructor(pool, 0, abuf, ctypes.byref(iface_buf))

    REL_CB = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p)

    def on_release(_data, _buf):
        state["buf_released"] = True

    rel_cb = REL_CB(on_release)
    buf_listener = (ctypes.c_void_p * 1)(ctypes.cast(rel_cb, ctypes.c_void_p))
    wl.wl_proxy_add_listener(buf, buf_listener, None)

    # wl_surface.attach(buf, 0, 0), damage(0, 0, w, h), commit()
    aatt = (_WlArg * 3)()
    aatt[0].o = buf
    aatt[1].i = 0
    aatt[2].i = 0
    wl.wl_proxy_marshal_array(surf, 1, aatt)

    admg = (_WlArg * 4)()
    admg[0].i = 0
    admg[1].i = 0
    admg[2].i = w
    admg[3].i = h
    wl.wl_proxy_marshal_array(surf, 2, admg)
    wl.wl_proxy_marshal_array(surf, 6, None)

    if wl.wl_display_roundtrip(dpy) < 0 or wl.wl_display_get_error(dpy) != 0:
        raise RuntimeError(f"libwayland shm commit roundtrip failed: err={wl.wl_display_get_error(dpy)}")

    # Destroy buffer & pool cleanly before disconnect
    wl.wl_proxy_marshal_array(buf, 0, None)
    wl.wl_proxy_marshal_array(pool, 1, None)
    wl.wl_display_roundtrip(dpy)
    wl.wl_proxy_destroy(buf)
    wl.wl_proxy_destroy(pool)
    wl.wl_proxy_destroy(surf)
    wl.wl_proxy_destroy(kbd)
    wl.wl_proxy_destroy(bound["seat"])
    wl.wl_proxy_destroy(bound["shm"])
    wl.wl_proxy_destroy(bound["comp"])
    wl.wl_proxy_destroy(reg)
    wl.wl_display_disconnect(dpy)

    if not state["buf_released"]:
        raise RuntimeError("wl_buffer.release was NOT received after wl_surface.commit!")
    if state["keymap_fmt"] != 1 or not state["keymap_bytes"].endswith(b"\x00"):
        raise RuntimeError(f"wl_keyboard.keymap invalid: fmt={state['keymap_fmt']} len={len(state['keymap_bytes'])}")

    # Independently parse received XKB keymap fd with real upstream libxkbcommon.so.0!
    xkb = ctypes.CDLL("libxkbcommon.so.0")
    xkb.xkb_context_new.argtypes = [ctypes.c_int]
    xkb.xkb_context_new.restype = ctypes.c_void_p
    xkb.xkb_keymap_new_from_string.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_int]
    xkb.xkb_keymap_new_from_string.restype = ctypes.c_void_p
    xkb.xkb_state_new.argtypes = [ctypes.c_void_p]
    xkb.xkb_state_new.restype = ctypes.c_void_p
    xkb.xkb_state_key_get_one_sym.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    xkb.xkb_state_key_get_one_sym.restype = ctypes.c_uint32
    xkb.xkb_state_unref.argtypes = [ctypes.c_void_p]
    xkb.xkb_keymap_unref.argtypes = [ctypes.c_void_p]
    xkb.xkb_context_unref.argtypes = [ctypes.c_void_p]
    ctx = xkb.xkb_context_new(0)
    kmap = xkb.xkb_keymap_new_from_string(ctx, state["keymap_bytes"], 1, 0)
    if not kmap:
        raise RuntimeError("libxkbcommon failed to parse wl_keyboard.keymap received via sendfd!")
    kst = xkb.xkb_state_new(kmap)
    sym_a = xkb.xkb_state_key_get_one_sym(kst, 38)
    sym_z = xkb.xkb_state_key_get_one_sym(kst, 52)
    xkb.xkb_state_unref(kst)
    xkb.xkb_keymap_unref(kmap)
    xkb.xkb_context_unref(ctx)
    if sym_a != 0x61 or sym_z != 0x7A:
        raise RuntimeError(f"libxkbcommon keymap lookup mismatch: sym_a={sym_a:#x} sym_z={sym_z:#x}")

    print(
        f"PASS oracle_libwayland_scm_rights_shm_and_xkb seat={seat_display} dims={w}x{h} rgb={rgb} "
        f"buf_released=1 keymap_bytes={len(state['keymap_bytes'])} libxkbcommon_a={sym_a:#x} libxkbcommon_z={sym_z:#x}"
    )

    # Now execute the 3 fail-closed negative controls against the same live socket!
    _send_raw_shm_negative_controls(f"{runtime_dir}/{seat_display}")


def verify_png(path: str, exp_w: int, exp_h: int, sample_y: int = -1, exp_rgb=None) -> None:
    data = open(path, "rb").read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise RuntimeError(f"{path}: invalid PNG signature")
    pos = 8
    idat_parts = []
    saw_ihdr = False
    saw_iend = False
    w = h = 0
    while pos < len(data):
        clen, ctype = struct.unpack(">I4s", data[pos : pos + 8])
        cdata = data[pos + 8 : pos + 8 + clen]
        (ccrc,) = struct.unpack(">I", data[pos + 8 + clen : pos + 12 + clen])
        calc_crc = zlib.crc32(ctype + cdata) & 0xFFFFFFFF
        if ccrc != calc_crc:
            raise RuntimeError(f"{path}: CRC mismatch in {ctype!r}: got={ccrc:#x} calc={calc_crc:#x}")
        if ctype == b"IHDR":
            w, h, depth, ctype_b, comp, flt, interl = struct.unpack(">IIBBBBB", cdata)
            if (w, h, depth, ctype_b) != (exp_w, exp_h, 8, 2):
                raise RuntimeError(f"{path}: unexpected IHDR {(w, h, depth, ctype_b)}")
            saw_ihdr = True
        elif ctype == b"IDAT":
            idat_parts.append(cdata)
        elif ctype == b"IEND":
            saw_iend = True
        pos += 12 + clen

    if not (saw_ihdr and saw_iend and idat_parts):
        raise RuntimeError(f"{path}: missing IHDR/IDAT/IEND")

    raw = zlib.decompress(b"".join(idat_parts))
    row_stride = 1 + w * 3
    if len(raw) != h * row_stride:
        raise RuntimeError(f"{path}: decompressed len {len(raw)} != {h * row_stride}")

    if sample_y >= 0 and exp_rgb is not None:
        # Sample pixel at x=10, y=sample_y (away from cursor crosshair)
        off = sample_y * row_stride + 1 + 10 * 3
        got = (raw[off], raw[off + 1], raw[off + 2])
        if got != tuple(exp_rgb):
            raise RuntimeError(f"{path}: pixel (10,{sample_y}) got={got} expected={tuple(exp_rgb)}")
    print(f"PASS oracle_png_valid path={path} dims={w}x{h} bytes={len(data)}")


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "wayland":
        verify_libwayland(sys.argv[2], sys.argv[3], sys.argv[4])
    elif mode == "shm":
        rgb = tuple(int(x) for x in sys.argv[6].split(","))
        verify_libwayland_shm(sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5]), rgb)
    elif mode == "malformed":
        verify_wayland_malformed(sys.argv[2])
    elif mode == "admission503":
        verify_admission_503(int(sys.argv[2]))
    elif mode == "hardening":
        verify_hardening(int(sys.argv[2]), sys.argv[3], sys.argv[4])
    elif mode == "png":
        exp_rgb = [int(x) for x in sys.argv[6].split(",")] if len(sys.argv) > 6 else None
        sample_y = int(sys.argv[5]) if len(sys.argv) > 5 else -1
        verify_png(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), sample_y, exp_rgb)
    else:
        raise SystemExit(f"unknown mode: {mode}")

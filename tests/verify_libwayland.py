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
import os
import socket
import struct
import sys
import urllib.error
import urllib.request
import zlib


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
    elif mode == "malformed":
        verify_wayland_malformed(sys.argv[2])
    elif mode == "admission503":
        verify_admission_503(int(sys.argv[2]))
    elif mode == "png":
        exp_rgb = [int(x) for x in sys.argv[6].split(",")] if len(sys.argv) > 6 else None
        sample_y = int(sys.argv[5]) if len(sys.argv) > 5 else -1
        verify_png(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), sample_y, exp_rgb)
    else:
        raise SystemExit(f"unknown mode: {mode}")

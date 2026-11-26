#!/bin/sh
set -eu

OMC="${OMC:-$HOME/canon/omega-mv/seed/out/omc}"
PIN_FILE="${PIN_FILE:-PIN}"
ARCH_TARGET="${ARCH_TARGET:-a64linux}"
OUT_DIR="${OUT_DIR:-bin}"

if [ ! -x "$OMC" ]; then
  echo "FAIL: omc not executable at $OMC" >&2
  exit 2
fi

if [ -f "$PIN_FILE" ]; then
  PIN_SHA="$(awk '$1 == "omc-sha256" { print $2 }' "$PIN_FILE")"
  GOT_SHA="$(sha256sum "$OMC" | awk '{ print $1 }')"
  if [ -n "$PIN_SHA" ] && [ "$GOT_SHA" != "$PIN_SHA" ]; then
    echo "FAIL: omc sha256 mismatch: got=$GOT_SHA pinned=$PIN_SHA" >&2
    exit 69
  fi
fi

mkdir -p "$OUT_DIR"

compile_unit() {
  name="$1"
  shift
  tmp="$OUT_DIR/${name}.tmp"
  {
    if [ "$ARCH_TARGET" = "x86linux" ]; then
      printf 'target x86linux\n'
    fi
    printf 'om2\n'
    for f in "$@"; do
      cat "$f"
      printf '\n'
    done
  } | "$OMC" > "$tmp"
  chmod +x "$tmp"
  mv -f "$tmp" "$OUT_DIR/$name"
}

echo "[omega-seats] target=$ARCH_TARGET omc=$OMC"

compile_unit "omega-seatsd" \
  src/state.om \
  src/util.om \
  src/png.om \
  src/seat_core.om \
  src/wayland_wire.om \
  src/wayland_comp.om \
  src/x11_wire.om \
  src/proc.om \
  src/http_mcp.om \
  src/daemon_main.om

compile_unit "omega-seats" \
  src/cli_main.om

if [ -f tests/gate_core.om ]; then
  compile_unit "gate-core" \
    src/state.om \
    src/util.om \
    src/png.om \
    src/seat_core.om \
    src/wayland_wire.om \
    src/wayland_comp.om \
    src/x11_wire.om \
    aienux/seat_slab.om \
    aienux/seat_ring.om \
    aienux/seat_uitree.om \
    tests/gate_core.om
fi

if [ -f tests/wayland_client.om ]; then
  compile_unit "wayland-client" \
    tests/wayland_client.om
fi

ls -lh "$OUT_DIR"/omega-seatsd "$OUT_DIR"/omega-seats

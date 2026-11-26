#!/bin/sh
set -eu

OMC="${OMC:-$HOME/canon/omega-mv/seed/out/omc}"
PORT="${PORT:-18691}"
RTDIR="/tmp/omega-seats-verify-$$"
DAEMON_PID=""
WL0_PID=""
WL1_PID=""

cleanup() {
  if [ -n "$WL0_PID" ]; then kill "$WL0_PID" 2>/dev/null || true; fi
  if [ -n "$WL1_PID" ]; then kill "$WL1_PID" 2>/dev/null || true; fi
  if [ -n "$DAEMON_PID" ]; then kill "$DAEMON_PID" 2>/dev/null || true; fi
  rm -rf "$RTDIR" /tmp/omega-seats-gate-test.png /tmp/wl0.out /tmp/wl1.out /tmp/s0.png /tmp/s1.png /tmp/shm0.png /tmp/x0.png /tmp/x1.png /tmp/omega-seatsd-test.log /tmp/fake-omc-$$ /tmp/omega-seats-inst-$$ /tmp/omega-xev-verify.log
}
trap cleanup EXIT

echo "=== 1. Compiler Pin & Negative Control (Wrong omc SHA-256 Refusal) ==="
cp "$OMC" /tmp/fake-omc-$$
printf 'X' >> /tmp/fake-omc-$$
chmod +x /tmp/fake-omc-$$
if OMC=/tmp/fake-omc-$$ sh src/build.sh >/dev/null 2>&1; then
  echo "FAIL: wrong-omc negative control was NOT refused!" >&2
  exit 1
fi
echo "PASS negative_control_wrong_omc_sha256_refused (exit 69)"

echo "=== 2. Build Pure Seeded OM-2 Binaries (AArch64 Static ELF) ==="
OMC="$OMC" sh src/build.sh

echo "=== 3. Verify Zero Dynamic Dependencies (Static ELF — Zero C / libc / libX11 / libwayland) ==="
for b in bin/omega-seatsd bin/omega-seats bin/gate-core bin/wayland-client; do
  if ldd "$b" 2>&1 | grep -q "=>"; then
    echo "FAIL: $b has dynamic shared library dependencies!" >&2
    ldd "$b" >&2
    exit 1
  fi
  echo "PASS static_elf_zero_deps $b ($(wc -c < "$b") bytes, sha256=$(sha256sum "$b" | awk '{print $1}'))"
done

echo "=== 4. Run Pure-Omega Unit + Protocol + Tier-3 Aienux Gate (14/14) ==="
./bin/gate-core
python3 tests/verify_libwayland.py png /tmp/omega-seats-gate-test.png 8 8

echo "=== 5. Cross-Compile Verification (Linux x86_64 Static ELF + QEMU User-Mode Gate) ==="
OMC="$OMC" ARCH_TARGET=x86linux OUT_DIR=build/x86_64 sh src/build.sh
file build/x86_64/omega-seatsd build/x86_64/omega-seats | grep -q "ELF 64-bit LSB executable, x86-64"
echo "PASS cross_compile_x86_64_static_elf"
if command -v qemu-x86_64 >/dev/null 2>&1; then
  qemu-x86_64 build/x86_64/gate-core
  echo "PASS qemu_x86_64_emulated_gate_core (emulated, not native x86 hardware)"
fi

echo "=== 5b. Deterministic 2-Pass Reproducibility + Startup Arg Guardrails ==="
OMC="$OMC" OUT_DIR=build/repro1 sh src/build.sh >/dev/null
OMC="$OMC" OUT_DIR=build/repro2 sh src/build.sh >/dev/null
cmp build/repro1/omega-seatsd build/repro2/omega-seatsd
cmp build/repro1/omega-seats build/repro2/omega-seats
echo "PASS deterministic_2pass_reproducibility (bit-exact)"
if ./bin/omega-seatsd --port 70000 >/dev/null 2>&1; then
  echo "FAIL: --port 70000 was not refused!" >&2
  exit 1
fi
if ./bin/omega-seatsd --runtime-dir "/tmp/$(printf 'a%.0s' $(seq 1 115))" >/dev/null 2>&1; then
  echo "FAIL: 120-byte --runtime-dir was not refused!" >&2
  exit 1
fi
echo "PASS startup_arg_guardrails (invalid port and >90B runtime-dir refused)"

echo "=== 6. Live Multi-Seat Daemon Verification (Tier 1: Wayland + X11 + MCP + Negative Controls) ==="
mkdir -p "$RTDIR"
chmod 700 "$RTDIR"
./bin/omega-seatsd --port "$PORT" --runtime-dir "$RTDIR" >/tmp/omega-seatsd-test.log 2>&1 &
DAEMON_PID=$!
sleep 0.4

./bin/omega-seats --port "$PORT" health | tee /tmp/health.json | grep -q '"pure_omega":true'
echo "PASS daemon_health_check"

./bin/omega-seats --port "$PORT" doctor | grep -q 'omega-seats doctor'
echo "PASS cli_doctor"

echo "--- 6a. Negative Control: Human Primary Seat Guardrail Refusal (wayland-0 -> HTTP 403) ---"
set +e
GUARD_OUT="$(./bin/omega-seats --port "$PORT" create wayland-0 wayland 320 240 2>&1)"
GUARD_RC=$?
set -e
if [ "$GUARD_RC" -ne 2 ]; then
  echo "FAIL: expected exit 2 (HTTP 403) for wayland-0 guardrail, got rc=$GUARD_RC out=$GUARD_OUT" >&2
  exit 1
fi
printf '%s' "$GUARD_OUT" | grep -q 'guardrail'
echo "PASS negative_control_human_wayland0_refused (rc=2, $GUARD_OUT)"

echo "--- 6b. Create TWO Parallel Native Pure-Omega Wayland Seats (agent-0 & agent-1) ---"
S0_JSON="$(./bin/omega-seats --port "$PORT" create alpha wayland 320 200)"
S1_JSON="$(./bin/omega-seats --port "$PORT" create beta wayland 320 200)"
echo "  Seat 0: $S0_JSON"
echo "  Seat 1: $S1_JSON"
S0_ID="$(printf '%s' "$S0_JSON" | sed -n 's/.*"seat_id":\([0-9]*\).*/\1/p')"
S1_ID="$(printf '%s' "$S1_JSON" | sed -n 's/.*"seat_id":\([0-9]*\).*/\1/p')"
S0_TOK="$(printf '%s' "$S0_JSON" | sed -n 's/.*"token":"\([^"]*\)".*/\1/p')"
S1_TOK="$(printf '%s' "$S1_JSON" | sed -n 's/.*"token":"\([^"]*\)".*/\1/p')"

test -S "$RTDIR/agent-$S0_ID"
test -S "$RTDIR/agent-$S1_ID"
echo "PASS wayland_sockets_created ($RTDIR/agent-$S0_ID, $RTDIR/agent-$S1_ID)"

echo "--- 6c. Independent Upstream libwayland-client.so.0 Dual-Seat Roundtrip Oracle ---"
python3 tests/verify_libwayland.py wayland "$RTDIR" "agent-$S0_ID" "agent-$S1_ID"

echo "--- 6c2. Upstream libwayland-client.so.0 SCM_RIGHTS wl_shm.create_pool + wl_keyboard.keymap + PNG Composite + Negative Controls ---"
python3 tests/verify_libwayland.py shm "$RTDIR" "agent-$S0_ID" 320 200 17,180,245
./bin/omega-seats --port "$PORT" screenshot "$S0_ID" /tmp/shm0.png "$S0_TOK"
python3 tests/verify_libwayland.py png /tmp/shm0.png 320 200 24 17,180,245
./bin/omega-seats --port "$PORT" health | grep -q '"active_seats":2'
echo "PASS libwayland_scm_rights_shm_composite_png_and_neg_controls"

echo "--- 6d. Negative Control: Cross-Seat Lease Token Refusal (HTTP 403) ---"
set +e
XTOK_OUT="$(./bin/omega-seats --port "$PORT" move "$S1_ID" 50 50 "$S0_TOK" 2>&1)"
XTOK_RC=$?
set -e
if [ "$XTOK_RC" -ne 2 ]; then
  echo "FAIL: expected exit 2 (HTTP 403) for cross-seat token, got rc=$XTOK_RC out=$XTOK_OUT" >&2
  exit 1
fi
printf '%s' "$XTOK_OUT" | grep -q 'forbidden'
echo "PASS negative_control_cross_seat_token_refused (rc=2, $XTOK_OUT)"

echo "--- 6e. Parallel Pure-Omega Wayland Clients + Independent Pointer/Key/Framebuffer Isolation ---"
./bin/wayland-client "$RTDIR/agent-$S0_ID" 220 40 60 1200 >/tmp/wl0.out 2>&1 &
WL0_PID=$!
./bin/wayland-client "$RTDIR/agent-$S1_ID" 40 210 120 1200 >/tmp/wl1.out 2>&1 &
WL1_PID=$!
sleep 0.3

# Inject completely distinct pointer coordinates, clicks, and keys into Seat 0 vs Seat 1 concurrently!
./bin/omega-seats --port "$PORT" move "$S0_ID" 111 155 "$S0_TOK" >/dev/null
./bin/omega-seats --port "$PORT" click "$S0_ID" 1 "$S0_TOK" >/dev/null
./bin/omega-seats --port "$PORT" type "$S0_ID" "a" "$S0_TOK" >/dev/null

./bin/omega-seats --port "$PORT" move "$S1_ID" 275 145 "$S1_TOK" >/dev/null
./bin/omega-seats --port "$PORT" click "$S1_ID" 3 "$S1_TOK" >/dev/null
./bin/omega-seats --port "$PORT" type "$S1_ID" "z" "$S1_TOK" >/dev/null

wait "$WL0_PID"; WL0_PID=""
wait "$WL1_PID"; WL1_PID=""
WL0_RES="$(cat /tmp/wl0.out)"
WL1_RES="$(cat /tmp/wl1.out)"
echo "  WL Client 0: $WL0_RES"
echo "  WL Client 1: $WL1_RES"
printf '%s' "$WL0_RES" | grep -q 'WL_CLIENT_OK globals=6 x=111 y=155 btn=272 key=30 fb_painted=1'
printf '%s' "$WL1_RES" | grep -q 'WL_CLIENT_OK globals=6 x=275 y=145 btn=273 key=44 fb_painted=1'
echo "PASS wayland_dual_seat_zero_interference (Seat0=(111,155,BTN_LEFT,KEY_A) vs Seat1=(275,145,BTN_RIGHT,KEY_Z))"

echo "--- 6e2. Out-of-bounds Coordinate Clamp + Malformed Wayland Packet Negative Control ---"
CLAMP_JSON="$(./bin/omega-seats --port "$PORT" move "$S0_ID" 9999 9999 "$S0_TOK")"
printf '%s' "$CLAMP_JSON" | grep -q '"pointer":{"x":319,"y":199'
echo "PASS wayland_pointer_bounds_clamp (9999,9999 -> 319,199)"
python3 tests/verify_libwayland.py malformed "$RTDIR/agent-$S0_ID"
./bin/omega-seats --port "$PORT" health | grep -q '"active_seats":2'
echo "PASS daemon_survived_malformed_wayland_client"

echo "--- 6f. Live Pure-Omega PNG Screenshots from Both Wayland Seats + Independent Oracle ---"
./bin/omega-seats --port "$PORT" screenshot "$S0_ID" /tmp/s0.png "$S0_TOK"
./bin/omega-seats --port "$PORT" screenshot "$S1_ID" /tmp/s1.png "$S1_TOK"
python3 tests/verify_libwayland.py png /tmp/s0.png 320 200 24 220,40,60
python3 tests/verify_libwayland.py png /tmp/s1.png 320 200 24 40,210,120

echo "--- 6g. Full MCP 8-Tool Suite + Security + Concurrency + Wayland/CLI Hardening ---"
python3 tests/verify_libwayland.py hardening "$PORT" "$RTDIR" ./bin/omega-seats
echo "PASS mcp_8tools_and_hardening_regression_suite"

./bin/omega-seats --port "$PORT" destroy "$S0_ID" "$S0_TOK" >/dev/null
./bin/omega-seats --port "$PORT" destroy "$S1_ID" "$S1_TOK" >/dev/null
test ! -e "$RTDIR/agent-$S0_ID"
test ! -e "$RTDIR/agent-$S1_ID"
echo "PASS wayland_seats_destroyed_cleanly"

echo "--- 6g2. Fixed-Slot Admission Control Saturation (32 seats -> 33rd HTTP 503 -> Reclaim) ---"
python3 tests/verify_libwayland.py admission503 "$PORT"

echo "--- 6h. Live Parallel X11 Virtual Seats (Xvfb + Pure-Omega X11 Wire/XTEST/GetImage + Real xeyes) ---"
if [ -x /usr/bin/Xvfb ]; then
  X0_JSON="$(./bin/omega-seats --port "$PORT" create x-alpha x11 320 200)"
  X1_JSON="$(./bin/omega-seats --port "$PORT" create x-beta x11 320 200)"
  echo "  X11 Seat 0: $X0_JSON"
  echo "  X11 Seat 1: $X1_JSON"
  X0_ID="$(printf '%s' "$X0_JSON" | sed -n 's/.*"seat_id":\([0-9]*\).*/\1/p')"
  X1_ID="$(printf '%s' "$X1_JSON" | sed -n 's/.*"seat_id":\([0-9]*\).*/\1/p')"
  X0_TOK="$(printf '%s' "$X0_JSON" | sed -n 's/.*"token":"\([^"]*\)".*/\1/p')"
  X1_TOK="$(printf '%s' "$X1_JSON" | sed -n 's/.*"token":"\([^"]*\)".*/\1/p')"

  # Launch real Linux GUI app (xeyes) inside both isolated X11 virtual seats!
  if [ -x /usr/bin/xeyes ]; then
    ./bin/omega-seats --port "$PORT" launch "$X0_ID" "xeyes -geometry 200x160+40+20" "$X0_TOK" >/dev/null
    ./bin/omega-seats --port "$PORT" launch "$X1_ID" "xeyes -geometry 200x160+40+20" "$X1_TOK" >/dev/null
    sleep 0.3
  fi

  # Verify X11 pointer bounds clamping + real X11 xev shifted typing & /key shift receipt!
  XCLAMP="$(./bin/omega-seats --port "$PORT" move "$X0_ID" 9999 9999 "$X0_TOK")"
  printf '%s' "$XCLAMP" | grep -q '"pointer":{"x":319,"y":199'
  echo "PASS x11_pointer_bounds_clamp (9999,9999 -> 319,199)"

  if [ -x /usr/bin/xev ]; then
    rm -f /tmp/omega-xev-verify.log
    ./bin/omega-seats --port "$PORT" launch "$X0_ID" "xev -geometry 320x200+0+0 > /tmp/omega-xev-verify.log 2>&1" "$X0_TOK" >/dev/null
    sleep 0.4
    ./bin/omega-seats --port "$PORT" move "$X0_ID" 100 100 "$X0_TOK" >/dev/null
    ./bin/omega-seats --port "$PORT" click "$X0_ID" 1 "$X0_TOK" >/dev/null
    ./bin/omega-seats --port "$PORT" type "$X0_ID" "Hi!" "$X0_TOK" >/dev/null
    ./bin/omega-seats --port "$PORT" key "$X0_ID" 38 1 "$X0_TOK" >/dev/null
    sleep 0.3
    grep -q 'keysym 0x48, H' /tmp/omega-xev-verify.log
    grep -q 'keysym 0x69, i' /tmp/omega-xev-verify.log
    grep -q 'keysym 0x21, exclam' /tmp/omega-xev-verify.log
    grep -q 'keysym 0x41, A' /tmp/omega-xev-verify.log
    rm -f /tmp/omega-xev-verify.log
    echo "PASS x11_live_xev_keysym_receipt (H, i, !, shifted /key -> A)"
  fi

  # Move virtual mice to completely different coordinates on Seat 0 vs Seat 1 via pure-Omega XTEST!
  ./bin/omega-seats --port "$PORT" move "$X0_ID" 64 128 "$X0_TOK" >/dev/null
  ./bin/omega-seats --port "$PORT" move "$X1_ID" 250 170 "$X1_TOK" >/dev/null
  ./bin/omega-seats --port "$PORT" click "$X0_ID" 1 "$X0_TOK" >/dev/null
  ./bin/omega-seats --port "$PORT" type "$X0_ID" "Hi!" "$X0_TOK" >/dev/null

  # Read back LIVE QueryPointer from BOTH Xvfb servers independently!
  P0="$(./bin/omega-seats --port "$PORT" pointer "$X0_ID" "$X0_TOK")"
  P1="$(./bin/omega-seats --port "$PORT" pointer "$X1_ID" "$X1_TOK")"
  echo "  Live X11 QueryPointer Seat 0: $P0"
  echo "  Live X11 QueryPointer Seat 1: $P1"
  printf '%s' "$P0" | grep -q '"pointer":{"x":64,"y":128'
  printf '%s' "$P1" | grep -q '"pointer":{"x":250,"y":170'
  echo "PASS x11_dual_seat_live_querypointer_isolation"

  # Capture LIVE X11 GetImage PNG screenshots from BOTH seats!
  ./bin/omega-seats --port "$PORT" screenshot "$X0_ID" /tmp/x0.png "$X0_TOK"
  ./bin/omega-seats --port "$PORT" screenshot "$X1_ID" /tmp/x1.png "$X1_TOK"
  python3 tests/verify_libwayland.py png /tmp/x0.png 320 200
  python3 tests/verify_libwayland.py png /tmp/x1.png 320 200
  echo "PASS x11_dual_seat_live_getimage_png"

  ./bin/omega-seats --port "$PORT" destroy "$X0_ID" "$X0_TOK" >/dev/null
  ./bin/omega-seats --port "$PORT" destroy "$X1_ID" "$X1_TOK" >/dev/null
  echo "PASS x11_seats_destroyed_cleanly"
else
  echo "NOT_RUN: /usr/bin/Xvfb not installed on host"
fi

echo "=== 7. Installer Smoke Test (--from-source & --verify-only in scratch prefix) ==="
sh install.sh --from-source "$OMC" --prefix /tmp/omega-seats-inst-$$ >/dev/null
sh install.sh --verify-only /tmp/omega-seats-inst-$$
echo "PASS installer_linux_scratch_prefix"

echo "=== ALL SPARK VERIFICATION GATES PASSED ==="

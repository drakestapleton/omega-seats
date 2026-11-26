#!/bin/sh
# omega-seats zero-telemetry installer (Linux aarch64/x86_64 + macOS arm64)
# Usage:
#   sh install.sh --from-source [OMC_PATH] [--prefix ~/.local]
#   sh install.sh --verify-only [PREFIX]
set -eu

PREFIX="${HOME}/.local"
MODE=""
OMC_PATH="${OMC:-$HOME/canon/omega-mv/seed/out/omc}"

while [ "$#" -gt 0 ]; do
  case "$1" in
    --from-source)
      MODE="source"
      shift
      if [ "$#" -gt 0 ] && [ "${1#--}" = "$1" ]; then
        OMC_PATH="$1"
        shift
      fi
      ;;
    --verify-only)
      MODE="verify"
      shift
      ;;
    --prefix)
      shift
      PREFIX="$1"
      shift
      ;;
    -h|--help)
      cat <<'EOF'
omega-seats installer (100% pure seeded Omega, zero telemetry)

Usage:
  sh install.sh --from-source [PATH_TO_OMC] [--prefix ~/.local]
  sh install.sh --verify-only [--prefix ~/.local]

Notes:
  - Compiles directly from pure .om sources using the SHA-256-pinned omc in PIN.
  - On macOS Apple Silicon, cross-compiles via Spark @ng a64 macho (`make mac-build`),
    clears com.apple.quarantine if present, and ad-hoc signs with `codesign --force --sign -`.
  - Never phones home, never installs telemetry, and never touches /dev/uinput or UEFI.
EOF
      exit 0
      ;;
    *)
      echo "Unknown option: $1 (try --help)" >&2
      exit 2
      ;;
  esac
done

if [ -z "$MODE" ]; then
  echo "Specify --from-source or --verify-only (try --help)" >&2
  exit 2
fi

OS="$(uname -s)"
ARCH="$(uname -m)"

if [ "$MODE" = "verify" ]; then
  echo "[omega-seats] verifying installation under $PREFIX/bin"
  if [ "$OS" = "Linux" ]; then
    for b in omega-seatsd omega-seats; do
      p="$PREFIX/bin/$b"
      test -x "$p"
      if ldd "$p" 2>&1 | grep -q "=>"; then
        echo "FAIL: $p is not a static zero-dep ELF!" >&2
        exit 1
      fi
      echo "PASS $p sha256=$(sha256sum "$p" | awk '{print $1}')"
    done
    "$PREFIX/bin/omega-seats" version
    "$PREFIX/bin/omega-seats" doctor
  elif [ "$OS" = "Darwin" ]; then
    p="$PREFIX/bin/omega-seats-mac"
    test -x "$p"
    echo "PASS $p sha256=$(shasum -a 256 "$p" | awk '{print $1}')"
    OMEGA_SEATS_MAC_CHECK=1 "$p"
  else
    echo "Unsupported OS: $OS" >&2
    exit 1
  fi
  exit 0
fi

mkdir -p "$PREFIX/bin"

if [ "$OS" = "Linux" ]; then
  if [ "$ARCH" = "aarch64" ] || [ "$ARCH" = "arm64" ]; then
    ARCH_TARGET="a64linux"
  elif [ "$ARCH" = "x86_64" ]; then
    ARCH_TARGET="x86linux"
  else
    echo "Unsupported Linux architecture: $ARCH" >&2
    exit 1
  fi
  OMC="$OMC_PATH" ARCH_TARGET="$ARCH_TARGET" OUT_DIR="bin" sh src/build.sh
  install -m 0755 bin/omega-seatsd "$PREFIX/bin/omega-seatsd.tmp"
  mv -f "$PREFIX/bin/omega-seatsd.tmp" "$PREFIX/bin/omega-seatsd"
  install -m 0755 bin/omega-seats "$PREFIX/bin/omega-seats.tmp"
  mv -f "$PREFIX/bin/omega-seats.tmp" "$PREFIX/bin/omega-seats"
  echo "[omega-seats] installed static ELF binaries to $PREFIX/bin/{omega-seatsd,omega-seats}"
elif [ "$OS" = "Darwin" ] && [ "$ARCH" = "arm64" ]; then
  if [ ! -x bin/omega-seats-mac ]; then
    echo "[omega-seats] bin/omega-seats-mac missing; run 'make mac-build' (offloaded to Spark @ng a64 macho) first." >&2
    exit 1
  fi
  install -m 0755 bin/omega-seats-mac "$PREFIX/bin/omega-seats-mac.tmp"
  mv -f "$PREFIX/bin/omega-seats-mac.tmp" "$PREFIX/bin/omega-seats-mac"
  xattr -d com.apple.quarantine "$PREFIX/bin/omega-seats-mac" 2>/dev/null || true
  codesign --force --sign - "$PREFIX/bin/omega-seats-mac"
  echo "[omega-seats] installed and ad-hoc signed $PREFIX/bin/omega-seats-mac"
  OMEGA_SEATS_MAC_CHECK=1 "$PREFIX/bin/omega-seats-mac"
else
  echo "Unsupported OS/arch: $OS/$ARCH" >&2
  exit 1
fi

#!/bin/sh
set -eu

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
SPARK="${SPARK:-spark}"
SPARK_DIR="${SPARK_DIR:-~/omega-seats}"
NG_DIR="${NG_DIR:-~/canon/omega-mv}"

cd "$SCRIPT_DIR"
mkdir -p bin

echo "[omega-seats] cross-compiling macos/omega-seats-mac.om via @ng a64 macho on $SPARK..."
ssh "$SPARK" "set -eu
  cd $SPARK_DIR
  if [ -f PIN ]; then
    PIN_SHA=\"\$(awk '\$1 == \"omc-sha256\" { print \$2 }' PIN)\"
    GOT_SHA=\"\$(sha256sum $NG_DIR/seed/out/omc | awk '{ print \$1 }')\"
    if [ -n \"\$PIN_SHA\" ] && [ \"\$GOT_SHA\" != \"\$PIN_SHA\" ]; then
      echo \"FAIL: omc sha256 mismatch on Spark: got=\$GOT_SHA pinned=\$PIN_SHA\" >&2
      exit 69
    fi
  fi
  mkdir -p bin /tmp/omega-seats-mac
  if [ ! -x bin/ng ]; then
    : > /tmp/omega-seats-mac/ng.om
    while read -r _ p; do
      cat $NG_DIR/\$p >> /tmp/omega-seats-mac/ng.om
    done < $NG_DIR/seed/ng/ng.units
    $NG_DIR/seed/out/omc < /tmp/omega-seats-mac/ng.om > bin/ng.tmp
    chmod +x bin/ng.tmp
    mv -f bin/ng.tmp bin/ng
  fi
  { printf '@ng front-ir\n'; cat macos/omega-seats-mac.om; } | ./bin/ng > /tmp/omega-seats-mac/osm.ir
  { printf '@ng opt\n'; cat /tmp/omega-seats-mac/osm.ir; } | ./bin/ng > /tmp/omega-seats-mac/osm.opt.ir
  { printf '@ng a64 macho\n'; cat /tmp/omega-seats-mac/osm.opt.ir; } | ./bin/ng > bin/omega-seats-mac.tmp
  chmod +x bin/omega-seats-mac.tmp
  mv -f bin/omega-seats-mac.tmp bin/omega-seats-mac
  sha256sum bin/omega-seats-mac | awk '{ print \$1 }' > bin/omega-seats-mac.sha256
"

scp -q "$SPARK:$SPARK_DIR/bin/omega-seats-mac" bin/omega-seats-mac
scp -q "$SPARK:$SPARK_DIR/bin/omega-seats-mac.sha256" bin/omega-seats-mac.sha256
EXP_SHA="$(cat bin/omega-seats-mac.sha256)"
GOT_SHA="$(shasum -a 256 bin/omega-seats-mac | awk '{ print $1 }')"
if [ "$GOT_SHA" != "$EXP_SHA" ]; then
  echo "FAIL: macOS Mach-O transfer sha256 mismatch: got=$GOT_SHA expected=$EXP_SHA" >&2
  exit 1
fi
chmod +x bin/omega-seats-mac
codesign --force --sign - bin/omega-seats-mac
shasum -a 256 bin/omega-seats-mac | awk '{ print $1 }' > bin/omega-seats-mac.signed.sha256
file bin/omega-seats-mac
ls -lh bin/omega-seats-mac

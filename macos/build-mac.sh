#!/bin/sh
set -eu

SPARK="${SPARK:-spark}"
SPARK_DIR="${SPARK_DIR:-~/omega-seats}"
NG_DIR="${NG_DIR:-~/canon/omega-mv}"

mkdir -p bin

echo "[omega-seats] cross-compiling macos/omega-seats-mac.om via @ng a64 macho on $SPARK..."
ssh "$SPARK" "set -eu
  cd $SPARK_DIR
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
"

scp -q "$SPARK:$SPARK_DIR/bin/omega-seats-mac" bin/omega-seats-mac
chmod +x bin/omega-seats-mac
codesign --force --sign - bin/omega-seats-mac
file bin/omega-seats-mac
ls -lh bin/omega-seats-mac

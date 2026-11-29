#!/bin/sh
# 重新產生所有模擬文件 PDF：sh build.sh
cd "$(dirname "$0")"
mkdir -p pdf
for f in src/[0-9]*.typ; do
  n=$(basename "$f" .typ)
  typst compile --root src "$f" "pdf/$n.pdf" || exit 1
  echo "OK   pdf/$n.pdf"
done

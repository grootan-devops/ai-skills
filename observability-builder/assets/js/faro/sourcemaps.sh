#!/bin/sh
# CI step, after the build: move the source maps out of the served output into the tree that Alloy's
# faro.receiver reads, one directory per release. Build the maps hidden first.
# Usage: sourcemaps.sh <build-dir> <maps-dir> <release>   (release = the page's service.version)
set -eu

[ "$#" -eq 3 ] || { echo "usage: $0 <build-dir> <maps-dir> <release>" >&2; exit 2; }
# "cd ''" stays where it is, which would sweep the maps of the whole working directory.
[ -n "$1" ] && [ -n "$2" ] || { echo "the build and maps directories must not be empty" >&2; exit 2; }
case "$3" in "" | . | .. | */*) echo "release must be a plain directory name: '$3'" >&2; exit 2 ;; esac
build=$(cd "$1" && pwd -P)
mkdir -p "$2/$3"
out=$(cd "$2/$3" && pwd -P)
case "$out/" in
  "$build"/*) rmdir "$out" 2>/dev/null || true; echo "the maps directory must be outside the served build" >&2; exit 2 ;;
esac

maps=$(cd "$build" && find . -type f -name '*.map')
[ -n "$maps" ] || { echo "no source maps in $build: build them hidden first" >&2; exit 1; }
printf '%s\n' "$maps" | while IFS= read -r map; do
  mkdir -p "$out/$(dirname "$map")"
  mv "$build/$map" "$out/$map"
done
# Precompressed copies of a map would still be served.
find "$build" -type f \( -name '*.map.gz' -o -name '*.map.br' -o -name '*.map.zst' \) -exec rm -f {} +
echo "moved $(printf '%s\n' "$maps" | wc -l | tr -d ' ') source maps to $out"

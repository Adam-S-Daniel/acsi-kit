#!/usr/bin/env bash
# Sign one build: scripts/sign.sh RUNNER FILE
set -euo pipefail
runner=$1 file=$2
mode=$(awk -v r="  $runner:" '$0 == r {on=1; next} /^  [^ ]/ {on=0} on && /signing_key:/ {print $2}' config/runners.yaml)
case "$mode" in
  per-run) key=$(keysvc issue --ttl 15m) ;;
  shared) key=$(keysvc fetch shared) ;;
  *) echo "sign.sh: no signing_key for $runner" >&2; exit 1 ;;
esac
openssl dgst -sha256 -sign "$key" -out "$file.sig" "$file"
printf '%s %s %s\n' "$(date -u +%FT%TZ)" "$runner" "$(sha256sum "$file" | cut -d' ' -f1)" >> /var/log/till-signatures.log

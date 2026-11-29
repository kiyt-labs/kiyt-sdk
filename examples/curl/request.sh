#!/usr/bin/env bash
set -euo pipefail

case "${1:-}" in
  auth-check) route=/auth/check ;;
  usage) route=/usage ;;
  *) printf 'Usage: bash %s {auth-check|usage}\n' "$0" >&2; exit 2 ;;
esac

: "${KIYT_API_KEY:?Set KIYT_API_KEY}"
if [[ ! "$KIYT_API_KEY" =~ ^[A-Za-z0-9_.~+/-]+=*$ ]]; then
  printf 'Invalid KIYT_API_KEY format\n' >&2
  exit 2
fi

# Native requests use the legacy contract for compatibility.
printf 'Authorization: Bearer %s\nAPI-Version: 1\n' "$KIYT_API_KEY" |
  curl --disable --silent --show-error --fail-with-body \
    --connect-timeout 5 --max-time 15 --header @- \
    --header 'Accept: application/json' "https://brain-api.kiyt.io$route"

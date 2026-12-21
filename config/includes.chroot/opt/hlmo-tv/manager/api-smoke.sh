#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
set -eu
binary=$1
base=$2
state=$(mktemp -d)
port=18080
url=http://127.0.0.1:$port
pid=
trap 'if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || true; wait "$pid" || true; fi; rm -rf "$state"' EXIT HUP INT TERM
"$binary" --api-test "$base" "$state" "$port" >"$state/log" 2>&1 &
pid=$!
i=0
while ! grep -q '^ready$' "$state/log"; do
    i=$((i+1)); if [ "$i" -gt 100 ] || ! kill -0 "$pid" 2>/dev/null; then cat "$state/log"; exit 1; fi
    sleep .05
done
get() { curl -fsS --max-time 5 "$@"; }
status() { curl -sS --max-time 5 -o /dev/null -w '%{http_code}' "$@"; }
get "$url/" | grep -q 'HLMO TV'
get "$url/static/style.css" >/dev/null
test "$(status -H 'Host: foreign.example' "$url/api/apps")" = 403
test "$(status -H 'Origin: https://foreign.example' "$url/api/apps")" = 403
token=$(get "$url/api/apps" | sed -n 's/.*"token":"\([0-9a-f]*\)".*/\1/p')
test "${#token}" = 64
test "$(status -H 'Content-Type: application/json' -d '{"app":"YouTube"}' "$url/api/launch")" = 403
test "$(status -H "X-HLMO-Token: $token" -H 'Origin: https://foreign.example' -H 'Content-Type: application/json' -d '{"app":"YouTube"}' "$url/api/launch")" = 403
test "$(status -H "X-HLMO-Token: $token" -H 'Content-Type: application/json' -d '[]' "$url/api/launch")" = 400
test "$(status -H "X-HLMO-Token: $token" -H 'Content-Type: application/json' -d '{"app":"YouTube"}' "$url/api/launch")" = 200
test "$(status -H "X-HLMO-Token: $token" "$url/api/settings/apps")" = 200
test "$(status -H "X-HLMO-Token: $token" -H 'Content-Type: application/json' -d '{"confirmed":false}' "$url/api/settings/storage/reset")" = 400
test "$(status "$url/static/%2e%2e/VERSION")" != 200
kill "$pid"; wait "$pid"; pid=
cat "$state/log"
echo 'PASS native HTTP API host/origin/token, traversal, request validation and queue'

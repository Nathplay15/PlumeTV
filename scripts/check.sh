#!/usr/bin/env bash
# PlumeTV checks: catalog, translations, tests, interfaces, syntax.
# Independent checks run side by side. Anything skipped is said.
set -euo pipefail
cd "$(dirname "$0")/.."
logs="$(mktemp -d)"
trap 'rm -rf "$logs"' EXIT
names=() pids=()

run() {
  local name="$1"
  shift
  "$@" > "$logs/$name" 2>&1 &
  names+=("$name")
  pids+=("$!")
}

run catalog python3 tools/validate_catalog.py
run translations python3 tools/validate_i18n.py
run catalog-tests python3 tests/test_validate_catalog.py
run system-tests python3 tests/test_system.py
run extras python3 tests/test_extras.py
run native-interface python3 tests/test_native_ui.py
run overlay python3 tests/test_overlay.py
run python-syntax python3 -m compileall -q system tools tests
run image-files bash image/check-payload.sh .
if command -v node >/dev/null; then
  run javascript bash -c "node --check shell/app.js &&
    node --check system/webnav/nav.js && node --check system/webnav/background.js"
  if node -e 'require("playwright")' 2>/dev/null; then
    run web-interface node tests/test_web_ui.js
    run web-remote node tests/test_web_remote.js
  else
    echo "SKIP web-interface (Playwright not found)"
  fi
else
  echo "SKIP javascript (node not found)"
fi
if command -v shellcheck >/dev/null; then
  run shellcheck shellcheck image/*.sh system/files/plumetvctl scripts/*.sh \
    image/stage-plumetv/prerun.sh image/stage-plumetv/00-plumetv/01-run.sh
else
  echo "SKIP shellcheck (not found)"
fi
if command -v systemd-analyze >/dev/null; then
  # Programs of the image do not exist here: only report bad syntax.
  run units bash -c '! systemd-analyze verify systemd/*.service 2>&1 |
    grep -E "Unknown|Invalid|Failed to parse|bad unit"'
fi

failed=0
for n in "${!names[@]}"; do
  if wait "${pids[$n]}"; then
    echo "ok   ${names[$n]} $(grep -oE 'skipped=[0-9]+' "$logs/${names[$n]}" || true)"
  else
    failed=1
    echo "FAIL ${names[$n]}"
    tail -40 "$logs/${names[$n]}"
  fi
done
[ "$failed" = 0 ] && echo "All green."
exit "$failed"

#!/usr/bin/env bash
# PlumeTV local checks: catalog, translations, tests, syntax.
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== Catalog =="
python3 tools/validate_catalog.py

echo "== Translations =="
python3 tools/validate_i18n.py

echo "== Tests =="
python3 tests/test_validate_catalog.py
python3 tests/test_remote_server.py
python3 tests/test_ui_qa.py
python3 tests/test_system.py
python3 -m py_compile system/*.py tools/make_ota_bundle.py

echo "== JavaScript syntax =="
if command -v node >/dev/null 2>&1; then
  node --check shell/app.js
  node --check shell/lib.js
  node tests/test_shell_lib.js
else
  echo "(node not found, skipped)"
fi

echo "== ShellCheck =="
if command -v shellcheck >/dev/null 2>&1; then
  shellcheck image/build.sh scripts/check.sh \
    image/stage-plumetv/prerun.sh \
    image/stage-plumetv/00-plumetv/01-run.sh
else
  echo "(shellcheck not found, skipped)"
fi

echo "All green."

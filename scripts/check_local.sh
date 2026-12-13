#!/usr/bin/env bash
# Push se pehle apne computer/Termux par wohi jaanch chalayen jo GitHub par chalti hai.
#   bash scripts/check_local.sh
# Jo cheez install nahi (shellcheck, pyyaml, Django) wo "chhora" likh kar aage barh jati hai.
cd "$(dirname "$0")/.." || exit 1
FAIL=0
step() { echo; echo "== $1"; }
bad()  { echo "   GHALAT: $1"; FAIL=$((FAIL+1)); }

step "Shell scripts syntax"
for f in scripts/*.sh; do bash -n "$f" && echo "   OK $f" || bad "$f"; done

step "shellcheck"
if command -v shellcheck >/dev/null; then shellcheck -S warning scripts/*.sh && echo "   OK" || bad "shellcheck"; else echo "   chhora (shellcheck install nahi)"; fi

step "Workflow YAML"
if python -c "import yaml" 2>/dev/null; then
  python - <<'PY' || bad "yaml"
import glob, sys, yaml
bad = 0
for f in sorted(glob.glob(".github/workflows/*.yml")):
    try: yaml.safe_load(open(f, encoding="utf-8")); print("   OK", f)
    except Exception as e: bad += 1; print("   ERR", f, e)
sys.exit(1 if bad else 0)
PY
else echo "   chhora (pip install pyyaml)"; fi

step "Python compile"
python -m compileall -q quiz testmaker manage.py && echo "   OK" || bad "compileall"

if python -c "import django" 2>/dev/null; then
  step "manage.py check";            python manage.py check || bad "manage.py check"
  step "makemigrations --check";     python manage.py makemigrations --check --dry-run || bad "migrations"
  step "Tests";                      python manage.py test --noinput || bad "tests"
else
  echo; echo "== Django install nahi: check/migrations/tests chhore (pip install -r requirements.txt)"
fi

echo; [ "$FAIL" -eq 0 ] && echo "SAB THEEK" || echo "$FAIL jagah masla hai"
exit "$FAIL"

#!/usr/bin/env bash
# plan2 Phase 5 — automated acceptance (backend + build) and browser checklist.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PY="$ROOT/backend/.venv/bin/python"

echo "=== plan2 Phase 5 automated acceptance ==="

echo "[1/3] Integration tests (multi-patient + plan5 scenarios + end-session)..."
cd "$ROOT/backend"
"$PY" -m pytest -q \
  tests/integration/test_ws_multi_patient.py \
  tests/integration/test_ws_end_session.py \
  tests/integration/test_ws_patient_binding.py

echo "[2/3] Frontend build..."
cd "$ROOT/frontend"
npm run build --silent

echo "[3/3] git diff --stat (informational)..."
cd "$ROOT"
git diff --stat

echo ""
echo "=== Automated checks passed ==="
echo ""
echo "Manual four-tab checklist (npm run dev + uvicorn on :8000):"
echo "  A  http://localhost:5173/#/patient?patient=P0002"
echo "  B  http://localhost:5173/#/patient?patient=P0005"
echo "  C  http://localhost:5173/#/reception"
echo "  D  http://localhost:5173/#/desk"
echo ""
echo "Verify UI: dual live tags on C, unread badges, desk chips + readonly switch,"
echo "reception does not play TTS, close B shows 患者离线 within ~2s on C."
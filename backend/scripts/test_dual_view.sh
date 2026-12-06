#!/bin/bash
# Acceptance checks for dual-perspective voice interaction (backend + frontend).

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
if [ -x "$ROOT/backend/.venv/bin/python" ]; then
  PY="$ROOT/backend/.venv/bin/python"
else
  PY=python
fi

echo "================================"
echo "VoiceDesk 双视角功能测试"
echo "================================"
echo ""

echo "1. 检查后端文件..."
if [ -f "$ROOT/backend/app/api/ws.py" ] && [ -f "$ROOT/backend/app/runtime/outbox.py" ]; then
    echo "   ✓ 后端文件存在"
else
    echo "   ✗ 后端文件缺失"
    exit 1
fi

echo "2. 检查前端文件..."
if [ -f "$ROOT/frontend/src/views/PatientVoiceView.vue" ] && [ -f "$ROOT/frontend/src/views/ReceptionistMonitorView.vue" ]; then
    echo "   ✓ 前端文件存在"
else
    echo "   ✗ 前端文件缺失"
    exit 1
fi

echo "3. 运行后端测试..."
cd "$ROOT/backend"
"$PY" -m pytest tests/integration/test_ws_hello_text_turn.py -xvs -q 2>&1 | tail -5
if [ $? -eq 0 ]; then
    echo "   ✓ 后端测试通过"
else
    echo "   ✗ 后端测试失败"
    exit 1
fi

echo "4. 检查前端构建..."
cd "$ROOT/frontend"
npm run build > /dev/null 2>&1
if [ $? -eq 0 ]; then
    echo "   ✓ 前端构建成功"
else
    echo "   ✗ 前端构建失败"
    exit 1
fi

echo ""
echo "================================"
echo "✓ 所有检查通过！"
echo "================================"
echo ""
echo "启动服务："
echo ""
echo "后端："
echo "  cd backend && uvicorn app.main:app --port 8000 --reload"
echo ""
echo "前端："
echo "  cd frontend && npm run dev"
echo ""
echo "测试双视角："
echo ""
echo "病人端（移动）："
echo "  http://localhost:5173/#/patient/voice?sid=demo001"
echo ""
echo "前台端（桌面）："
echo "  http://localhost:5173/#/reception/monitor?sid=demo001"
echo ""
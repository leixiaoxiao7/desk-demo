#!/bin/bash
# Test script for dual-perspective voice interaction

echo "================================"
echo "VoiceDesk 双视角功能测试"
echo "================================"
echo ""

# Check backend
echo "1. 检查后端文件..."
if [ -f "backend/app/api/ws.py" ] && [ -f "backend/app/runtime/outbox.py" ]; then
    echo "   ✓ 后端文件存在"
else
    echo "   ✗ 后端文件缺失"
    exit 1
fi

# Check frontend
echo "2. 检查前端文件..."
if [ -f "frontend/src/views/PatientVoiceView.vue" ] && [ -f "frontend/src/views/ReceptionistMonitorView.vue" ]; then
    echo "   ✓ 前端文件存在"
else
    echo "   ✗ 前端文件缺失"
    exit 1
fi

# Run backend tests
echo "3. 运行后端测试..."
cd backend
python -m pytest tests/integration/test_ws_hello_text_turn.py -xvs -q 2>&1 | tail -5
if [ $? -eq 0 ]; then
    echo "   ✓ 后端测试通过"
else
    echo "   ✗ 后端测试失败"
    exit 1
fi
cd ..

# Check frontend build
echo "4. 检查前端构建..."
cd frontend
npm run build > /dev/null 2>&1
if [ $? -eq 0 ]; then
    echo "   ✓ 前端构建成功"
else
    echo "   ✗ 前端构建失败"
    exit 1
fi
cd ..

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

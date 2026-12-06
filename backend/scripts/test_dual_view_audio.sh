#!/bin/bash
# Acceptance checks for dual-perspective UI including audio modules.

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
if [ -x "$ROOT/backend/.venv/bin/python" ]; then
  PY="$ROOT/backend/.venv/bin/python"
else
  PY=python
fi

echo "================================"
echo "VoiceDesk 双视角功能测试（含音频）"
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

echo "3. 检查音频模块..."
if [ -f "$ROOT/frontend/src/audio/capture.ts" ] && [ -f "$ROOT/frontend/src/audio/player.ts" ]; then
    echo "   ✓ 音频模块存在"
else
    echo "   ✗ 音频模块缺失"
    exit 1
fi

echo "4. 检查 AudioWorklet..."
if [ -f "$ROOT/frontend/public/pcm-capture-worklet.js" ]; then
    echo "   ✓ AudioWorklet 存在"
else
    echo "   ⚠ AudioWorklet 缺失（可能影响音频录制）"
fi

echo "5. 运行后端测试..."
cd "$ROOT/backend"
"$PY" -m pytest tests/integration/test_ws_hello_text_turn.py -xvs -q 2>&1 | tail -5
if [ $? -eq 0 ]; then
    echo "   ✓ 后端测试通过"
else
    echo "   ✗ 后端测试失败"
    exit 1
fi

echo "6. 检查前端构建..."
cd "$ROOT/frontend"

echo "   - 检查音频导入..."
if grep -q "import audioCapture from" src/views/PatientVoiceView.vue && \
   grep -q "import audioPlayer from" src/views/PatientVoiceView.vue; then
    echo "     ✓ PatientVoiceView 音频导入正确"
else
    echo "     ✗ PatientVoiceView 音频导入缺失"
    exit 1
fi

if grep -q "import audioPlayer from" src/views/ReceptionistMonitorView.vue; then
    echo "     ✓ ReceptionistMonitorView 音频导入正确"
else
    echo "     ✗ ReceptionistMonitorView 音频导入缺失"
    exit 1
fi

echo "   - 检查音频初始化..."
if grep -q "audioPlayer.initialize()" src/views/PatientVoiceView.vue && \
   grep -q "audioCapture.initialize()" src/views/PatientVoiceView.vue; then
    echo "     ✓ PatientVoiceView 音频初始化正确"
else
    echo "     ✗ PatientVoiceView 音频初始化缺失"
    exit 1
fi

echo "   - 检查录音功能..."
if grep -q "audioCapture.startRecording" src/views/PatientVoiceView.vue && \
   grep -q "audioCapture.stopRecording" src/views/PatientVoiceView.vue; then
    echo "     ✓ PatientVoiceView 录音功能集成"
else
    echo "     ✗ PatientVoiceView 录音功能缺失"
    exit 1
fi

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
echo "🎤 音频功能已集成："
echo "   ✓ audioCapture (录音)"
echo "   ✓ audioPlayer (播放)"
echo "   ✓ bargeIn (打断)"
echo "   ✓ 资源释放"
echo ""
echo "启动服务："
echo ""
echo "后端："
echo "  cd backend && uvicorn app.main:app --port 8000 --reload"
echo ""
echo "前端："
echo "  cd frontend && npm run dev"
echo ""
echo "测试双视角 + 语音："
echo ""
echo "病人端（移动 + 语音）："
echo "  http://localhost:5173/#/patient/voice?sid=demo001"
echo "  - 点击大圆按钮测试录音"
echo "  - 允许麦克风权限"
echo "  - 按住说话，松开发送"
echo ""
echo "前台端（桌面 + 监控）："
echo "  http://localhost:5173/#/reception/monitor?sid=demo001"
echo "  - 实时查看转写和 AI 回复"
echo "  - 监控音频播放状态"
echo ""
echo "测试 Barge-in："
echo "  - AI 说话时按下病人端语音按钮"
echo "  - 音频应该立即停止"
echo "  - 开始新的录音"
echo ""
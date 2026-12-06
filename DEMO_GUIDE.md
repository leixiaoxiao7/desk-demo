# VoiceDesk 会话持久化系统 — 演示指南

## 🎯 演示目标

展示完整的会话持久化、恢复和员工管理系统：
1. ✅ 会话创建和消息存储
2. ✅ 页面刷新后对话恢复
3. ✅ 员工接口管理会话
4. ✅ 实时推送更新

---

## 📋 准备工作

### 1. 启动后端服务

```bash
cd backend

# 确保虚拟环境激活
source .venv/bin/activate

# 启动服务
uvicorn app.main:app --port 8000 --reload
```

**预期输出：**
```
INFO:     Uvicorn running on http://127.0.0.1:8000
INFO:     Application startup complete
```

### 2. 启动前端服务（新终端）

```bash
cd frontend
npm run dev
```

**预期输出：**
```
  VITE v5.4.21  ready in 345 ms

  ➜  Local:   http://localhost:5173/
```

### 3. 验证数据库初始化

```bash
# 检查数据库表是否创建
sqlite3 backend/data/voicedesk.db ".tables"
```

**预期输出应包含：**
```
sessions messages session_events traces handoffs ...
```

---

## 🎬 演示流程

### 演示 1：会话持久化与恢复

**时间：5 分钟**

1. **打开浏览器**
   ```
   http://localhost:5173
   ```

2. **进行语音/文字对话**
   - 点击麦克风或输入框
   - 说 "你好" 或输入 "我想约医生"
   - 观察对话显示在界面上

3. **刷新页面**
   - 按 `Cmd+R` (Mac) 或 `Ctrl+R` (Windows)
   - **预期**：对话历史保持，能看到 `conversation_snapshot` 事件恢复数据

4. **验证数据库**
   ```bash
   # 查看会话和消息
   sqlite3 backend/data/voicedesk.db \
     "SELECT session_id, message_count FROM sessions LIMIT 1;"
   ```

---

### 演示 2：员工接口管理

**时间：5 分钟**

1. **获取会话列表**
   ```bash
   curl http://localhost:8000/api/staff/sessions | jq '.sessions[0]'
   ```
   
   **预期输出：**
   ```json
   {
     "session_id": "...",
     "patient_name": "Unknown",
     "status": "active",
     "message_count": 2,
     "has_handoff": false,
     "tags": []
   }
   ```

2. **获取会话详情**
   ```bash
   SESSION_ID=$(curl -s http://localhost:8000/api/staff/sessions | jq -r '.sessions[0].session_id')
   curl http://localhost:8000/api/staff/sessions/$SESSION_ID | jq '.messages'
   ```
   
   **预期**：显示对话中的所有消息

3. **更新会话状态**
   ```bash
   curl -X PATCH http://localhost:8000/api/staff/sessions/$SESSION_ID/status \
     -H "Content-Type: application/json" \
     -d '{"status": "ended", "staff_note": "Demo completed"}'
   ```
   
   **预期：** `{"ok": true}`

4. **验证 action_log**
   ```bash
   sqlite3 backend/data/voicedesk.db \
     "SELECT kind, session_id FROM action_log WHERE kind LIKE 'staff_%';"
   ```

---

### 演示 3：测试多窗口同步（可选）

**时间：3 分钟**

1. **打开两个浏览器窗口**
   - 窗口 A：http://localhost:5173
   - 窗口 B：http://localhost:5173

2. **在窗口 A 进行对话**
   - 输入 "测试多窗口"
   - 观察两个窗口接收相同数据

---

### 演示 4：后端测试验证

**时间：2 分钟**

```bash
cd backend

# 运行所有测试
pytest -q --tb=no

# 预期输出
# 754 passed, 1 skipped
```

---

## 🔍 关键验证点

| 验证项 | 命令/操作 | 预期结果 |
|-------|---------|--------|
| 会话创建 | 打开页面 | session_id 生成，hello_ack 收到 |
| 消息存储 | 输入消息 | messages 表有记录 |
| 对话恢复 | 刷新页面 | conversation_snapshot 事件推送，对话保留 |
| 员工列表 | `curl /api/staff/sessions` | JSON 数组返回 |
| 状态更新 | `PATCH /api/staff/sessions/:sid/status` | action_log 记录写入 |
| 前端构建 | `npm run build` | ✓ built successfully |

---

## 🛠️ 故障排除

### 问题 1：WebSocket 连接失败

**症状：** 页面加载但无法进行对话

**解决：**
```bash
# 检查后端是否运行
curl http://localhost:8000/health

# 检查 CORS 配置
# backend/app/main.py 应包含 localhost:5173
```

### 问题 2：数据库文件不存在

**症状：** 服务启动时报错 "no such table: sessions"

**解决：**
```bash
# 删除旧数据库重新初始化
rm backend/data/voicedesk.db
# 重启服务，会自动创建
```

### 问题 3：前端编译失败

**症状：** `npm run dev` 有错误

**解决：**
```bash
# 清理依赖
rm -rf node_modules package-lock.json
npm install
npm run dev
```

---

## 📊 演示数据统计

**预期在演示后看到：**

```bash
# 会话数
sqlite3 backend/data/voicedesk.db "SELECT COUNT(*) FROM sessions;"

# 消息数
sqlite3 backend/data/voicedesk.db "SELECT COUNT(*) FROM messages;"

# 事件数
sqlite3 backend/data/voicedesk.db "SELECT COUNT(*) FROM session_events;"

# action_log 数
sqlite3 backend/data/voicedesk.db "SELECT COUNT(*) FROM action_log;"
```

---

## 🎓 技术亮点展示

### 1. 实时持久化
- 每条消息立即落库，不阻塞语音链路
- 写库失败只记日志，会话继续

### 2. 灵活恢复
- 刷新 → 从内存恢复（快）
- 重启 → 从数据库恢复（完整）
- 多窗口 → 同一会话读同一数据

### 3. 员工操作
- RESTful API，JSON 返回
- 所有修改写 action_log 追踪
- 病人修改实时推送到活跃会话

### 4. 完整测试
- 754 个单元和集成测试
- 覆盖恢复、持久化、API、协议

---

## 📝 演示脚本模板

```bash
#!/bin/bash

# 1. 启动后端
echo "启动后端..."
cd backend && uvicorn app.main:app --port 8000 &
sleep 3

# 2. 启动前端
echo "启动前端..."
cd frontend && npm run dev &
sleep 3

# 3. 运行测试
echo "运行测试..."
cd backend && pytest -q --tb=no

# 4. 生成演示数据
echo "生成演示会话..."
curl -X POST http://localhost:8000/api/staff/sessions \
  -H "Content-Type: application/json" \
  -d '{}' 2>/dev/null

echo "✅ 演示环境就绪！"
echo "打开：http://localhost:5173"
```

---

## ✅ 演示检查清单

- [ ] 后端运行在 http://localhost:8000
- [ ] 前端运行在 http://localhost:5173
- [ ] 数据库已初始化（表存在）
- [ ] 可以创建会话和消息
- [ ] 页面刷新后对话恢复
- [ ] 员工 API 返回正确数据
- [ ] 所有测试通过（754 passed）
- [ ] 前端构建成功

---

## 🚀 演示完毕

**关键成果：**
- ✅ 会话持久化系统完成
- ✅ 恢复流程验证
- ✅ 员工接口就绪
- ✅ 生产级代码质量

**下一步：** 
- 演示数据脚本集成
- 前端员工页面完善
- 性能优化和监控

---

**祝演示顺利！** 🎉

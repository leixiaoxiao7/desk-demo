"""诊断脚本：打印 WS 每一帧的到达时间，定位 test_vad_auto_send 卡在哪一步。

用法: backend/.venv/bin/python scripts/diagnose_vad_hang.py
不会污染测试，只读。
"""
from __future__ import annotations

import json
import sys
import threading
import time

sys.path.insert(0, ".")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

WALL_BUDGET_S = 60.0


def hello():
    return {
        "type": "hello",
        "id": "diag-hello",
        "ts": 1234567890000,
        "turn_no": None,
        "payload": {"lang_mode": "en", "client": {"ua": "diag", "sample_rate": 16000}},
    }


def audio_start(pre_roll: bytes | None = None):
    payload = {"format": "pcm16", "sample_rate": 16000}
    if pre_roll is not None:
        import base64

        payload["pre_roll_b64"] = base64.b64encode(pre_roll).decode("ascii")
    return {"type": "audio_start", "id": "diag-as", "ts": 1, "turn_no": None, "payload": payload}


def audio_end():
    return {"type": "audio_end", "id": "diag-ae", "ts": 2, "turn_no": None, "payload": {}}


def main() -> int:
    t0 = time.monotonic()
    events: list[tuple[float, str]] = []
    stop = threading.Event()

    def watchdog():
        # 主线程卡在 receive() 时，这个线程只负责打印状态，不强杀进程。
        if not stop.wait(WALL_BUDGET_S):
            print(f"\n!! 超过 {WALL_BUDGET_S}s 仍未收到 turn_summary")
            print(f"!! 已收到 {len(events)} 帧，最后 5 帧：")
            for dt, desc in events[-5:]:
                print(f"   +{dt:6.2f}s  {desc}")
            print("\n结论：turn 没有产出任何新事件 → 卡在服务端处理，不是测试断言问题")
            import os

            os._exit(2)

    threading.Thread(target=watchdog, daemon=True).start()

    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws:
            print(f"[{time.monotonic()-t0:5.2f}s] connected")
            ws.send_json(hello())
            print(f"[{time.monotonic()-t0:5.2f}s] -> hello")

            # 阶段 1: 只读 hello 之后的 3 帧（测试里的 _drain_hello）
            for i in range(3):
                msg = ws.receive()
                dt = time.monotonic() - t0
                if "text" in msg:
                    ev = json.loads(msg["text"])
                    desc = ev.get("type", "?")
                    if desc == "state":
                        desc += f" phase={ev['payload'].get('phase')}"
                    if desc == "error":
                        desc += f" code={ev['payload'].get('code')} msg={ev['payload'].get('message')}"
                    events.append((dt, desc))
                    print(f"[{dt:5.2f}s] <- {desc}")
                else:
                    events.append((dt, "<binary audio>"))
                    print(f"[{dt:5.2f}s] <- <binary audio {len(msg.get('bytes') or b'')}B>")

            # 阶段 2: 发 200ms 静音 pre-roll + audio_end
            ws.send_json(audio_start(b"\x00" * 6400))
            print(f"[{time.monotonic()-t0:5.2f}s] -> audio_start(6400B pre-roll)")
            ws.send_json(audio_end())
            print(f"[{time.monotonic()-t0:5.2f}s] -> audio_end")

            # 阶段 3: 收到 turn_summary 为止
            while True:
                msg = ws.receive()
                dt = time.monotonic() - t0
                if msg.get("type") == "websocket.close":
                    print(f"[{dt:5.2f}s] <- CLOSED code={msg.get('code')}")
                    stop.set()
                    return 3
                if "text" in msg:
                    ev = json.loads(msg["text"])
                    desc = ev.get("type", "?")
                    if desc == "state":
                        desc += f" phase={ev['payload'].get('phase')}"
                    if desc == "error":
                        desc += f" code={ev['payload'].get('code')} msg={ev['payload'].get('message')}"
                    if desc == "transcript_final":
                        desc += f" text={ev['payload'].get('text')!r}"
                    if desc == "turn_summary":
                        desc += f" flags={ev['payload']['summary'].get('flags')}"
                    events.append((dt, desc))
                    print(f"[{dt:5.2f}s] <- {desc}")
                    if desc.startswith("turn_summary"):
                        stop.set()
                        print(f"\n完成，总耗时 {dt:.2f}s，共 {len(events)} 帧")
                        return 0
                else:
                    events.append((dt, "<binary audio>"))
                    print(f"[{dt:5.2f}s] <- <binary audio {len(msg.get('bytes') or b'')}B>")


if __name__ == "__main__":
    raise SystemExit(main())
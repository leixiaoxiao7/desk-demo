"""Spike: drive /ws with a sequence of typed turns and report, per turn, the
reply language label, the script actually written, and the TTS audio bytes.

Reproduces the mid-conversation language switch (Mandarin turns, then English).

Run: .venv/bin/python -m scripts.spike_tts_audio
"""
from __future__ import annotations

import asyncio
import json
import struct
import time

import websockets

from app.voice.language import detect_lang

HEADER = struct.Struct("<BBHII")

TURNS = [
    ("zh", "你好，我想预约一下医生"),
    ("zh", "想约下星期三下午，中环分店"),
    ("en", "Hello, I would like to book an appointment"),
    ("yue", "我想睇醫生呀，邊個醫生有時間？"),
    ("en", "Sorry, can you repeat that in English please"),
]


async def main() -> None:
    async with websockets.connect("ws://localhost:8000/ws") as ws:
        await ws.send(json.dumps({
            "type": "hello",
            "id": "h1",
            "ts": int(time.time() * 1000),
            "turn_no": None,
            "payload": {
                "lang_mode": "auto",
                "session_id": None,
                "client": {"ua": "spike", "sample_rate": 16000},
            },
        }))

        # turn_no -> {"sentences": [...], "labels": [...], "audio": bytes}
        seen: dict[int, dict] = {}
        idle = asyncio.Event()

        async def reader() -> None:
            async for msg in ws:
                if isinstance(msg, bytes):
                    _ver, _kind, _flags, turn_no, _seq = HEADER.unpack(msg[:12])
                    rec = seen.setdefault(turn_no, {"sentences": [], "labels": [], "audio": 0})
                    rec["audio"] += len(msg) - 12
                    continue

                data = json.loads(msg)
                payload = data.get("payload", {})
                if data.get("type") == "assistant_sentence":
                    turn_no = data.get("turn_no") or 0
                    rec = seen.setdefault(turn_no, {"sentences": [], "labels": [], "audio": 0})
                    rec["sentences"].append(payload.get("display_text", ""))
                    rec["labels"].append(payload.get("lang"))
                elif data.get("type") == "error":
                    print(f"  !! error: {payload}")
                elif data.get("type") == "state" and payload.get("phase") == "idle":
                    idle.set()

        reader_task = asyncio.create_task(reader())
        await asyncio.sleep(1.0)

        for i, (expected, text) in enumerate(TURNS, start=1):
            idle.clear()
            await ws.send(json.dumps({
                "type": "text_input",
                "id": f"t{i}",
                "ts": int(time.time() * 1000),
                "turn_no": None,
                "payload": {"text": text},
            }))
            try:
                await asyncio.wait_for(idle.wait(), timeout=60)
            except asyncio.TimeoutError:
                print(f"turn {i}: TIMEOUT")
            await asyncio.sleep(1.0)

            rec = seen.get(i, {"sentences": [], "labels": [], "audio": 0})
            reply = " ".join(rec["sentences"])
            written = detect_lang(reply)
            label = rec["labels"][0] if rec["labels"] else None
            ok = "OK " if (label == expected and written == expected) else "BAD"
            print(
                f"[{ok}] turn {i} ask={expected} | label={label} written={written} "
                f"audio={rec['audio']}B\n       in : {text}\n       out: {reply}"
            )

        reader_task.cancel()


if __name__ == "__main__":
    asyncio.run(main())

"""ที่เก็บบันทึกการสนทนา

บน Render ระบบไฟล์เป็นแบบชั่วคราว (ephemeral) ทุกครั้งที่ deploy หรือเครื่องรีสตาร์ท
ไฟล์ที่เขียนไว้จะหายหมด จึงต้องเก็บลง MongoDB Atlas แทน

ถ้าไม่ได้ตั้ง MONGODB_URI ไว้ จะถอยกลับไปเขียนไฟล์เหมือนเดิม
เพื่อให้รันบนเครื่องตัวเองได้โดยไม่ต้องมีฐานข้อมูล
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timezone
from typing import Any

from .config import LOG_DIR, TRANSCRIPT_DIR, settings

log = logging.getLogger(__name__)


class Store:
    """เก็บบันทึกลง MongoDB ถ้ามี ไม่มีก็เก็บลงไฟล์"""

    def __init__(self) -> None:
        self._client: Any = None
        self._calls: Any = None

    @property
    def backend(self) -> str:
        return "mongodb" if self._calls is not None else "files"

    async def connect(self) -> None:
        if not settings.mongodb_uri:
            log.info("ไม่ได้ตั้ง MONGODB_URI จะเก็บบันทึกลงไฟล์แทน")
            return
        try:
            from pymongo import AsyncMongoClient

            self._client = AsyncMongoClient(
                settings.mongodb_uri,
                serverSelectionTimeoutMS=8000,
                appname="bmkode-voice",
            )
            await self._client.admin.command("ping")
            db = self._client[settings.mongodb_db]
            self._calls = db["calls"]
            await self._calls.create_index("started_at")
            await self._calls.create_index("persona")
            log.info("ต่อ MongoDB สำเร็จ ฐานข้อมูล=%s", settings.mongodb_db)
        except Exception:
            # ต่อฐานข้อมูลไม่ได้ต้องไม่ทำให้บริการล่ม ถอยไปใช้ไฟล์แทน
            log.exception("ต่อ MongoDB ไม่สำเร็จ จะเก็บบันทึกลงไฟล์แทน")
            self._client = None
            self._calls = None

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()
            self._client = None
            self._calls = None

    async def save_call(
        self, summary: dict, prompt: str, transcript: list[dict]
    ) -> None:
        record = {
            **summary,
            "started_at": datetime.now(timezone.utc),
            "prompt": prompt,
            "transcript": transcript,
        }
        if self._calls is not None:
            try:
                await self._calls.insert_one(record)
                return
            except Exception:
                log.exception("บันทึกลง MongoDB ไม่สำเร็จ จะเขียนลงไฟล์แทน")
        self._save_to_files(record)

    async def recent_calls(self, limit: int = 20) -> list[dict]:
        if self._calls is None:
            return []
        cursor = self._calls.find(
            {}, {"transcript": 0, "prompt": 0, "_id": 0}
        ).sort("started_at", -1).limit(limit)
        out = []
        async for doc in cursor:
            if isinstance(doc.get("started_at"), datetime):
                doc["started_at"] = doc["started_at"].isoformat()
            out.append(doc)
        return out

    @staticmethod
    def _save_to_files(record: dict) -> None:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        line = {k: v for k, v in record.items() if k not in ("transcript", "prompt")}
        line["started_at"] = str(line.get("started_at", ""))
        path = LOG_DIR / f"sessions-{date.today():%Y-%m}.jsonl"
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")

        if record.get("transcript"):
            TRANSCRIPT_DIR.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            name = f"{stamp}-{record.get('persona', 'unknown')}.json"
            (TRANSCRIPT_DIR / name).write_text(
                json.dumps(record, ensure_ascii=False, indent=2, default=str),
                encoding="utf-8",
            )


store = Store()

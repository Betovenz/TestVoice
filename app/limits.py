"""กันค่าใช้จ่ายบานปลาย และเก็บ log การใช้งาน

ค่าใช้จ่ายปกติของ Sandbox ต่ำมาก ตัวที่อันตรายจริงคือลิงก์เดโมสาธารณะ
ที่ไม่มีการจำกัด ไฟล์นี้คือด่านหน้า
"""

from __future__ import annotations

import json
import threading
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

from .config import (
    LOG_DIR,
    PRICE_AUDIO_IN_PER_MIN,
    PRICE_AUDIO_OUT_PER_MIN,
    USD_TO_THB,
    settings,
)


class Guard:
    """นับสายที่กำลังคุยอยู่ และจำนวนครั้งต่อ IP ต่อวัน"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active = 0
        self._day = date.today()
        self._per_ip: dict[str, int] = defaultdict(int)

    def _roll_day(self) -> None:
        today = date.today()
        if today != self._day:
            self._day = today
            self._per_ip.clear()

    def acquire(self, ip: str) -> str | None:
        """คืน None ถ้าผ่าน หรือคืนข้อความบอกเหตุผลถ้าไม่ผ่าน"""
        with self._lock:
            self._roll_day()
            if self._active >= settings.max_concurrent_sessions:
                return (
                    f"ตอนนี้มีคนทดสอบอยู่ {self._active} สายพร้อมกันแล้ว "
                    "รอสักครู่แล้วลองใหม่นะครับ"
                )
            if self._per_ip[ip] >= settings.max_sessions_per_ip_per_day:
                return (
                    f"วันนี้ทดสอบครบ {settings.max_sessions_per_ip_per_day} ครั้งแล้ว "
                    "พรุ่งนี้ค่อยมาใหม่นะครับ"
                )
            self._active += 1
            self._per_ip[ip] += 1
            return None

    def release(self) -> None:
        with self._lock:
            self._active = max(0, self._active - 1)

    @property
    def active(self) -> int:
        return self._active


guard = Guard()


def estimate_cost(audio_in_seconds: float, audio_out_seconds: float) -> dict:
    """ประมาณค่าใช้จ่ายตามราคา Paid Tier

    บน free tier จะไม่ถูกเรียกเก็บ แต่แสดงไว้ให้เห็นว่าถ้าขึ้น production จะเท่าไหร่
    """
    usd = (
        audio_in_seconds / 60 * PRICE_AUDIO_IN_PER_MIN
        + audio_out_seconds / 60 * PRICE_AUDIO_OUT_PER_MIN
    )
    return {
        "audio_in_seconds": round(audio_in_seconds, 1),
        "audio_out_seconds": round(audio_out_seconds, 1),
        "usd": round(usd, 5),
        "thb": round(usd * USD_TO_THB, 3),
    }


def log_session(record: dict) -> None:
    """เขียน log สรุปหนึ่งบรรทัดต่อหนึ่งสาย (JSONL)"""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    record = {"ts": datetime.now(timezone.utc).isoformat(), **record}
    path = LOG_DIR / f"sessions-{date.today():%Y-%m}.jsonl"
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")

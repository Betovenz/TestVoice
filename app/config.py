"""ค่าตั้งต้นทั้งหมดของระบบ อ่านจาก .env"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

# Gemini Live รับเสียงเข้าที่ 16 kHz และส่งเสียงออกที่ 24 kHz (PCM 16-bit mono)
INPUT_SAMPLE_RATE = 16_000
OUTPUT_SAMPLE_RATE = 24_000

# ราคา Paid Tier ของ gemini-3.1-flash-live-preview (USD ต่อนาที) ใช้ประมาณค่าใช้จ่าย
# free tier ไม่เสียเงิน แต่แสดงไว้ให้เห็นว่า "ถ้าจ่ายจะเท่าไหร่" เพื่อวางแผนตอนขึ้นจริง
PRICE_AUDIO_IN_PER_MIN = 0.005
PRICE_AUDIO_OUT_PER_MIN = 0.018
USD_TO_THB = 33.0


# โหมดจัดการอายุของสาย
#
# Live API จำกัดสายเสียงไว้ราว 15 นาที และการเชื่อมต่อหนึ่งเส้นอยู่ได้ราว 10 นาที
# เพดานนี้ใช้กับทุก tier ไม่ใช่แค่ free tier
#   context_window_compression  บีบบทสนทนาเก่าทิ้งแบบ sliding window -> คุยยาวเกินเพดานได้
#                               แลกกับการที่บอทเริ่มลืมช่วงต้นสาย
#   session_resumption          ขอ handle ไว้ต่อสายกลับเมื่อการเชื่อมต่อหลุด
#                               ไม่ทำให้ลืมอะไร ไม่มีข้อเสีย
SESSION_MODES: list[dict] = [
    {
        "key": "off",
        "label": "ปิดทั้งสอง — จำครบทุกคำ แต่สายตายราวนาทีที่ 10",
        "compression": False,
        "resumption": False,
    },
    {
        "key": "resume",
        "label": "ต่อสายอัตโนมัติ — จำครบ และกู้สายคืนเมื่อหลุด",
        "compression": False,
        "resumption": True,
    },
    {
        "key": "compress",
        "label": "บีบความจำ — คุยยาวได้ แต่ลืมช่วงต้นสาย",
        "compression": True,
        "resumption": False,
    },
    {
        "key": "both",
        "label": "เปิดทั้งสอง — คุยยาวที่สุด (แนะนำสำหรับเพื่อนช่วยคุย)",
        "compression": True,
        "resumption": True,
    },
]

SESSION_MODE_BY_KEY = {m["key"]: m for m in SESSION_MODES}
DEFAULT_SESSION_MODE = "off"


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, "") or default)
    except ValueError:
        return default


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    # repr=False กัน secret หลุดเข้า traceback และ log
    api_key: str = field(repr=False)
    model: str
    access_code: str = field(repr=False)
    max_session_seconds: int
    max_sessions_per_ip_per_day: int
    max_concurrent_sessions: int
    mongodb_uri: str = field(repr=False)  # มีรหัสผ่านฐานข้อมูลอยู่ข้างใน
    mongodb_db: str
    # หน้า /test เป็นหน้าสาธารณะ ห้ามให้ผู้ใช้ส่ง prompt ของตัวเองเข้ามา
    # ไม่งั้นใครก็สวมรอยใช้ API key ของเราทำอะไรก็ได้
    allow_custom_prompt: bool
    public_persona: str
    # รหัสผ่านหน้า /test สาธารณะ แยกจากรหัสของหน้า sandbox
    test_access_code: str = field(repr=False)
    # ตั้งค่าตอน deploy สาธารณะ ให้ / เด้งไปหน้า test แทนหน้า sandbox
    public_landing: str
    # บน Render มี proxy คั่นอยู่ ws.client.host จะเป็น IP ของ proxy ทุกคน
    # ทำให้การจำกัดต่อ IP ใช้ไม่ได้ ต้องอ่าน X-Forwarded-For แทน
    trust_proxy: bool

    @property
    def configured(self) -> bool:
        return bool(self.api_key)


settings = Settings(
    api_key=os.getenv("GOOGLE_API_KEY", "").strip(),
    model=os.getenv("GEMINI_LIVE_MODEL", "gemini-3.1-flash-live-preview").strip(),
    access_code=os.getenv("DEMO_ACCESS_CODE", "").strip(),
    max_session_seconds=_int("MAX_SESSION_SECONDS", 300),
    max_sessions_per_ip_per_day=_int("MAX_SESSIONS_PER_IP_PER_DAY", 30),
    max_concurrent_sessions=_int("MAX_CONCURRENT_SESSIONS", 3),
    mongodb_uri=os.getenv("MONGODB_URI", "").strip(),
    mongodb_db=os.getenv("MONGODB_DB", "bmkode_voice").strip() or "bmkode_voice",
    allow_custom_prompt=_bool("ALLOW_CUSTOM_PROMPT", True),
    public_persona=os.getenv("PUBLIC_PERSONA", "companion").strip() or "companion",
    test_access_code=os.getenv("TEST_ACCESS_CODE", "bkodetest").strip(),
    public_landing=os.getenv("PUBLIC_LANDING", "").strip(),
    trust_proxy=_bool("TRUST_PROXY", False),
)

# ข้อความบนหน้า test สาธารณะ
BRAND_TITLE = "BMKODE Test"
BRAND_SUBTITLE = "ระบบตอบกลับ AI ช่วยตอบกลับอัตโนมัติ"

LOG_DIR = BASE_DIR / "logs"
TRANSCRIPT_DIR = BASE_DIR / "data" / "transcripts"

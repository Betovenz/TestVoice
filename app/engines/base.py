"""สัญญากลางของ "เครื่องยนต์เสียง"

เฟส 0 มี GeminiLiveEngine ตัวเดียว
เฟส 3 จะเพิ่ม PipelineEngine (Google STT -> Gemini Flash -> Google TTS) มาแข่ง
โค้ดส่วนที่เหลือคุยกับ interface นี้เท่านั้น จึงสลับเครื่องยนต์ได้โดยไม่ต้องรื้อ
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import AsyncIterator, Protocol, runtime_checkable


@dataclass(frozen=True)
class EngineEvent:
    """เหตุการณ์ที่เครื่องยนต์ส่งกลับมา

    type:
        ready            เชื่อมต่อสำเร็จ พร้อมคุย
        audio            เสียงบอท (PCM16 mono ที่ OUTPUT_SAMPLE_RATE) อยู่ในฟิลด์ audio
        user_partial     ข้อความที่ถอดจากเสียงผู้ใช้ ยังไม่จบประโยค
        user_final       ข้อความที่ถอดจากเสียงผู้ใช้ จบประโยคแล้ว
        bot_text         ข้อความที่บอทกำลังพูด
        interrupted      ผู้ใช้พูดแทรก -> ต้องหยุดเล่นเสียงที่ค้างในคิวทันที
        turn_complete    บอทพูดจบตา
        usage            จำนวน token ที่ใช้ (เอาไว้คิดค่าใช้จ่าย)
        error            มีปัญหา
    """

    type: str
    data: dict = field(default_factory=dict)
    audio: bytes | None = None


@runtime_checkable
class VoiceEngine(Protocol):
    """เครื่องยนต์เสียงแบบสองทาง ใช้เป็น async context manager"""

    async def __aenter__(self) -> "VoiceEngine": ...

    async def __aexit__(self, *exc_info) -> None: ...

    async def send_audio(self, pcm: bytes) -> None:
        """ส่งเสียงผู้ใช้เข้าไป (PCM16 mono ที่ INPUT_SAMPLE_RATE)"""
        ...

    async def send_text(self, text: str) -> None:
        """ส่งข้อความเข้าไปเสมือนผู้ใช้พูด ใช้ตอนจำลองการกดปุ่ม DTMF"""
        ...

    def events(self) -> AsyncIterator[EngineEvent]:
        """สตรีมเหตุการณ์ที่ออกจากเครื่องยนต์"""
        ...

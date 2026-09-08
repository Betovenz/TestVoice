"""เครื่องยนต์เสียงที่ใช้ Gemini Live API (native audio สองทาง)

ข้อมูลจำเพาะที่ยืนยันกับ google-genai 2.22.0 แล้ว:
  - เสียงเข้า  PCM16 mono 16 kHz  ส่งด้วย send_realtime_input(audio=Blob(...))
  - เสียงออก  PCM16 mono 24 kHz  มาใน server_content.model_turn.parts[].inline_data
  - VAD และ barge-in ทำงานฝั่งเซิร์ฟเวอร์ให้อยู่แล้ว
"""

from __future__ import annotations

import asyncio
import logging
from typing import AsyncIterator

from google import genai
from google.genai import types
from websockets.exceptions import ConnectionClosed

from ..config import INPUT_SAMPLE_RATE
from .base import EngineEvent

log = logging.getLogger(__name__)

# ข้อผิดพลาดที่แปลว่า "สายถูกวางแล้ว" ซึ่งเป็นการจบตามปกติ ไม่ใช่ความผิดพลาด
_CLOSED_ERRORS = (ConnectionClosed, ConnectionError, asyncio.CancelledError)


class GeminiLiveEngine:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        system_prompt: str,
        voice: str,
        language_code: str = "th-TH",
        temperature: float = 0.8,
        compression: bool = False,
        resumption: bool = False,
    ) -> None:
        self._client = genai.Client(api_key=api_key)
        self._model = model
        self._compression = compression
        self._resumption = resumption
        self._handle: str | None = None      # ตั๋วสำหรับต่อสายกลับ อายุ 2 ชั่วโมง
        self._closing = False                # True เมื่อวางสายเอง จะได้ไม่ต่อกลับ
        self._reconnect_wanted = False       # ตั้งเมื่อเซิร์ฟเวอร์ส่ง go_away มา
        self._base = dict(
            response_modalities=["AUDIO"],
            temperature=temperature,
            system_instruction=types.Content(
                role="user", parts=[types.Part(text=system_prompt)]
            ),
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)
                ),
                language_code=language_code,
            ),
            # เปิด transcript ทั้งสองทาง เพื่อให้แผง debug เห็นว่า
            # "AI ได้ยินว่าอะไร" เทียบกับ "AI พูดว่าอะไร"
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            realtime_input_config=types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(
                    # คนไทยเว้นจังหวะกลางประโยคบ่อย ตั้งไว้สูงกว่าค่า default
                    # กันบอทชิงพูดตัดตอนที่ลูกค้ายังคิดอยู่
                    silence_duration_ms=800,
                    prefix_padding_ms=300,
                )
            ),
        )
        self._cm = None
        self._session = None

    def _build_config(self) -> types.LiveConnectConfig:
        extra: dict = {}
        if self._compression:
            # sliding_window ค่าว่างคือให้ Google เลือกขนาดหน้าต่างเอง
            extra["context_window_compression"] = types.ContextWindowCompressionConfig(
                sliding_window=types.SlidingWindow()
            )
        if self._resumption:
            extra["session_resumption"] = types.SessionResumptionConfig(
                handle=self._handle
            )
        return types.LiveConnectConfig(**self._base, **extra)

    async def _open(self) -> None:
        self._cm = self._client.aio.live.connect(
            model=self._model, config=self._build_config()
        )
        self._session = await self._cm.__aenter__()

    async def _shutdown(self, *exc_info) -> None:
        if self._cm is None:
            return
        try:
            await self._cm.__aexit__(*exc_info)
        except Exception:  # การปิดสายไม่ควรทำให้ request พัง
            log.debug("ปิด session ของ Gemini Live ไม่สำเร็จ", exc_info=True)
        finally:
            self._cm = None
            self._session = None

    async def _reconnect(self) -> bool:
        """ต่อสายกลับด้วย handle เดิม เพื่อให้บทสนทนาเดินต่อจากจุดที่ค้างไว้"""
        await self._shutdown(None, None, None)
        for attempt in range(3):
            try:
                await self._open()
                log.info("ต่อสายกลับสำเร็จ (ครั้งที่ %d)", attempt + 1)
                return True
            except Exception:
                log.warning("ต่อสายกลับไม่สำเร็จ ครั้งที่ %d", attempt + 1, exc_info=True)
                await asyncio.sleep(0.5 * (attempt + 1))
        return False

    async def __aenter__(self) -> "GeminiLiveEngine":
        await self._open()
        return self

    async def __aexit__(self, *exc_info) -> None:
        self._closing = True
        await self._shutdown(*exc_info)

    async def send_audio(self, pcm: bytes) -> None:
        if self._session is None:
            return
        await self._session.send_realtime_input(
            audio=types.Blob(data=pcm, mime_type=f"audio/pcm;rate={INPUT_SAMPLE_RATE}")
        )

    async def send_text(self, text: str) -> None:
        if self._session is None:
            return
        await self._session.send_realtime_input(text=text)

    async def events(self) -> AsyncIterator[EngineEvent]:
        if self._session is None:
            raise RuntimeError("ต้องเข้า context manager ก่อนเรียก events()")

        # google-genai 2.22.0 ไม่ได้ส่ง setup_complete ออกมาให้ ถ้ารอ event นั้น
        # หน้าเว็บจะค้างอยู่ที่ "กำลังต่อสาย..." ตลอดกาล
        # ตอนมาถึงบรรทัดนี้ __aenter__ ต่อ session สำเร็จแล้ว จึงถือว่าพร้อมได้เลย
        yield EngineEvent("ready")

        # สำคัญ: receive() ปิดตัวเองทุกครั้งที่บอทพูดจบหนึ่งตา ไม่ได้สตรีมยาวตลอดสาย
        # ต้องเรียกใหม่ทุกตา ไม่งั้นบอทจะพูดได้แค่ประโยคเดียวแล้วสายตายทันที
        while True:
            try:
                async for event in self._receive_one_turn():
                    yield event
            except _CLOSED_ERRORS:
                # สายหลุดกลางคัน ถ้าเปิด resumption ไว้และมี handle ก็ต่อกลับได้
                if self._closing or not self._resumption or not self._handle:
                    return
                if not await self._reconnect():
                    yield EngineEvent(
                        "error", {"message": "สายหลุดและต่อกลับไม่สำเร็จ"}
                    )
                    return
                yield EngineEvent("reconnected")
                continue

            # เซิร์ฟเวอร์แจ้งล่วงหน้าว่าจะปิดการเชื่อมต่อ -> ชิงต่อกลับตอนจบตาพูด
            # จะได้ไม่ตัดกลางประโยค
            if self._reconnect_wanted:
                self._reconnect_wanted = False
                if await self._reconnect():
                    yield EngineEvent("reconnected")
                else:
                    yield EngineEvent(
                        "error", {"message": "สายหลุดและต่อกลับไม่สำเร็จ"}
                    )
                    return

    async def _receive_one_turn(self) -> AsyncIterator[EngineEvent]:
        """แปลงข้อความดิบของหนึ่งตาพูดให้เป็น EngineEvent"""
        async for msg in self._session.receive():
            sc = msg.server_content
            if sc is not None:
                # ลูกค้าพูดแทรก -> ต้องเคลียร์คิวเสียงบอทที่ค้างอยู่ทันที
                # ถ้าไม่ทำ บอทจะพูดต่อทับเสียงลูกค้า ฟังแล้วเหมือนสายเสีย
                if sc.interrupted:
                    yield EngineEvent("interrupted")

                if sc.interim_input_transcription is not None:
                    text = sc.interim_input_transcription.text or ""
                    if text:
                        yield EngineEvent("user_partial", {"text": text})

                if sc.input_transcription is not None:
                    text = sc.input_transcription.text or ""
                    if text:
                        yield EngineEvent("user_final", {"text": text})

                if sc.output_transcription is not None:
                    text = sc.output_transcription.text or ""
                    if text:
                        yield EngineEvent("bot_text", {"text": text})

                if sc.model_turn is not None:
                    for part in sc.model_turn.parts or []:
                        blob = part.inline_data
                        if blob is not None and blob.data:
                            yield EngineEvent("audio", audio=blob.data)

                if sc.turn_complete:
                    yield EngineEvent("turn_complete")

            if msg.usage_metadata is not None:
                um = msg.usage_metadata
                yield EngineEvent(
                    "usage",
                    {
                        "prompt_tokens": um.prompt_token_count or 0,
                        "response_tokens": um.response_token_count or 0,
                        "total_tokens": um.total_token_count or 0,
                    },
                )

            # Google ส่ง handle มาให้เสมอแม้เราไม่ได้ขอ เก็บเฉพาะตอนที่ตั้งใจจะใช้
            # จะได้ไม่มี handle ค้างอยู่ในโหมดที่ผู้ใช้เลือก "ปิด" ไว้
            if self._resumption and msg.session_resumption_update is not None:
                upd = msg.session_resumption_update
                if upd.resumable and upd.new_handle:
                    self._handle = upd.new_handle

            if msg.go_away is not None:
                left = msg.go_away.time_left
                if self._resumption:
                    log.info("เซิร์ฟเวอร์จะปิดการเชื่อมต่อในอีก %s จะต่อกลับให้", left)
                    self._reconnect_wanted = True
                else:
                    yield EngineEvent(
                        "error",
                        {
                            "message": f"เซิร์ฟเวอร์ของ Gemini จะปิดการเชื่อมต่อในอีก {left} "
                            "(เปิดโหมดต่อสายอัตโนมัติเพื่อกู้สายคืน)"
                        },
                    )

            # เฟส 1: msg.tool_call จะเข้ามาตรงนี้ (submit_answer / end_call)
            # แล้วส่งผลกลับด้วย session.send_tool_response(...)

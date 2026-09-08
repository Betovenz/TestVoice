"""Voice Sandbox - เดโมคุยเสียงกับ AI ตามบทบาทที่กำหนดเอง (เฟส 0)

สถาปัตยกรรม:
    Browser (ไมค์/ลำโพง) --WebSocket--> FastAPI --> VoiceEngine --> Gemini Live

เบราว์เซอร์ในที่นี้คือ "ท่อเสียง" ท่อหนึ่งเท่านั้น
เฟส 4 จะเพิ่มท่อโทรศัพท์จริงเข้ามาโดยที่ VoiceEngine ไม่ต้องแก้เลย
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import sys
import time
from contextlib import asynccontextmanager

from fastapi import Body, FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .audio import PhoneLine, bytes_to_pcm16, pcm16_to_bytes
from .config import (
    BASE_DIR,
    BRAND_SUBTITLE,
    BRAND_TITLE,
    DEFAULT_SESSION_MODE,
    INPUT_SAMPLE_RATE,
    OUTPUT_SAMPLE_RATE,
    SESSION_MODE_BY_KEY,
    SESSION_MODES,
    settings,
)
from .engines.gemini_live import GeminiLiveEngine
from .limits import estimate_cost, guard
from .personas import DEFAULT_VOICE, PERSONA_BY_KEY, VOICES, as_json
from .store import store

# console ของ Windows ใช้ cp874/cp1252 เป็นค่าเริ่มต้น ซึ่งพิมพ์ log ภาษาไทยไม่ได้
# ต้องบังคับเป็น UTF-8 ไม่งั้น log ทุกบรรทัดจะโยน UnicodeEncodeError
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s  %(levelname)-7s %(name)s  %(message)s"
)
log = logging.getLogger("sandbox")

STATIC_DIR = BASE_DIR / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await store.connect()
    log.info("ที่เก็บบันทึก: %s", store.backend)
    yield
    await store.close()


app = FastAPI(
    title="Voice Sandbox", docs_url=None, redoc_url=None, lifespan=lifespan
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

TEST_DIR = STATIC_DIR / "test"


def client_ip(ws: WebSocket) -> str:
    """IP จริงของผู้ใช้ บน Render ต้องอ่านจาก X-Forwarded-For ไม่งั้นทุกคนจะเป็น IP เดียวกัน"""
    if settings.trust_proxy:
        fwd = ws.headers.get("x-forwarded-for", "")
        if fwd:
            return fwd.split(",")[0].strip()
    return ws.client.host if ws.client else "unknown"


def hash_ip(ip: str) -> str:
    """เก็บเป็นค่าแฮชแทน IP ดิบ เพราะ IP ถือเป็นข้อมูลส่วนบุคคลตาม PDPA"""
    return hashlib.sha256(f"bmkode:{ip}".encode()).hexdigest()[:16]


@app.get("/")
async def index():
    # ตอน deploy สาธารณะ หน้า sandbox ใช้ไม่ได้อยู่แล้ว (ALLOW_CUSTOM_PROMPT=false)
    # จึงเด้งไปหน้า test แทน ไม่ให้ผู้ใช้เจอหน้าที่กดแล้วไม่ทำงาน
    if settings.public_landing:
        return RedirectResponse(settings.public_landing, status_code=307)
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/healthz")
async def healthz() -> JSONResponse:
    return JSONResponse({"ok": True, "store": store.backend})


@app.get("/test")
async def test_page() -> FileResponse:
    return FileResponse(TEST_DIR / "index.html")


@app.get("/test/{ui}")
async def test_legacy(ui: str) -> RedirectResponse:
    """เคยมีหลายหน้าตาให้เลือก ตอนนี้เหลือแบบเดียว ลิงก์เก่าจึงพามาหน้าเดียวกัน"""
    return RedirectResponse("/test", status_code=308)


@app.post("/api/test-auth")
async def api_test_auth(payload: dict = Body(default={})) -> JSONResponse:
    """ตรวจรหัสผ่านให้หน้าจอ ตัวบังคับจริงอยู่ที่ WebSocket อีกชั้น"""
    ok = str(payload.get("code", "")) == settings.test_access_code
    return JSONResponse({"ok": ok}, status_code=200 if ok else 401)


@app.get("/api/test-config")
async def api_test_config() -> JSONResponse:
    persona = PERSONA_BY_KEY.get(settings.public_persona)
    return JSONResponse(
        {
            "title": BRAND_TITLE,
            "subtitle": BRAND_SUBTITLE,
            "personaLabel": persona.label if persona else settings.public_persona,
            "maxSessionSeconds": settings.max_session_seconds,
            "apiKeyConfigured": settings.configured,
            "requiresCode": bool(settings.test_access_code),
        }
    )


@app.get("/api/config")
async def api_config() -> JSONResponse:
    return JSONResponse(
        {
            "personas": as_json(),
            "voices": VOICES,
            "defaultVoice": DEFAULT_VOICE,
            "sessionModes": SESSION_MODES,
            "defaultSessionMode": DEFAULT_SESSION_MODE,
            "inputSampleRate": INPUT_SAMPLE_RATE,
            "outputSampleRate": OUTPUT_SAMPLE_RATE,
            "maxSessionSeconds": settings.max_session_seconds,
            "requiresAccessCode": bool(settings.access_code),
            "apiKeyConfigured": settings.configured,
            "model": settings.model,
        }
    )


# --------------------------------------------------------------------- WS


@app.websocket("/ws/session")
async def ws_session(ws: WebSocket) -> None:
    await ws.accept()
    ip = client_ip(ws)

    if not settings.configured:
        await ws.send_json(
            {
                "type": "error",
                "message": "ยังไม่ได้ตั้งค่า GOOGLE_API_KEY ในไฟล์ .env "
                "ขอ key ฟรีได้ที่ https://aistudio.google.com/apikey",
            }
        )
        await ws.close()
        return

    try:
        start = await asyncio.wait_for(ws.receive_json(), timeout=20)
    except (asyncio.TimeoutError, WebSocketDisconnect, json.JSONDecodeError):
        await ws.close()
        return

    if settings.access_code and start.get("accessCode", "") != settings.access_code:
        await ws.send_json({"type": "error", "message": "รหัสผ่านไม่ถูกต้อง"})
        await ws.close()
        return

    if (reason := guard.acquire(ip)) is not None:
        await ws.send_json({"type": "error", "message": reason})
        await ws.close()
        return

    # หน้า /test สาธารณะจะส่งมาแค่ preset ชื่อบทบาท ตัว prompt จริงอยู่ฝั่งเซิร์ฟเวอร์
    # ผู้ใช้จึงสั่ง AI ให้ทำอย่างอื่นไม่ได้ และสวมรอยใช้ API key เราไม่ได้
    preset_key = (start.get("preset") or "").strip()
    preset = PERSONA_BY_KEY.get(preset_key) if preset_key else None

    if preset is not None:
        # เช็คซ้ำฝั่งเซิร์ฟเวอร์ กันคนต่อ WebSocket ตรงโดยข้ามหน้าจอ
        if settings.test_access_code and str(
            start.get("accessCode", "")
        ) != settings.test_access_code:
            await ws.send_json({"type": "error", "message": "รหัสผ่านไม่ถูกต้อง"})
            guard.release()
            await ws.close()
            return
        prompt = preset.prompt
        voice = start.get("voice") or preset.voice
        persona_key = preset.key
    elif settings.allow_custom_prompt:
        prompt = (start.get("prompt") or "").strip()
        voice = start.get("voice") or DEFAULT_VOICE
        persona_key = start.get("personaKey") or "custom"
    else:
        await ws.send_json(
            {"type": "error", "message": "เซิร์ฟเวอร์นี้รับเฉพาะบทบาทที่กำหนดไว้แล้ว"}
        )
        guard.release()
        await ws.close()
        return

    phone_mode = bool(start.get("phoneMode"))
    mode = SESSION_MODE_BY_KEY.get(
        start.get("sessionMode") or DEFAULT_SESSION_MODE,
        SESSION_MODE_BY_KEY[DEFAULT_SESSION_MODE],
    )

    if not prompt:
        await ws.send_json({"type": "error", "message": "ยังไม่ได้ใส่บทบาทให้ AI"})
        guard.release()
        await ws.close()
        return

    # PhoneLine คนละตัวสำหรับสองทิศทาง เพราะแต่ละตัวจำ state ฟิลเตอร์ของตัวเอง
    phone_in = PhoneLine(INPUT_SAMPLE_RATE) if phone_mode else None
    phone_out = PhoneLine(OUTPUT_SAMPLE_RATE) if phone_mode else None

    stats = {"in_seconds": 0.0, "out_seconds": 0.0, "tokens": 0}
    transcript: list[dict] = []
    started = time.monotonic()

    log.info(
        "เริ่มสาย ip=%s persona=%s voice=%s phone=%s mode=%s",
        ip, persona_key, voice, phone_mode, mode["key"],
    )

    try:
        async with GeminiLiveEngine(
            api_key=settings.api_key,
            model=settings.model,
            system_prompt=prompt,
            voice=voice,
            compression=mode["compression"],
            resumption=mode["resumption"],
        ) as engine:

            async def pump_browser_to_engine() -> None:
                while True:
                    msg = await ws.receive()
                    if msg["type"] == "websocket.disconnect":
                        return
                    raw = msg.get("bytes")
                    if raw:
                        pcm = bytes_to_pcm16(raw)
                        stats["in_seconds"] += len(pcm) / INPUT_SAMPLE_RATE
                        if phone_in is not None:
                            pcm = phone_in.process(pcm)
                            if pcm.size == 0:
                                continue
                        await engine.send_audio(pcm16_to_bytes(pcm))
                        continue
                    text = msg.get("text")
                    if not text:
                        continue
                    data = json.loads(text)
                    kind = data.get("type")
                    if kind == "dtmf":
                        digit = str(data.get("digit", ""))[:1]
                        if digit:
                            transcript.append({"role": "user", "text": f"[กด {digit}]"})
                            await engine.send_text(
                                f"(ลูกค้ากดปุ่มหมายเลข {digit} บนแป้นโทรศัพท์)"
                            )
                    elif kind == "stop":
                        return

            async def pump_engine_to_browser() -> None:
                async for ev in engine.events():
                    if ev.type == "audio" and ev.audio:
                        pcm = bytes_to_pcm16(ev.audio)
                        stats["out_seconds"] += len(pcm) / OUTPUT_SAMPLE_RATE
                        if phone_out is not None:
                            pcm = phone_out.process(pcm)
                            if pcm.size == 0:
                                continue
                        await ws.send_bytes(pcm16_to_bytes(pcm))
                        continue

                    if ev.type == "usage":
                        stats["tokens"] = ev.data.get("total_tokens", stats["tokens"])
                    elif ev.type == "user_final":
                        transcript.append({"role": "user", "text": ev.data["text"]})
                    elif ev.type == "bot_text":
                        transcript.append({"role": "bot", "text": ev.data["text"]})

                    await ws.send_json({"type": ev.type, **ev.data})

            async def session_timer() -> None:
                await asyncio.sleep(settings.max_session_seconds)
                await ws.send_json(
                    {
                        "type": "closing",
                        "message": (
                            f"ครบเวลา {settings.max_session_seconds} วินาทีแล้ว "
                            "ตัดสายอัตโนมัติ"
                        ),
                    }
                )

            coros = (pump_browser_to_engine, pump_engine_to_browser, session_timer)
            tasks = [asyncio.create_task(c()) for c in coros]
            done, pending = await asyncio.wait(
                tasks, return_when=asyncio.FIRST_COMPLETED
            )
            for t in pending:
                t.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            for t in done:
                exc = t.exception()
                if exc is not None and not isinstance(exc, WebSocketDisconnect):
                    raise exc

    except WebSocketDisconnect:
        pass
    except Exception as exc:  # อยากให้ผู้ใช้เห็นสาเหตุจริงบนหน้าจอ ไม่ใช่แค่ 500
        log.exception("สายล่ม")
        try:
            await ws.send_json(
                {"type": "error", "message": f"{type(exc).__name__}: {exc}"}
            )
        except Exception:
            pass
    finally:
        guard.release()
        cost = estimate_cost(stats["in_seconds"], stats["out_seconds"])
        summary = {
            "ip_hash": hash_ip(ip),
            "persona": persona_key,
            "voice": voice,
            "phone_mode": phone_mode,
            "session_mode": mode["key"],
            "wall_seconds": round(time.monotonic() - started, 1),
            "total_tokens": stats["tokens"],
            "cost": cost,
            "turns": len(transcript),
        }
        await store.save_call(summary, prompt, transcript)
        log.info("จบสาย %s", json.dumps(cost, ensure_ascii=False))
        try:
            await ws.send_json({"type": "summary", **summary})
            await ws.close()
        except Exception:
            pass

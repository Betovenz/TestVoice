"""ทดสอบโมดูลจำลองเสียงโทรศัพท์

โมดูลนี้เขียน G.711 μ-law เอง (เพราะ Python 3.13 ถอด audioop ออก)
ซึ่งเป็นโค้ดที่พังแบบเงียบ ๆ ได้ง่าย — ตอนพัฒนาเจอบั๊กตาราง exponent
ที่ทำให้เสียงเพี้ยน 51% แต่โปรแกรมไม่ error เลย จึงต้องมีเทสคุมไว้
"""

from __future__ import annotations

import numpy as np
import pytest

from app.audio import PhoneLine, mulaw_to_pcm16, pcm16_to_mulaw

RATES = (16_000, 24_000)


def rms(a: np.ndarray) -> float:
    return float(np.sqrt(np.mean(a.astype(float) ** 2)))


def tone(freq: float, rate: int, seconds: float = 1.0, amp: int = 12_000) -> np.ndarray:
    t = np.arange(int(rate * seconds)) / rate
    return (np.sin(2 * np.pi * freq * t) * amp).astype(np.int16)


# ------------------------------------------------------------------- μ-law

def test_mulaw_roundtrip_error_within_spec():
    """μ-law เป็นการบีบแบบ logarithmic ความคลาดเคลื่อนสูงสุดต้องไม่เกิน ~1.6%"""
    x = np.linspace(-32_000, 32_000, 20_000).astype(np.int16)
    y = mulaw_to_pcm16(pcm16_to_mulaw(x))
    err = np.abs(x.astype(float) - y.astype(float)).max() / 32_768
    assert err < 0.02


def test_mulaw_preserves_silence_and_sign():
    x = np.array([0, 100, -100, 30_000, -30_000], dtype=np.int16)
    y = mulaw_to_pcm16(pcm16_to_mulaw(x))
    assert y[0] == 0
    assert np.sign(y[1:]).tolist() == np.sign(x[1:]).tolist()


def test_mulaw_output_is_single_byte():
    x = np.linspace(-32_768, 32_767, 5_000).astype(np.int16)
    u = pcm16_to_mulaw(x)
    assert u.dtype == np.uint8
    assert u.min() >= 0 and u.max() <= 255


# ---------------------------------------------------------------- PhoneLine

@pytest.mark.parametrize("rate", RATES)
def test_phone_line_preserves_length(rate):
    sig = tone(1_000, rate)
    assert len(PhoneLine(rate).process(sig)) == len(sig)


@pytest.mark.parametrize("rate", RATES)
def test_phone_line_removes_frequencies_above_phone_band(rate):
    """6 kHz อยู่นอกย่านโทรศัพท์ (300–3400 Hz) ต้องถูกตัดจนแทบไม่เหลือ"""
    passed = PhoneLine(rate).process(tone(1_000, rate))
    blocked = PhoneLine(rate).process(tone(6_000, rate))
    assert rms(blocked) < rms(passed) * 0.1


@pytest.mark.parametrize("rate", RATES)
def test_phone_line_removes_frequencies_below_phone_band(rate):
    """80 Hz ต่ำกว่าย่านโทรศัพท์ ต้องถูกตัดเช่นกัน"""
    passed = PhoneLine(rate).process(tone(1_000, rate))
    blocked = PhoneLine(rate).process(tone(80, rate))
    assert rms(blocked) < rms(passed) * 0.5


def test_phone_line_streaming_matches_whole_buffer():
    """หัวใจของการสตรีม: แบ่งเป็นก้อนเล็กแล้วผลต้องเท่ากับประมวลผลทีเดียว

    ถ้าฟิลเตอร์ไม่จำ state ข้ามก้อน จะเกิดเสียง 'ป๊อก' ทุก 20 ms
    """
    rate = 16_000
    sig = tone(440, rate)
    pl = PhoneLine(rate)
    streamed = np.concatenate([pl.process(sig[i : i + 320]) for i in range(0, len(sig), 320)])
    whole = PhoneLine(rate).process(sig)
    n = min(len(streamed), len(whole))
    assert np.array_equal(streamed[:n], whole[:n])


def test_phone_line_buffers_odd_chunk_sizes():
    """ก้อนที่หารด้วย decimation factor ไม่ลงตัว ต้องไม่ทำให้ sample หาย"""
    rate = 16_000
    sig = tone(440, rate)
    pl = PhoneLine(rate)
    out = np.concatenate([pl.process(sig[i : i + 101]) for i in range(0, len(sig), 101)])
    assert abs(len(out) - len(sig)) <= 2


def test_phone_line_handles_empty_input():
    assert PhoneLine(16_000).process(np.zeros(0, dtype=np.int16)).size == 0


def test_phone_line_rejects_unsupported_rate():
    with pytest.raises(ValueError):
        PhoneLine(44_100)

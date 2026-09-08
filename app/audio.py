"""จำลองคุณภาพเสียงสายโทรศัพท์ (G.711) และแปลง PCM

ทำไมต้องมีไฟล์นี้:
    ไมค์คอมพิวเตอร์ให้เสียง 16 kHz ขึ้นไป ใส ไม่มีสัญญาณรบกวน
    แต่สายโทรศัพท์จริงคือ 8 kHz ตัดความถี่เหลือ 300-3400 Hz แล้วบีบด้วย mu-law
    ถ้าเทสแต่คุณภาพเว็บ เราจะมั่นใจเกินจริง แล้วไปพังตอนโทรจริง

หมายเหตุ: Python 3.13 ถอดโมดูล audioop ออกแล้ว จึงเขียน mu-law เองด้วย numpy
"""

from __future__ import annotations

import numpy as np
from scipy.signal import butter, lfilter

# ---------------------------------------------------------------- G.711 mu-law

_BIAS = 0x84
_CLIP = 32635

# exp_lut[i] = ตำแหน่งบิตสูงสุดของ i (ตามตาราง G.711 มาตรฐาน)
_EXP_LUT = np.zeros(256, dtype=np.int32)
_EXP_LUT[1:] = np.floor(np.log2(np.arange(1, 256))).astype(np.int32)


def pcm16_to_mulaw(pcm: np.ndarray) -> np.ndarray:
    """PCM 16-bit -> mu-law 8-bit"""
    x = pcm.astype(np.int32)
    sign = np.where(x < 0, 0x80, 0x00).astype(np.int32)
    mag = np.minimum(np.abs(x), _CLIP) + _BIAS
    exponent = _EXP_LUT[(mag >> 7) & 0xFF]
    mantissa = (mag >> (exponent + 3)) & 0x0F
    return (~(sign | (exponent << 4) | mantissa) & 0xFF).astype(np.uint8)


def mulaw_to_pcm16(u: np.ndarray) -> np.ndarray:
    """mu-law 8-bit -> PCM 16-bit"""
    v = (~u.astype(np.int32)) & 0xFF
    sign = v & 0x80
    exponent = (v >> 4) & 0x07
    mantissa = v & 0x0F
    mag = (((mantissa << 3) + _BIAS) << exponent) - _BIAS
    return np.where(sign != 0, -mag, mag).astype(np.int16)


# ------------------------------------------------------------------- ฟิลเตอร์

class _Biquad:
    """ฟิลเตอร์ Butterworth ที่จำ state ข้ามก้อนเสียงได้ (กันเสียงป๊อกที่รอยต่อ)"""

    def __init__(self, order: int, cutoff_hz: float, btype: str, fs: int) -> None:
        self.b, self.a = butter(order, cutoff_hz / (fs / 2), btype=btype)
        self.zi = np.zeros(max(len(self.a), len(self.b)) - 1)

    def __call__(self, x: np.ndarray) -> np.ndarray:
        y, self.zi = lfilter(self.b, self.a, x, zi=self.zi)
        return y


class PhoneLine:
    """บีบเสียงคุณภาพเว็บให้เหลือเท่าที่ได้ยินจริงบนสายโทรศัพท์

    สร้างคนละตัวสำหรับขาเข้า (16 kHz) และขาออก (24 kHz) เพราะแต่ละตัวจำ state ของตัวเอง
    """

    def __init__(self, sample_rate: int) -> None:
        if sample_rate % 8000 != 0:
            raise ValueError(f"รองรับเฉพาะ sample rate ที่หารด้วย 8000 ลงตัว ไม่ใช่ {sample_rate}")
        self.sample_rate = sample_rate
        self.factor = sample_rate // 8000
        self._pre_lp = _Biquad(6, 3400, "low", sample_rate)   # กัน aliasing ก่อนลดเป็น 8k
        self._hp = _Biquad(2, 300, "high", 8000)              # ตัดเบสแบบสายโทรศัพท์
        self._post_lp = _Biquad(6, 3400, "low", sample_rate)  # เกลาหลังขยายกลับ
        self._tail = np.zeros(0, dtype=np.float64)

    def process(self, pcm: np.ndarray) -> np.ndarray:
        # เก็บเศษที่หารด้วย factor ไม่ลงตัวไว้ต่อกับก้อนถัดไป
        x = np.concatenate([self._tail, pcm.astype(np.float64)])
        usable = (len(x) // self.factor) * self.factor
        self._tail = x[usable:]
        if usable == 0:
            return np.zeros(0, dtype=np.int16)

        wide = self._pre_lp(x[:usable])
        narrow = self._hp(wide[:: self.factor])
        narrow_i16 = np.clip(narrow, -32768, 32767).astype(np.int16)

        # ไป-กลับผ่าน mu-law คือจุดที่ทำให้เสียง "แตก" เหมือนโทรศัพท์จริง
        degraded = mulaw_to_pcm16(pcm16_to_mulaw(narrow_i16))

        restored = self._post_lp(np.repeat(degraded.astype(np.float64), self.factor))
        return np.clip(restored, -32768, 32767).astype(np.int16)


# ------------------------------------------------------------------ ตัวช่วยสั้น ๆ

def bytes_to_pcm16(raw: bytes) -> np.ndarray:
    return np.frombuffer(raw, dtype="<i2")


def pcm16_to_bytes(pcm: np.ndarray) -> bytes:
    return pcm.astype("<i2").tobytes()


def duration_seconds(raw: bytes, sample_rate: int) -> float:
    return len(raw) / 2 / sample_rate

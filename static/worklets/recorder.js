// จับเสียงจากไมค์แล้วแปลงเป็น PCM16 ก้อนละ 20 ms (320 sample ที่ 16 kHz)
// ก้อนเล็กแบบนี้ทำให้ barge-in ตอบสนองไว ถ้าใหญ่กว่านี้บอทจะหยุดพูดช้า
class RecorderProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this._buf = new Int16Array(320);
    this._n = 0;
    this._muted = false;
    this.port.onmessage = (e) => {
      if (e.data && e.data.type === 'mute') this._muted = !!e.data.value;
    };
  }

  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;

    for (let i = 0; i < ch.length; i++) {
      const s = this._muted ? 0 : Math.max(-1, Math.min(1, ch[i]));
      this._buf[this._n++] = s < 0 ? s * 0x8000 : s * 0x7fff;
      if (this._n === this._buf.length) {
        const chunk = this._buf.slice();
        this.port.postMessage(chunk, [chunk.buffer]);
        this._n = 0;
      }
    }
    return true;
  }
}

registerProcessor('recorder', RecorderProcessor);

// เล่นเสียงบอทแบบต่อเนื่องไม่มีรอยต่อ และ "ล้างคิวได้ทันที" ตอนลูกค้าพูดแทรก
//
// เหตุผลที่ใช้ worklet แทน AudioBufferSourceNode:
// ตอน barge-in เราต้องหยุดเสียงที่ตั้งคิวไว้แล้วให้ได้ทันที ถ้าใช้ source node
// ที่ schedule ไว้ล่วงหน้า จะต้องไล่ stop ทีละตัวและมักหลุดไปเล่นต่ออีกเสี้ยววินาที
class PlayerProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this._queue = [];
    this._offset = 0;
    this._wasBusy = false;
    this.port.onmessage = (e) => {
      const d = e.data;
      if (d.type === 'push') {
        this._queue.push(d.samples);
      } else if (d.type === 'clear') {
        this._queue.length = 0;
        this._offset = 0;
      }
    };
  }

  process(_inputs, outputs) {
    const out = outputs[0][0];
    let i = 0;

    while (i < out.length) {
      if (this._queue.length === 0) {
        out[i++] = 0;
        continue;
      }
      const cur = this._queue[0];
      out[i++] = cur[this._offset++] / 32768;
      if (this._offset >= cur.length) {
        this._queue.shift();
        this._offset = 0;
      }
    }

    // แจ้งฝั่ง UI เฉพาะตอนสถานะเปลี่ยน เพื่อไม่ให้ยิง message ถี่เกินจำเป็น
    const busy = this._queue.length > 0;
    if (busy !== this._wasBusy) {
      this._wasBusy = busy;
      this.port.postMessage({ type: 'speaking', value: busy });
    }
    return true;
  }
}

registerProcessor('player', PlayerProcessor);

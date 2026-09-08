/* เครื่องยนต์โทรสำหรับหน้า test สาธารณะ
 *
 * ใช้ร่วมกันทั้ง 4 หน้าตา แต่ละ UI แค่ส่ง callback เข้ามาแล้ววาดหน้าจอของตัวเอง
 *
 * ต่างจากหน้า sandbox ตรงที่ไม่ส่ง prompt ขึ้นไป ส่งแค่ชื่อ preset
 * ตัวข้อความบทบาทจริงอยู่ฝั่งเซิร์ฟเวอร์ ผู้ใช้แก้ไม่ได้
 */

window.BMKodeCall = class {
  constructor(handlers = {}) {
    this.h = handlers;
    this.preset = handlers.preset || 'companion';
    this.sessionMode = handlers.sessionMode || 'both';
    this.accessCode = handlers.accessCode || '';

    this.ws = null;
    this.inCtx = null;
    this.outCtx = null;
    this.mic = null;
    this.recorder = null;
    this.player = null;
    this.timer = null;
    this.startedAt = 0;
    this.active = false;
  }

  fire(name, ...args) {
    if (typeof this.h[name] === 'function') this.h[name](...args);
  }

  async start() {
    if (this.active) return;
    this.active = true;
    this.fire('onPhase', 'requesting-mic');
    this.fire('onStatus', 'กำลังขอสิทธิ์ใช้ไมโครโฟน', 'info');

    try {
      this.mic = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
    } catch (err) {
      this.active = false;
      this.fire('onPhase', 'error');
      this.fire('onError', 'ไม่สามารถเปิดไมโครโฟนได้ กรุณาอนุญาตการใช้ไมโครโฟน');
      this.fire('onEnd', null);
      return;
    }

    this.fire('onPhase', 'connecting');
    this.fire('onStatus', 'กำลังต่อสาย', 'info');

    try {
      this.inCtx = new AudioContext({ sampleRate: 16000 });
      this.outCtx = new AudioContext({ sampleRate: 24000 });
      // iOS จะสร้าง AudioContext มาในสถานะ suspended ต้องปลุกด้วย user gesture
      await this.inCtx.resume();
      await this.outCtx.resume();

      await this.inCtx.audioWorklet.addModule('/static/worklets/recorder.js');
      await this.outCtx.audioWorklet.addModule('/static/worklets/player.js');
    } catch (err) {
      this.cleanup();
      this.fire('onPhase', 'error');
      this.fire('onError', 'เบราว์เซอร์นี้ไม่รองรับการสนทนาด้วยเสียง');
      this.fire('onEnd', null);
      return;
    }

    this.player = new AudioWorkletNode(this.outCtx, 'player', {
      outputChannelCount: [1],
    });
    this.player.connect(this.outCtx.destination);
    this.player.port.onmessage = (e) => {
      if (e.data.type === 'speaking') this.fire('onSpeaking', e.data.value);
    };

    const src = this.inCtx.createMediaStreamSource(this.mic);
    this.recorder = new AudioWorkletNode(this.inCtx, 'recorder');
    src.connect(this.recorder);
    this.recorder.port.onmessage = (e) => {
      if (this.ws && this.ws.readyState === WebSocket.OPEN) {
        this.ws.send(e.data.buffer);
      }
    };

    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    this.ws = new WebSocket(proto + '://' + location.host + '/ws/session');
    this.ws.binaryType = 'arraybuffer';

    this.ws.onopen = () => {
      this.ws.send(
        JSON.stringify({
          type: 'start',
          preset: this.preset,
          sessionMode: this.sessionMode,
          phoneMode: false,
          accessCode: this.accessCode,
        })
      );
    };

    this.ws.onmessage = (ev) => {
      if (ev.data instanceof ArrayBuffer) {
        this.player.port.postMessage({
          type: 'push',
          samples: new Int16Array(ev.data),
        });
        return;
      }
      this.handle(JSON.parse(ev.data));
    };

    this.ws.onerror = () => this.fire('onError', 'การเชื่อมต่อขัดข้อง');
    this.ws.onclose = () => this.finish();
  }

  handle(m) {
    switch (m.type) {
      case 'ready':
        this.fire('onPhase', 'live');
        this.fire('onStatus', 'กำลังสนทนา', 'ok');
        this.fire('onReady');
        this.startTimer();
        break;
      case 'user_partial':
        this.fire('onUserText', m.text, false);
        break;
      case 'user_final':
        this.fire('onUserText', m.text, true);
        break;
      case 'bot_text':
        this.fire('onBotText', m.text);
        break;
      case 'interrupted':
        // ผู้ใช้พูดแทรก ต้องทิ้งเสียงที่ค้างในคิวทันที ไม่งั้นบอทจะพูดทับ
        if (this.player) this.player.port.postMessage({ type: 'clear' });
        this.fire('onTurnEnd');
        break;
      case 'turn_complete':
        this.fire('onTurnEnd');
        break;
      case 'reconnected':
        this.fire('onTurnEnd');
        this.fire('onNote', 'เชื่อมต่อใหม่อัตโนมัติ');
        break;
      case 'closing':
        this.fire('onStatus', m.message, 'warn');
        break;
      case 'summary':
        this.summary = m;
        break;
      case 'error':
        this.fire('onPhase', 'error');
        this.fire('onError', m.message);
        break;
    }
  }

  stop() {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: 'stop' }));
      this.ws.close();
    }
    this.finish();
  }

  finish() {
    if (!this.active) return;
    this.cleanup();
    this.fire('onPhase', 'ended');
    this.fire('onEnd', this.summary || null);
  }

  cleanup() {
    this.active = false;
    if (this.timer) {
      clearInterval(this.timer);
      this.timer = null;
    }
    if (this.recorder) this.recorder.port.postMessage({ type: 'mute', value: true });
    if (this.mic) this.mic.getTracks().forEach((t) => t.stop());
    if (this.inCtx) this.inCtx.close().catch(() => {});
    if (this.outCtx) this.outCtx.close().catch(() => {});
    this.mic = this.inCtx = this.outCtx = this.recorder = this.player = null;
    this.ws = null;
    this.fire('onSpeaking', false);
  }

  startTimer() {
    this.startedAt = Date.now();
    const tick = () => {
      const s = Math.floor((Date.now() - this.startedAt) / 1000);
      const mm = String(Math.floor(s / 60)).padStart(2, '0');
      const ss = String(s % 60).padStart(2, '0');
      this.fire('onTimer', mm + ':' + ss, s);
    };
    tick();
    this.timer = setInterval(tick, 500);
  }
};

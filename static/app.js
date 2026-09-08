/* Voice Sandbox - ฝั่งเบราว์เซอร์
 *
 * ไมค์ 16 kHz -> WebSocket (binary PCM16) -> เซิร์ฟเวอร์ -> Gemini Live
 * Gemini Live -> เซิร์ฟเวอร์ -> WebSocket (binary PCM16 24 kHz) -> ลำโพง
 */

const $ = (id) => document.getElementById(id);

const IN_RATE = 16000;
const OUT_RATE = 24000;

let cfg = null;
let ws = null;
let inCtx = null;
let outCtx = null;
let micStream = null;
let recorderNode = null;
let playerNode = null;
let timerId = null;
let startedAt = 0;
let botBubble = null;
let userPartial = null;

// ---------------------------------------------------------------- ตั้งค่าเริ่มต้น

async function boot() {
  cfg = await (await fetch('/api/config')).json();

  const sel = $('persona');
  cfg.personas.forEach((p, i) => {
    const o = document.createElement('option');
    o.value = i;
    o.textContent = p.label;
    sel.appendChild(o);
  });
  sel.addEventListener('change', () => applyPersona(cfg.personas[sel.value]));

  const vsel = $('voice');
  cfg.voices.forEach((v) => {
    const o = document.createElement('option');
    o.value = v;
    o.textContent = v;
    vsel.appendChild(o);
  });

  const msel = $('sessionMode');
  cfg.sessionModes.forEach((m) => {
    const o = document.createElement('option');
    o.value = m.key;
    o.textContent = m.label;
    msel.appendChild(o);
  });
  msel.value = cfg.defaultSessionMode;

  applyPersona(cfg.personas[0]);

  $('accessRow').hidden = !cfg.requiresAccessCode;
  $('modelName').textContent = cfg.model;
  $('maxSecs').textContent = cfg.maxSessionSeconds;

  if (!cfg.apiKeyConfigured) {
    setStatus(
      'ยังไม่ได้ตั้งค่า GOOGLE_API_KEY ในไฟล์ .env — ขอ key ฟรีที่ aistudio.google.com/apikey',
      'warn'
    );
    $('startBtn').disabled = true;
  }

  $('startBtn').addEventListener('click', start);
  $('stopBtn').addEventListener('click', () => stop('วางสายแล้ว'));

  document.querySelectorAll('.key').forEach((btn) => {
    btn.addEventListener('click', () => sendDtmf(btn.dataset.digit));
  });
}

function applyPersona(p) {
  $('prompt').value = p.prompt;
  $('voice').value = p.voice;
  $('prompt').dataset.personaKey = p.key;
}

// ---------------------------------------------------------------- เริ่ม / จบ สาย

async function start() {
  const prompt = $('prompt').value.trim();
  if (!prompt) {
    setStatus('ยังไม่ได้ใส่บทบาทให้ AI', 'warn');
    return;
  }

  $('startBtn').disabled = true;
  setStatus('กำลังขอสิทธิ์ใช้ไมค์...', 'info');

  try {
    micStream = await navigator.mediaDevices.getUserMedia({
      audio: {
        channelCount: 1,
        echoCancellation: true, // กันเสียงบอทจากลำโพงย้อนเข้าไมค์
        noiseSuppression: true,
        autoGainControl: true,
      },
    });
  } catch (err) {
    setStatus('เปิดไมค์ไม่ได้: ' + err.message + ' (ต้องเปิดผ่าน https หรือ localhost)', 'error');
    $('startBtn').disabled = false;
    return;
  }

  setStatus('กำลังต่อสาย...', 'info');

  inCtx = new AudioContext({ sampleRate: IN_RATE });
  outCtx = new AudioContext({ sampleRate: OUT_RATE });
  await inCtx.audioWorklet.addModule('/static/worklets/recorder.js');
  await outCtx.audioWorklet.addModule('/static/worklets/player.js');

  playerNode = new AudioWorkletNode(outCtx, 'player', { outputChannelCount: [1] });
  playerNode.connect(outCtx.destination);
  playerNode.port.onmessage = (e) => {
    if (e.data.type === 'speaking') $('speaking').hidden = !e.data.value;
  };

  const src = inCtx.createMediaStreamSource(micStream);
  recorderNode = new AudioWorkletNode(inCtx, 'recorder');
  src.connect(recorderNode);
  recorderNode.port.onmessage = (e) => {
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(e.data.buffer);
  };

  const proto = location.protocol === 'https:' ? 'wss' : 'ws';
  ws = new WebSocket(proto + '://' + location.host + '/ws/session');
  ws.binaryType = 'arraybuffer';

  ws.onopen = () => {
    ws.send(
      JSON.stringify({
        type: 'start',
        prompt,
        voice: $('voice').value,
        phoneMode: $('phoneMode').checked,
        sessionMode: $('sessionMode').value,
        personaKey: $('prompt').dataset.personaKey,
        accessCode: $('accessCode').value,
      })
    );
  };

  ws.onmessage = (ev) => {
    if (ev.data instanceof ArrayBuffer) {
      playerNode.port.postMessage(
        { type: 'push', samples: new Int16Array(ev.data) },
        []
      );
      return;
    }
    handleEvent(JSON.parse(ev.data));
  };

  ws.onerror = () => setStatus('การเชื่อมต่อมีปัญหา', 'error');
  ws.onclose = () => finishUi();

  $('stopBtn').disabled = false;
  $('phoneMode').disabled = true;
  $('sessionMode').disabled = true;
  clearTranscript();
}

function stop(msg) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'stop' }));
    ws.close();
  }
  if (msg) setStatus(msg, 'info');
  finishUi();
}

function finishUi() {
  if (timerId) {
    clearInterval(timerId);
    timerId = null;
  }
  if (recorderNode) recorderNode.port.postMessage({ type: 'mute', value: true });
  if (micStream) micStream.getTracks().forEach((t) => t.stop());
  if (inCtx) inCtx.close().catch(() => {});
  if (outCtx) outCtx.close().catch(() => {});
  micStream = inCtx = outCtx = recorderNode = playerNode = null;
  ws = null;

  $('startBtn').disabled = !cfg.apiKeyConfigured;
  $('stopBtn').disabled = true;
  $('phoneMode').disabled = false;
  $('sessionMode').disabled = false;
  $('speaking').hidden = true;
}

// ---------------------------------------------------------------- เหตุการณ์

function handleEvent(m) {
  switch (m.type) {
    case 'ready':
      setStatus('ต่อสายแล้ว พูดได้เลย', 'ok');
      startTimer();
      break;

    case 'user_partial':
      showUserPartial(m.text);
      break;

    case 'user_final':
      commitUserPartial();
      addBubble('user', m.text);
      break;

    case 'bot_text':
      appendBot(m.text);
      break;

    case 'interrupted':
      // ลูกค้าพูดแทรก -> ทิ้งเสียงที่ค้างในคิวทันที ไม่งั้นบอทจะพูดทับ
      if (playerNode) playerNode.port.postMessage({ type: 'clear' });
      botBubble = null;
      addNote('— ลูกค้าพูดแทรก —');
      break;

    case 'turn_complete':
      botBubble = null;
      break;

    case 'reconnected':
      // ต่อสายกลับด้วย handle เดิม บทสนทนาเดินต่อโดยลูกค้าไม่รู้ตัว
      botBubble = null;
      addNote('— ต่อสายกลับอัตโนมัติ —');
      break;

    case 'closing':
      setStatus(m.message, 'warn');
      break;

    case 'summary':
      showSummary(m);
      break;

    case 'error':
      setStatus(m.message, 'error');
      break;
  }
}

function sendDtmf(digit) {
  if (!ws || ws.readyState !== WebSocket.OPEN) return;
  ws.send(JSON.stringify({ type: 'dtmf', digit }));
  addBubble('user', 'กด ' + digit);
}

// ---------------------------------------------------------------- UI

function setStatus(text, kind) {
  const el = $('status');
  el.textContent = text;
  el.className = 'status ' + (kind || '');
}

function startTimer() {
  startedAt = Date.now();
  timerId = setInterval(() => {
    const s = Math.floor((Date.now() - startedAt) / 1000);
    const mm = String(Math.floor(s / 60)).padStart(2, '0');
    const ss = String(s % 60).padStart(2, '0');
    $('timer').textContent = mm + ':' + ss;
  }, 250);
}

function clearTranscript() {
  $('transcript').innerHTML = '';
  botBubble = null;
  userPartial = null;
  $('summary').hidden = true;
}

function addBubble(role, text) {
  const div = document.createElement('div');
  div.className = 'bubble ' + role;
  div.textContent = text;
  $('transcript').appendChild(div);
  scrollDown();
  return div;
}

function addNote(text) {
  const div = document.createElement('div');
  div.className = 'note';
  div.textContent = text;
  $('transcript').appendChild(div);
  scrollDown();
}

function showUserPartial(text) {
  if (!userPartial) userPartial = addBubble('user partial', '');
  userPartial.textContent = text;
  scrollDown();
}

function commitUserPartial() {
  if (userPartial) {
    userPartial.remove();
    userPartial = null;
  }
}

// Google ส่ง transcript มาเป็นชิ้น ๆ โดยเติมช่องว่างนำหน้าตามธรรมเนียมภาษาอังกฤษ
// แต่ภาษาไทยไม่เว้นวรรคระหว่างคำ ถ้าต่อตรง ๆ จะได้ "น้องมะลิ จากบริษัท ABC นะคะ"
// ซึ่งอ่านแล้วเข้าใจผิดว่า ASR แทรกช่องว่างเอง
const THAI_END = /[฀-๿]$/;
const THAI_START = /^\s+[฀-๿]/;

function joinThai(prev, next) {
  if (THAI_END.test(prev) && THAI_START.test(next)) return prev + next.replace(/^\s+/, '');
  return prev + next;
}

function appendBot(text) {
  if (!botBubble) botBubble = addBubble('bot', '');
  botBubble.textContent = joinThai(botBubble.textContent, text);
  scrollDown();
}

function scrollDown() {
  const t = $('transcript');
  t.scrollTop = t.scrollHeight;
}

function showSummary(m) {
  const c = m.cost;
  $('summary').hidden = false;
  $('summary').innerHTML =
    '<b>สรุปสายนี้</b><br>' +
    'ระยะเวลา ' + m.wall_seconds + ' วินาที · ' +
    'เสียงเข้า ' + c.audio_in_seconds + ' วิ · เสียงออก ' + c.audio_out_seconds + ' วิ<br>' +
    'token รวม ' + m.total_tokens + '<br>' +
    'ถ้าเป็น paid tier จะคิดประมาณ <b>' + c.thb + ' บาท</b> ($' + c.usd + ')';
}

boot();

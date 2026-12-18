(() => {
  const STORAGE_KEY = 'testvoice_ui_lang';
  const DICT = {
    'บทบาท': 'Persona / Role',
    'เสียง': 'Voice',
    'อายุสาย': 'Call Duration',
    'รหัสผ่าน': 'Passcode',
    '● เริ่มคุย': '● Start Call',
    '■ วางสาย': '■ Hang Up',
    '⚠️ ใส่หูฟังตอนทดสอบ ไม่งั้นเสียงบอทจากลำโพงจะย้อนเข้าไมค์แล้วบอทจะพูดแทรกตัวเอง': '⚠️ Use headphones while testing to prevent speaker feedback into the microphone.',
    '🔊 บอทกำลังพูด': '🔊 Bot is speaking',
    'กำลังโหลด…': 'Loading…',
    'Voice Sandbox — ทดสอบบอทสำรวจ': 'Voice Sandbox — Survey Bot Tester',
    '· ตัดสายอัตโนมัติที่': '· Auto hang-up at',
    'บทสนทนา': 'Conversation',
  };
  const origT = new WeakMap();
  let lang = localStorage.getItem(STORAGE_KEY) === 'th' ? 'th' : 'en';

  function applyLang(next) {
    lang = next === 'th' ? 'th' : 'en';
    localStorage.setItem(STORAGE_KEY, lang);
    document.documentElement.lang = lang;
    const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = w.nextNode())) {
      const tag = n.parentElement?.tagName;
      if (tag === 'SCRIPT' || tag === 'STYLE') continue;
      if (!origT.has(n)) origT.set(n, n.nodeValue);
      const raw = origT.get(n);
      const tr = raw.trim();
      if (tr && lang === 'en' && DICT[tr]) n.nodeValue = raw.replace(tr, DICT[tr]);
      else if (lang === 'th') n.nodeValue = raw;
    }
    const th = document.getElementById('tv-lang-th');
    const en = document.getElementById('tv-lang-en');
    if (th && en) {
      th.style.background = lang === 'th' ? '#3b82f6' : 'transparent';
      th.style.color = lang === 'th' ? '#fff' : '#94a3b8';
      en.style.background = lang === 'en' ? '#3b82f6' : 'transparent';
      en.style.color = lang === 'en' ? '#fff' : '#94a3b8';
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    const hdr = document.querySelector('header, h1, body > div');
    if (hdr && !document.getElementById('tv-lang-toggle')) {
      const box = document.createElement('div');
      box.id = 'tv-lang-toggle';
      box.style.cssText = 'display:inline-flex;background:#0f172a;border:1px solid #334155;border-radius:8px;padding:2px;gap:2px;float:right;';
      box.innerHTML =
        '<button type="button" id="tv-lang-th" style="border:none;padding:4px 8px;border-radius:6px;font-size:11px;font-weight:700;cursor:pointer;">TH</button>' +
        '<button type="button" id="tv-lang-en" style="border:none;padding:4px 8px;border-radius:6px;font-size:11px;font-weight:700;cursor:pointer;">ENG</button>';
      hdr.appendChild(box);
      document.getElementById('tv-lang-th').addEventListener('click', () => applyLang('th'));
      document.getElementById('tv-lang-en').addEventListener('click', () => applyLang('en'));
    }
    applyLang(lang);
  });
})();

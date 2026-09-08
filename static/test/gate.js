/* หน้าล็อกก่อนเข้าใช้งาน
 *
 * ชั้นนี้เป็นแค่ UX เท่านั้น การบังคับจริงอยู่ที่ WebSocket ฝั่งเซิร์ฟเวอร์
 * ที่ตรวจรหัสผ่านซ้ำอีกครั้งตอนเริ่มสาย
 *
 * แต่ละหน้าตากำหนดสีเองได้ผ่านตัวแปร CSS:
 *   --gate-bg  --gate-card  --gate-fg  --gate-muted  --gate-accent  --gate-border
 */

window.BMKodeGate = {
  KEY: 'bmkode_test_code',

  saved() {
    try {
      return sessionStorage.getItem(this.KEY) || '';
    } catch (e) {
      return '';
    }
  },

  remember(code) {
    try {
      sessionStorage.setItem(this.KEY, code);
    } catch (e) {
      /* โหมดส่วนตัวของเบราว์เซอร์อาจปิดไว้ ไม่เป็นไร แค่ต้องกรอกใหม่ */
    }
  },

  /** แปลงเพดานเวลาจากเซิร์ฟเวอร์เป็นข้อความไทย */
  limitText(cfg) {
    const secs = (cfg && cfg.maxSessionSeconds) || 300;
    return secs % 60 === 0 ? `${secs / 60} นาที` : `${secs} วินาที`;
  },

  async verify(code) {
    try {
      const res = await fetch('/api/test-auth', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ code }),
      });
      const data = await res.json();
      return !!data.ok;
    } catch (e) {
      return false;
    }
  },

  /** คืน Promise ที่ resolve เป็นรหัสผ่านที่ถูกต้อง แล้วค่อยปล่อยให้ใช้หน้าจอ */
  require(cfg) {
    return new Promise(async (resolve) => {
      if (cfg && cfg.requiresCode === false) return resolve('');

      const saved = this.saved();
      if (saved && (await this.verify(saved))) return resolve(saved);

      const el = document.createElement('div');
      el.className = 'bmk-gate';
      el.innerHTML = `
        <div class="bmk-gate-card">
          <div class="bmk-gate-logo">🔒</div>
          <div class="bmk-gate-title">BMKODE Test</div>
          <div class="bmk-gate-sub">ระบบตอบกลับ AI ช่วยตอบกลับอัตโนมัติ</div>
          <div class="bmk-gate-limit">⏱ รับทดสอบครั้งละ ${this.limitText(cfg)}</div>
          <input class="bmk-gate-input" type="password" inputmode="text"
                 autocomplete="off" autocapitalize="off" autocorrect="off"
                 placeholder="กรอกรหัสผ่าน" aria-label="รหัสผ่าน" />
          <button class="bmk-gate-btn" type="button">เข้าสู่ระบบ</button>
          <div class="bmk-gate-err"></div>
        </div>`;
      document.body.appendChild(el);

      const input = el.querySelector('.bmk-gate-input');
      const btn = el.querySelector('.bmk-gate-btn');
      const err = el.querySelector('.bmk-gate-err');
      setTimeout(() => input.focus(), 150);

      const submit = async () => {
        const code = input.value.trim();
        if (!code) return;
        btn.disabled = true;
        btn.textContent = 'กำลังตรวจสอบ';
        err.textContent = '';
        if (await this.verify(code)) {
          this.remember(code);
          el.remove();
          resolve(code);
          return;
        }
        btn.disabled = false;
        btn.textContent = 'เข้าสู่ระบบ';
        err.textContent = 'รหัสผ่านไม่ถูกต้อง';
        input.value = '';
        input.focus();
      };

      btn.addEventListener('click', submit);
      input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') submit();
      });
    });
  },
};

(function injectStyle() {
  const css = `
  .bmk-gate {
    position: fixed; inset: 0; z-index: 9999;
    background: var(--gate-bg, #0b1120);
    display: flex; align-items: center; justify-content: center;
    padding: 24px calc(24px + env(safe-area-inset-right, 0px))
             calc(24px + env(safe-area-inset-bottom, 0px))
             calc(24px + env(safe-area-inset-left, 0px));
    font-family: -apple-system, "Segoe UI", "Noto Sans Thai", sans-serif;
  }
  .bmk-gate-card {
    width: 100%; max-width: 340px; text-align: center;
    background: var(--gate-card, rgba(255,255,255,.04));
    border: 1px solid var(--gate-border, rgba(255,255,255,.08));
    border-radius: 20px; padding: 30px 22px;
  }
  .bmk-gate-logo { font-size: 34px; margin-bottom: 10px; }
  .bmk-gate-title { font-size: 21px; font-weight: 700; color: var(--gate-fg, #e2e8f0); }
  .bmk-gate-sub { font-size: 12.5px; color: var(--gate-muted, #7c8ba1); margin: 6px 0 14px; }
  .bmk-gate-limit {
    display: inline-block; margin: 0 0 18px;
    font-size: 12.5px; font-weight: 700; color: #fbbf24;
    background: rgba(250,204,21,.10); border: 1px solid rgba(250,204,21,.3);
    border-radius: 999px; padding: 7px 14px;
  }
  .bmk-gate-input {
    width: 100%; padding: 14px 16px; border-radius: 12px;
    border: 1px solid var(--gate-border, rgba(255,255,255,.12));
    background: var(--gate-bg, #0b1120); color: var(--gate-fg, #e2e8f0);
    font-size: 16px; /* ต่ำกว่า 16px iOS จะซูมหน้าจอตอนโฟกัส */
    text-align: center; letter-spacing: 2px; outline: none;
  }
  .bmk-gate-input:focus { border-color: var(--gate-accent, #38bdf8); }
  .bmk-gate-btn {
    width: 100%; margin-top: 12px; padding: 14px; border: 0; border-radius: 12px;
    background: var(--gate-accent, #38bdf8); color: #06121f;
    font-size: 16px; font-weight: 700; cursor: pointer;
    touch-action: manipulation; -webkit-tap-highlight-color: transparent;
  }
  .bmk-gate-btn:disabled { opacity: .55; }
  .bmk-gate-btn:active:not(:disabled) { transform: scale(.98); }
  .bmk-gate-err { color: #f87171; font-size: 13px; min-height: 20px; margin-top: 10px; }`;
  const tag = document.createElement('style');
  tag.textContent = css;
  document.head.appendChild(tag);
})();

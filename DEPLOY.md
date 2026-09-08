# วิธีขึ้นเว็บบน Render + MongoDB Atlas

ปลายทาง: `https://<ชื่อบริการ>.onrender.com` → เปิดแล้วเข้าหน้าทดสอบทันที

---

## ขั้นที่ 1 — MongoDB Atlas (ฟรี)

1. สมัครที่ [mongodb.com/cloud/atlas](https://www.mongodb.com/cloud/atlas) → สร้าง cluster แบบ **M0 (Free)**
2. **Database Access** → Add New Database User
   - ตั้ง username / password (จดไว้ อย่าใช้อักขระพิเศษเยอะ ไม่งั้นต้อง encode ใน URL)
   - สิทธิ์: `Read and write to any database`
3. **Network Access** → Add IP Address → **Allow access from anywhere** (`0.0.0.0/0`)
   > จำเป็น เพราะ Render แผนฟรีไม่มี IP คงที่ ถ้าไม่เปิดจะต่อฐานข้อมูลไม่ได้
4. **Database** → Connect → Drivers → คัดลอก connection string หน้าตาแบบนี้

   ```
   mongodb+srv://ชื่อผู้ใช้:รหัสผ่าน@cluster0.xxxxx.mongodb.net/?retryWrites=true&w=majority
   ```

---

## ขั้นที่ 2 — เอาโค้ดขึ้น GitHub

โปรเจคนี้ยังไม่ได้เป็น git repo ให้รันทีละคำสั่งในโฟลเดอร์โปรเจค

```bash
git init
git add .
git commit -m "BMKODE Test voice sandbox"
```

> `.gitignore` กัน `.env` `.venv/` `logs/` `data/` ไว้แล้ว **ตรวจให้แน่ใจว่าไฟล์ `.env` ไม่ติดขึ้นไป** เพราะข้างในมี API key
> ตรวจด้วย: `git status --short | grep .env` ต้องไม่ขึ้นอะไรเลย

จากนั้นสร้าง repo เปล่าบน GitHub แล้ว

```bash
git remote add origin https://github.com/<ชื่อคุณ>/<ชื่อ repo>.git
git branch -M main
git push -u origin main
```

---

## ขั้นที่ 3 — สร้างบริการบน Render

โปรเจคมี `render.yaml` อยู่แล้ว ใช้แบบ Blueprint ได้เลย

1. เข้า [dashboard.render.com](https://dashboard.render.com) → **New +** → **Blueprint**
2. เชื่อมบัญชี GitHub แล้วเลือก repo ที่เพิ่ง push
3. Render จะอ่าน `render.yaml` แล้วขึ้นรายการค่าที่ต้องกรอกเอง 2 ตัว:

   | ตัวแปร | ค่าที่ใส่ |
   |---|---|
   | `GOOGLE_API_KEY` | คีย์จาก [aistudio.google.com/apikey](https://aistudio.google.com/apikey) |
   | `MONGODB_URI` | connection string จากขั้นที่ 1 |
   | `TEST_ACCESS_CODE` | รหัสผ่านเข้าหน้าทดสอบ ตั้งใหม่ให้เดายาก อย่าใช้ค่า default |

4. กด **Apply** แล้วรอ build (ครั้งแรกราว 3–5 นาที เพราะต้องลง numpy/scipy)

### ค่าที่ตั้งไว้ให้แล้วใน `render.yaml`

| ตัวแปร | ค่า | ทำไม |
|---|---|---|
| `ALLOW_CUSTOM_PROMPT` | `false` | ปิดไม่ให้ใครส่ง prompt ของตัวเองมาสวมรอยใช้ API key |
| `TRUST_PROXY` | `true` | Render มี proxy คั่น ถ้าไม่เปิด ทุกคนจะนับเป็น IP เดียวกัน การจำกัดต่อ IP จะพัง |
| `PUBLIC_LANDING` | `/test` | เปิดเว็บแล้วเข้าหน้าทดสอบทันที ไม่ต้องพิมพ์ path |
| `MAX_SESSION_SECONDS` | `300` | ตัดสายที่ 5 นาที (หน้าเว็บดึงตัวเลขนี้ไปแสดงเอง แก้ที่เดียวเปลี่ยนทั้งระบบ) |
| `MAX_SESSIONS_PER_IP_PER_DAY` | `10` | จำกัดต่อคนต่อวัน |
| `MAX_CONCURRENT_SESSIONS` | `3` | ตรงกับเพดาน free tier ของ Gemini Live |

แก้ค่าพวกนี้ได้ที่ Render → บริการของคุณ → **Environment**

---

## ขั้นที่ 4 — ตรวจว่าขึ้นเรียบร้อย

| เช็คอะไร | เปิด URL | ต้องได้ |
|---|---|---|
| เซิร์ฟเวอร์ตื่น | `/healthz` | `{"ok": true, "store": "mongodb"}` |
| ต่อ MongoDB ติด | `/healthz` | ถ้าขึ้น `"store": "files"` = **ต่อฐานข้อมูลไม่ติด** ให้ดู Logs |
| หน้าแรกเด้งถูก | `/` | เด้งไป `/test` |
| หน้าทดสอบ | `/test` | ขึ้นหน้าล็อก ใส่รหัสแล้วโทรได้ |

**ทดสอบจริงต้องเปิดจากมือถือ** เพราะออกแบบมาสำหรับมือถือ และ Render ให้ HTTPS มาให้อยู่แล้ว จึงขอสิทธิ์ไมโครโฟนได้

---

## ⚠️ ข้อควรรู้ของ Render แผนฟรี

**1. เครื่องหลับเมื่อไม่มีคนใช้ 15 นาที** — คนแรกที่เปิดต่อจากนั้นจะรอ **ประมาณ 1 นาที** กว่าเว็บจะขึ้น
ถ้าจะส่งลิงก์ให้ลูกค้าลอง อาการนี้ทำให้ดูเหมือนเว็บเสีย → แก้ด้วยการอัปเป็นแผน **Starter ($7/เดือน)** ซึ่งไม่หลับ
หรือถ้ายังไม่อยากจ่าย ให้เปิดเว็บทิ้งไว้ก่อนนัดลูกค้าสัก 2 นาที

**2. RAM 512 MB** — พอสำหรับงานนี้ แต่ถ้า build ไม่ผ่านเพราะหน่วยความจำ ให้ตัด `scipy` ออกจาก `requirements.txt`
(ใช้เฉพาะ "โหมดโทรศัพท์" ในหน้า sandbox ซึ่งหน้า `/test` ไม่ได้ใช้)

**3. WebSocket ใช้ได้ปกติบน Render** ไม่ต้องตั้งค่าเพิ่ม

**4. เพดาน Gemini free tier** — ต่อได้ **3 สายพร้อมกัน** ต่อ 1 API key ถ้ามีคนลองพร้อมกันเกินนั้นจะขึ้นข้อความให้รอ
ถ้าต้องรองรับมากกว่านี้ ต้องผูกบัตรกับ Google (แล้วจะเสียเงินตามจริงประมาณ 1.6 บาทต่อสาย 3 นาที)

---

## ค่าใช้จ่ายรวม

| รายการ | แผนฟรี | ถ้าอัป |
|---|---|---|
| Render | 0 บาท (แต่เครื่องหลับ) | ~230 บาท/เดือน |
| MongoDB Atlas M0 | 0 บาท (512 MB) | – |
| Gemini Live | 0 บาท (จำกัด 3 สายพร้อมกัน) | ~1.6 บาท/สาย 3 นาที |

---

## เวลาแก้โค้ดแล้วอยากอัปเดตเว็บ

```bash
git add .
git commit -m "อธิบายสิ่งที่แก้"
git push
```

Render จะ deploy ใหม่ให้อัตโนมัติทุกครั้งที่ push ขึ้น branch `main`

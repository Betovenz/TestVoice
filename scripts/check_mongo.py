"""ตรวจการเชื่อมต่อ MongoDB ก่อน deploy

รันก่อนขึ้น Render เพื่อยืนยัน 3 อย่าง:
  1. connection string ใช้ได้จริง
  2. มีสิทธิ์เขียน
  3. ฐานข้อมูลของเราไม่ไปชนกับข้อมูลเดิมที่มีอยู่ใน cluster

วิธีใช้ - ใส่ MONGODB_URI ใน .env แล้วรัน:
    .venv/Scripts/python.exe scripts/check_mongo.py
"""

from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings  # noqa: E402


def mb(n: float) -> str:
    return f"{n / 1024 / 1024:.1f} MB"


async def main() -> int:
    if not settings.mongodb_uri:
        print("ยังไม่ได้ตั้ง MONGODB_URI ในไฟล์ .env")
        print("ถ้าไม่ตั้ง ระบบจะเก็บบันทึกลงไฟล์แทน ซึ่งบน Render จะหายทุกครั้งที่ deploy")
        return 1

    from pymongo import AsyncMongoClient

    print("กำลังต่อ MongoDB...")
    client = AsyncMongoClient(settings.mongodb_uri, serverSelectionTimeoutMS=10000)

    try:
        await client.admin.command("ping")
    except Exception as exc:
        print(f"\nต่อไม่ติด: {type(exc).__name__}: {exc}\n")
        print("สาเหตุที่พบบ่อย:")
        print("  - Network Access ยังไม่ได้เปิด 0.0.0.0/0")
        print("  - รหัสผ่านในสตริงมีอักขระพิเศษที่ต้อง URL-encode (@ : / ? # เป็นต้น)")
        print("  - ยังไม่ได้สร้าง Database User")
        await client.close()
        return 1

    print("ต่อติดแล้ว\n")

    # ---- ฐานข้อมูลที่มีอยู่เดิมใน cluster ----
    names = await client.list_database_names()
    system = {"admin", "local", "config"}
    existing = [n for n in names if n not in system]

    print("ฐานข้อมูลที่มีอยู่ใน cluster นี้:")
    total = 0.0
    if not existing:
        print("  (ยังไม่มี ว่างเปล่า)")
    for name in existing:
        stats = await client[name].command("dbStats")
        size = stats.get("dataSize", 0)
        total += size
        mark = "  <-- ของโปรเจคนี้" if name == settings.mongodb_db else ""
        print(f"  {name:24s} {mb(size):>10s}{mark}")
    print(f"  {'รวม':24s} {mb(total):>10s}  (M0 ฟรีได้ 512 MB)\n")

    if settings.mongodb_db not in existing:
        print(f"ฐานข้อมูล '{settings.mongodb_db}' ยังไม่มี จะถูกสร้างอัตโนมัติตอนมีสายแรก")
        print("ข้อมูลเดิมของคุณอยู่คนละฐานข้อมูล จึงไม่ถูกแตะต้อง\n")

    # ---- ทดสอบสิทธิ์เขียนด้วยเอกสารชั่วคราว แล้วลบทิ้ง ----
    calls = client[settings.mongodb_db]["calls"]
    probe = {"_probe": True, "at": datetime.now(timezone.utc)}
    try:
        res = await calls.insert_one(probe)
        await calls.delete_one({"_id": res.inserted_id})
        print("ทดสอบเขียนและลบสำเร็จ มีสิทธิ์ครบ")
    except Exception as exc:
        print(f"เขียนไม่ได้: {type(exc).__name__}: {exc}")
        print("ให้ตั้งสิทธิ์ผู้ใช้เป็น 'Read and write to any database'")
        await client.close()
        return 1

    saved = await calls.count_documents({})
    print(f"ตอนนี้มีบันทึกการสนทนาเก็บไว้ {saved} รายการ")

    await client.close()
    print("\nพร้อม deploy แล้ว")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

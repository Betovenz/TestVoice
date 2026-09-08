"""ค่าเริ่มต้นสำหรับการทดสอบ

ต้องตั้งก่อน import โมดูลของแอป เพราะ app.config อ่าน environment ตอน import

เหตุผล: ถ้าไม่ปิด MONGODB_URI ทุกเทสที่สร้าง TestClient จะไปเปิดการเชื่อมต่อ
MongoDB Atlas ของจริง ทำให้ชุดเทสช้าจาก 3 วินาทีเป็นเกือบ 2 นาที
และจะพังทันทีเมื่อรันตอนไม่มีเน็ต ซึ่งไม่ใช่สิ่งที่เทสชุดนี้ต้องการพิสูจน์
(การต่อ MongoDB จริงตรวจด้วย scripts/check_mongo.py แทน)
"""

import os

os.environ["MONGODB_URI"] = ""

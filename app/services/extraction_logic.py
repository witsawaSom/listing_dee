import re

def extract_contact_info(text):
    # 1. ค้นหาเบอร์โทรศัพท์ (รองรับ 08x-xxx-xxxx, 02xxxxxxx, 09xxxxxxxx)
    # รูปแบบ: เริ่มด้วย 0 ตามด้วยตัวเลข 8-9 ตัว และอาจจะมีขีด (-) หรือเว้นวรรค
    phone_pattern = r'(0\d{1,2}[-.\s]?\d{3}[-.\s]?\d{3,4})'
    phones = re.findall(phone_pattern, text)
    
    # 2. ค้นหา LINE ID
    # ปกติคนมักจะพิมพ์ว่า Line: abc_123 หรือ ID: abc_123 หรือ @abc123
    # เราจะดักจับคำสำคัญเหล่านี้แล้วเอาคำที่ตามหลังมา
    line_pattern = r'(?:Line|ID|ไอดี|ไลน์|@)\s?[:\-]?\s?([a-zA-Z0-9._@-]+)'
    line_ids = re.findall(line_pattern, text, re.IGNORECASE)

    # ทำความสะอาดข้อมูลเบอร์โทร (เอาขีด/เว้นวรรคออกให้เหลือแต่ตัวเลข)
    clean_phones = [re.sub(r'[-.\s]', '', p) for p in phones]

    return {
        "phone_no": clean_phones[0] if clean_phones else None,
        "line_address": line_ids[0] if line_ids else None
    }

# --- ทดสอบการใช้งาน ---
raw_text = """
ขายคอนโดใจกลางเมือง พร้อมอยู่มาก 
ราคาเพียง 2.5 ล้านบาท เลี้ยงสัตว์ได้ 
สนใจติดต่อ 081-234-5678 หรือทักไลน์มาที่ Line ID: pun_editor_99 ครับ
"""

contact = extract_contact_info(raw_text)
print(f"เบอร์โทร: {contact['phone']}")
print(f"LINE ID: {contact['line_id']}")
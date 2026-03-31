def format_price(price_val) -> str:
    """แปลงตัวเลขราคาเป็น '1.7 ล้าน' หรือ '500,000 บาท'"""
    try:
        digits = ''.join(filter(str.isdigit, str(price_val)))
        if not digits:
            return str(price_val)
        amount = int(digits)
        if amount >= 1_000_000:
            millions = amount / 1_000_000
            label = f"{millions:g} ล้าน"
        elif amount >= 1_000:
            label = f"{amount:,} บาท"
        else:
            label = f"{amount} บาท"
        return label
    except Exception:
        return str(price_val)

def generate_hooks(listing: dict) -> list[str]:
    """Generate marketing hooks based on property listing data."""
    hooks = []

    # หมวดทำเล
    area = listing.get("area") or listing.get("condo_name") or "ทำเลทอง"
    near_bts = listing.get("near_bts")
    dist_bts = listing.get("meter_bts") or listing.get("distance_bts")
    if near_bts and dist_bts and str(dist_bts).isdigit():
        hooks.append(f"ใกล้ {near_bts} แค่ {int(dist_bts):,} เมตร")
    else:
        hooks.append(f"ใจกลาง {area} เดินทางสะดวกสุดๆ")

    # หมวดคุ้มค่า & การเงิน
    price = listing.get("price")
    if price and str(price) not in ("Unknown", "null", "ไม่ระบุ", None):
        price_str = format_price(price)
        hooks.append(f"ราคาถูกที่สุด! เพียง {price_str}")
        digits = ''.join(filter(str.isdigit, str(price)))
        if digits and len(digits) >= 6:
            amount = int(digits)
            installment = int(amount * 0.005)
            hooks.append(f"ผ่อนถูกกว่าเช่า! เริ่มต้นเดือนละ {installment:,.0f} บาท")
        else:
            hooks.append(f"คุ้มค่าที่สุดในย่านนี้! ห้ามพลาด")
    else:
        hooks.append(f"โปรโมชั่นพิเศษ! คุ้มที่สุดในย่านนี้")

    # หมวดไลฟ์สไตล์
    pet = listing.get("pet")
    if pet:
        hooks.append("เลี้ยงสัตว์ได้ 100% ไม่ต้องแอบอีกต่อไป")

    hooks.append("หิ้วกระเป๋าเข้าอยู่ได้เลย! เฟอร์ครบตามรูป")

    room_size = listing.get("room_size")
    if room_size and str(room_size) not in ("Unknown", "null", "ไม่ระบุ"):
        hooks.append(f"ห้องใหญ่เหมือนอยู่บ้าน {room_size} ตร.ม.")

    return hooks[:5]  # Return top 5



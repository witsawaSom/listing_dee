def generate_hooks(listing: dict) -> list[str]:
    """Generate marketing hooks based on property listing data."""
    hooks = []
    
    # หมวดทำเล
    area = listing.get("area") or listing.get("condo_name") or "ทำเลทอง"
    near_bts = listing.get("near_bts")
    dist_bts = listing.get("distance_bts")
    if near_bts and dist_bts and str(dist_bts).isdigit():
        hooks.append(f"ใกล้ {near_bts} แค่ {dist_bts} เมตร")
    else:
        hooks.append(f"ใจกลาง {area} เดินทางสะดวกสุดๆ")
        
    # หมวดคุ้มค่า & การเงิน
    price = listing.get("price")
    if price and str(price) not in ("Unknown", "null", "ไม่ระบุ"):
        hooks.append(f"ราคาถูกที่สุด! เพียง {price}")
        # Extract digits to calculate installment roughly
        digits = ''.join(filter(str.isdigit, str(price)))
        if digits and len(digits) >= 6:
            amount = int(digits)
            installment = int(amount * 0.005) # Roughly 5,000 per 1M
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
        
    return hooks[:5] # Return top 5

def generate_hooks_v2(listing: dict) -> list[str]:
    hooks = []
    
    hooks.append("คอนโดเลี้ยงสัตว์ได้")

    hooks.append(f"ราคาถูกที่สุด! เพียง 1.7 ล้าน")

    hooks.append(f"ผ่อนถูก!\nเริ่มต้นเดือนละ 5,000 บาท")

    hooks.append(f"ใกล้ bts แค่ 500 เมตร")

    hooks.append(f"ห้องกว้าง")

    return hooks[:5] # Return top 5

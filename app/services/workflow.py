import logging
from typing import List, Optional

from app.services import store
from app.services.ai_agent import analyze_location_with_perplexity, generate_hooks_from_images
from app.processors.image import merge_images_to_grid
from app.bot import messages
from app.services import line_bot
# from app.services.shotstack import trigger_render # Assuming there's a shotstack module

logger = logging.getLogger(__name__)

async def process_state_0_location(user_id: str, reply_token: str, text: str, current_state: dict):
    """State 0: Get condo name -> Perplexity -> Save DB -> Ask for confirmation."""
    condo_name = text.strip()
    
    # Let user know we are searching
    await line_bot.reply_text_message(reply_token, f"กำลังค้นหาข้อมูลของ {condo_name} กรุณารอสักครู่...")
    
    # Run Perplexity query
    try:
        location_data = await analyze_location_with_perplexity(condo_name)
        condo_info = location_data.model_dump()
        
        # Save to cache
        await store.save_condo_cache(condo_name, condo_info, condo_info.get("pet_friendly", False))
        
        # Update user state
        new_state = {
            "current_state": "awaiting_images",
            "last_context": {
                "condo_name": condo_name,
                "location_data": condo_info,
                "images": []
            }
        }
        await store.save_user_state(user_id, new_state)
        
        # Confirm with user
        reply_msg = (
            f"✅ ค้นหาข้อมูล {condo_name} สำเร็จ!\n"
            f"- สิ่งอำนวยความสะดวก: {', '.join(condo_info.get('facilities', []))[:50]}...\n"
            f"กรุณาส่งรูปภาพ 4-6 รูป เพื่อให้ AI ช่วยคิดแคปชั่นและเตรียมสร้างวิดีโอครับ"
        )
        # Using push message since reply_token might expire if perplexity takes > 30s
        await line_bot.push_text_message(user_id, reply_msg)
        
    except Exception as e:
        logger.error("Error in state 0: %s", e)
        await line_bot.push_text_message(user_id, "เกิดข้อผิดพลาดในการค้นหาข้อมูล กรุณาลองใหม่อีกครั้ง")


async def process_state_1_images(user_id: str, current_state: dict):
    """State 1: Grid -> GPT-4o -> 5 Hooks -> Save DB -> Ask to select."""
    context = current_state.get("last_context", {})
    images = context.get("images", [])
    
    if len(images) < 4:
        return # Not enough images yet, handled by webhook router
        
    await line_bot.push_text_message(user_id, "ได้รับรูปครบแล้ว กำลังให้ AI วิเคราะห์รูปและคิด Hooks...")
    
    try:
        # Fetch image bytes (assuming we have a helper to download LINE images)
        image_bytes_list = []
        for img_id in images[:6]:
            img_bytes = await line_bot.get_message_content(img_id)
            if img_bytes:
                image_bytes_list.append(img_bytes)
                
        if not image_bytes_list:
            raise ValueError("Could not download images")
            
        # Create grid
        grid_bytes = merge_images_to_grid(image_bytes_list)
        
        # Call AI Agent
        hooks = await generate_hooks_from_images(grid_bytes, context.get("location_data", {}))
        
        # Save hooks to state
        context["generated_hooks"] = hooks
        new_state = {
            "current_state": "awaiting_hook_selection",
            "last_context": context
        }
        await store.save_user_state(user_id, new_state)
        
        # Build reply
        reply_msg = "🔥 AI คิด Hooks ให้เสร็จแล้ว! พิมพ์หมายเลข 1-5 เพื่อเลือก Hook ที่คุณชอบ:\n\n"
        for i, hook in enumerate(hooks):
            reply_msg += f"{i+1}. {hook['hook_text']}\n"
            
        await line_bot.push_text_message(user_id, reply_msg)
        
    except Exception as e:
        logger.error("Error in state 1: %s", e)
        await line_bot.push_text_message(user_id, "เกิดข้อผิดพลาดในการประมวลผลรูปภาพ กรุณาลองใหม่อีกครั้ง")


async def process_state_2_selection(user_id: str, text: str, current_state: dict):
    """State 2: Receive selection -> Trigger render -> Video."""
    context = current_state.get("last_context", {})
    hooks = context.get("generated_hooks", [])
    
    if not hooks:
        await line_bot.push_text_message(user_id, "ไม่พบข้อมูล Hooks กรุณาเริ่มกระบวนการใหม่")
        return
        
    try:
        selection = int(text.strip())
        if selection < 1 or selection > len(hooks):
            raise ValueError()
    except ValueError:
        await line_bot.push_text_message(user_id, "กรุณาพิมพ์หมายเลข 1 ถึง 5 เพื่อเลือก Hook ครับ")
        return
        
    selected_hook = hooks[selection - 1]
    
    await line_bot.push_text_message(user_id, f"คุณเลือก Hook: {selected_hook['hook_text']}\nระบบกำลังนำรูปภาพและ Hook ไปสร้างวิดีโอ (ใช้เวลาประมาณ 1-2 นาที)...")
    
    # Update state
    context["selected_hook"] = selected_hook
    new_state = {
        "current_state": "rendering_video",
        "last_context": context
    }
    await store.save_user_state(user_id, new_state)
    
    try:
        # Simulate video rendering trigger
        # video_url = await trigger_render(context)
        
        # For now, just send a success message
        await line_bot.push_text_message(user_id, "🎉 สร้างวิดีโอสำเร็จ! (Simulated Video URL)")
        
        # Reset state
        await store.save_user_state(user_id, {"current_state": "idle", "last_context": {}})
        
    except Exception as e:
        logger.error("Error in state 2 rendering: %s", e)
        await line_bot.push_text_message(user_id, "เกิดข้อผิดพลาดในการสร้างวิดีโอ กรุณาลองใหม่อีกครั้ง")

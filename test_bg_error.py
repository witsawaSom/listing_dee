import asyncio
from app.api.v1.endpoints.line_webhook import _process_and_send_video_bg, _memory_state

async def main():
    user_id = "U_test_mock"
    listing_key = f"listing_{user_id}"
    _memory_state[listing_key] = {
        "condo_name": "Test Condo",
        "area": "Sukhumvit",
        "price_info": "1.5M",
        "room_size": "30",
        "contact_info": "0891234567",
        "selected_hooks": '[{"headline": "test headline"}]',
        "media_files": '[{"path": "uploaded_media/test.jpg"}]'
    }
    try:
        await _process_and_send_video_bg(user_id)
        print("Done process_and_send_video_bg!")
    except Exception as e:
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(main())

import asyncio
from app.api.v1.endpoints.line_webhook import _process_and_send_video_bg
from app.api.v1.endpoints.line_webhook import _memory_state

async def main():
    user_id = "Ucc1422b73af1e9e5ab58d46e1bd1c021"
    try:
        await _process_and_send_video_bg(user_id)
        print("Done!")
    except Exception as e:
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(main())

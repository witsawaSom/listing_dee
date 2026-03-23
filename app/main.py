from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_v1_router
from app.core.config import settings

app = FastAPI(
    title=settings.APP_NAME,
    description=settings.APP_DESCRIPTION,
    version=settings.APP_VERSION,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Routers
app.include_router(api_v1_router, prefix="/api/v1")

# Mount Static Files for Media
from fastapi.staticfiles import StaticFiles
import os

if not os.path.exists("uploaded_media"):
    os.makedirs("uploaded_media")
app.mount("/uploaded_media", StaticFiles(directory="uploaded_media"), name="uploaded_media")


@app.get("/", tags=["Health"])
async def root():
    return {"message": "Listing Dee API is running 🚀"}

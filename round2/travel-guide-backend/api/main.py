import os

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()  # lets FastAPI use the Django ORM, models and settings

from django.conf import settings  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from api.routers import auth, billing, chat, jobs, places, user  # noqa: E402

app = FastAPI(
    title="AI Travel Guide API",
    version="1.0.0",
    description="Upload a photo of a tourist attraction, get the place identified and a guide written for it.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

for module in (auth, places, jobs, chat, user, billing):
    app.include_router(module.router)

if settings.STORAGE_BACKEND == "local":  # serve uploaded photos in development
    os.makedirs(settings.MEDIA_ROOT, exist_ok=True)
    app.mount("/media", StaticFiles(directory=settings.MEDIA_ROOT), name="media")


@app.get("/health", tags=["Health"])
def health():
    return {"status": "ok"}

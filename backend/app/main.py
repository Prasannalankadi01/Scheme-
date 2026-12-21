from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api.admin import admin_router
from .api.auth import auth_router
from .api.routes import router, translate_texts
from .core.config import settings
from .core.database import init_db
from .graph.llm import get_llm
from .rag.store import get_store
from .schemas import TranslateRequest


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.validate_startup_security()
    init_db()
    get_store()  # build the FAISS index at startup
    get_llm()  # warm the primary LLM client at startup
    yield


app = FastAPI(title="JanSahayak AI API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-CSRF-Token"],
)
app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(router)


@app.post("/translate")
async def translate_alias(body: TranslateRequest):
    return await translate_texts(body)

from contextlib import asynccontextmanager

from fastapi import FastAPI

from .api.routes import router, translate_texts
from .core.database import init_db
from .graph.llm import get_llm
from .rag.store import get_store
from .schemas import TranslateRequest


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    get_store()  # build the FAISS index at startup
    get_llm()  # warm the primary LLM client at startup
    yield


app = FastAPI(title="JanSahayak AI API", version="1.0.0", lifespan=lifespan)
app.include_router(router)


@app.post("/translate")
async def translate_alias(body: TranslateRequest):
    return await translate_texts(body)

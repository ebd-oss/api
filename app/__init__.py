from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    from app.database import get_engine_cached

    get_engine_cached()
    yield


app = FastAPI(title="Emergency Bangladesh API", version="0.1.0", lifespan=lifespan)

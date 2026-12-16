from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import health_router, router
from app.db import Base, engine
from sample_app.app.main import router as demo_router


app = FastAPI(title="TestPilot", version="0.1.0", description="Deterministic API testing and regression platform")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type"],
)
app.include_router(health_router)
app.include_router(router)
app.include_router(demo_router, prefix="/demo")


@app.on_event("startup")
def create_tables():
    Base.metadata.create_all(bind=engine)
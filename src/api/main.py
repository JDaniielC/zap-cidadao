"""FastAPI application entry point."""

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from src.api.camara import router as camara_router
from src.api.cgu import router as cgu_router
from src.api.senado import router as senado_router
from src.api.tse import router as tse_router
from src.api.whatsapp import router as whatsapp_router
from src.db import get_db

app = FastAPI(
    title="Zap Cidadao API",
    description="API para dados politicos brasileiros — Camara, Senado, TSE e CGU",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

app.include_router(camara_router)
app.include_router(senado_router)
app.include_router(tse_router)
app.include_router(cgu_router)
app.include_router(whatsapp_router)


@app.get("/health", tags=["Health"])
def health(db=Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        tables = {
            "camara_deputados": db.execute(text("SELECT COUNT(*) FROM camara_deputados")).scalar(),
            "senado_senadores": db.execute(text("SELECT COUNT(*) FROM senado_senadores")).scalar(),
            "tse_candidatos": db.execute(text("SELECT COUNT(*) FROM tse_candidatos")).scalar(),
            "cgu_contratos": db.execute(text("SELECT COUNT(*) FROM cgu_contratos")).scalar(),
        }
        return {"status": "ok", "database": "connected", "tables": tables}
    except Exception as e:
        return {"status": "error", "database": str(e), "tables": None}

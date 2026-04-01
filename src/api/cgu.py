"""CGU (Portal da Transparencia) API routes."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text

from src.api.deps import pagination_params
from src.api.schemas import ContratoOut, DespesaOut, EmendaOut, PaginatedResponse
from src.db import get_db

router = APIRouter(prefix="/cgu", tags=["CGU - Transparencia"])


@router.get("/contratos", response_model=PaginatedResponse)
def list_contratos(
    orgao: str | None = Query(None, description="Agency name"),
    fornecedor: str | None = Query(None, description="Supplier name"),
    pag: dict = Depends(pagination_params),
    db=Depends(get_db),
):
    conditions = []
    params: dict = {}

    if orgao:
        conditions.append("orgao ILIKE :orgao")
        params["orgao"] = f"%{orgao}%"
    if fornecedor:
        conditions.append("fornecedor ILIKE :fornecedor")
        params["fornecedor"] = f"%{fornecedor}%"

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    total = db.execute(
        text(f"SELECT COUNT(*) FROM cgu_contratos {where}"), params
    ).scalar()

    rows = db.execute(
        text(f"SELECT * FROM cgu_contratos {where} ORDER BY data_inicio DESC NULLS LAST LIMIT :limit OFFSET :offset"),
        {**params, "limit": pag["per_page"], "offset": pag["offset"]},
    ).mappings().all()

    return PaginatedResponse(
        total=total, page=pag["page"], per_page=pag["per_page"],
        items=[ContratoOut(**r) for r in rows],
    )


@router.get("/despesas", response_model=PaginatedResponse)
def list_despesas(
    ano: int | None = Query(None, description="Year"),
    orgao: str | None = Query(None, description="Agency name"),
    funcao: str | None = Query(None, description="Function"),
    pag: dict = Depends(pagination_params),
    db=Depends(get_db),
):
    conditions = []
    params: dict = {}

    if ano:
        conditions.append("ano = :ano")
        params["ano"] = ano
    if orgao:
        conditions.append("orgao ILIKE :orgao")
        params["orgao"] = f"%{orgao}%"
    if funcao:
        conditions.append("funcao ILIKE :funcao")
        params["funcao"] = f"%{funcao}%"

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    total = db.execute(
        text(f"SELECT COUNT(*) FROM cgu_despesas {where}"), params
    ).scalar()

    rows = db.execute(
        text(f"SELECT * FROM cgu_despesas {where} ORDER BY ano DESC, mes DESC LIMIT :limit OFFSET :offset"),
        {**params, "limit": pag["per_page"], "offset": pag["offset"]},
    ).mappings().all()

    return PaginatedResponse(
        total=total, page=pag["page"], per_page=pag["per_page"],
        items=[DespesaOut(**r) for r in rows],
    )


@router.get("/emendas", response_model=PaginatedResponse)
def list_emendas(
    ano: int | None = Query(None, description="Year"),
    autor: str | None = Query(None, description="Author name"),
    funcao: str | None = Query(None, description="Function"),
    pag: dict = Depends(pagination_params),
    db=Depends(get_db),
):
    conditions = []
    params: dict = {}

    if ano:
        conditions.append("ano = :ano")
        params["ano"] = ano
    if autor:
        conditions.append("nome_autor ILIKE :autor")
        params["autor"] = f"%{autor}%"
    if funcao:
        conditions.append("funcao ILIKE :funcao")
        params["funcao"] = f"%{funcao}%"

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    total = db.execute(
        text(f"SELECT COUNT(*) FROM cgu_emendas {where}"), params
    ).scalar()

    rows = db.execute(
        text(f"SELECT * FROM cgu_emendas {where} ORDER BY ano DESC LIMIT :limit OFFSET :offset"),
        {**params, "limit": pag["per_page"], "offset": pag["offset"]},
    ).mappings().all()

    return PaginatedResponse(
        total=total, page=pag["page"], per_page=pag["per_page"],
        items=[EmendaOut(**r) for r in rows],
    )

"""Camara dos Deputados API routes."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text

from src.api.deps import pagination_params
from src.api.schemas import (
    DeputadoOut,
    PaginatedResponse,
    ProposicaoOut,
    VotacaoCamaraOut,
    VotoDeputadoOut,
)
from src.db import get_db

router = APIRouter(prefix="/camara", tags=["Camara dos Deputados"])


@router.get("/deputados", response_model=PaginatedResponse)
def list_deputados(
    partido: str | None = Query(None, description="Filter by party"),
    uf: str | None = Query(None, description="Filter by state"),
    nome: str | None = Query(None, description="Search by name"),
    ativo: bool | None = Query(None, description="Filter active/inactive"),
    pag: dict = Depends(pagination_params),
    db=Depends(get_db),
):
    conditions = []
    params: dict = {}

    if partido:
        conditions.append("sigla_partido = :partido")
        params["partido"] = partido.upper()
    if uf:
        conditions.append("sigla_uf = :uf")
        params["uf"] = uf.upper()
    if nome:
        conditions.append("nome ILIKE :nome")
        params["nome"] = f"%{nome}%"
    if ativo is not None:
        conditions.append("ativo = :ativo")
        params["ativo"] = ativo

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    total = db.execute(
        text(f"SELECT COUNT(*) FROM camara_deputados {where}"), params
    ).scalar()

    rows = db.execute(
        text(f"SELECT * FROM camara_deputados {where} ORDER BY nome LIMIT :limit OFFSET :offset"),
        {**params, "limit": pag["per_page"], "offset": pag["offset"]},
    ).mappings().all()

    return PaginatedResponse(
        total=total, page=pag["page"], per_page=pag["per_page"],
        items=[DeputadoOut(**r) for r in rows],
    )


@router.get("/deputados/{deputado_id}", response_model=DeputadoOut)
def get_deputado(deputado_id: int, db=Depends(get_db)):
    row = db.execute(
        text("SELECT * FROM camara_deputados WHERE id = :id"), {"id": deputado_id}
    ).mappings().first()
    if not row:
        raise HTTPException(404, "Deputado not found")
    return DeputadoOut(**row)


@router.get("/deputados/{deputado_id}/votos", response_model=PaginatedResponse)
def list_deputado_votos(
    deputado_id: int,
    pag: dict = Depends(pagination_params),
    db=Depends(get_db),
):
    dep = db.execute(
        text("SELECT id FROM camara_deputados WHERE id = :id"), {"id": deputado_id}
    ).first()
    if not dep:
        raise HTTPException(404, "Deputado not found")

    total = db.execute(
        text("SELECT COUNT(*) FROM vw_camara_como_votou WHERE deputado_id = :id"),
        {"id": deputado_id},
    ).scalar()

    rows = db.execute(
        text("""
            SELECT votacao_id, data_votacao, descricao, descricao_simples, tipo_voto
            FROM vw_camara_como_votou
            WHERE deputado_id = :id
            ORDER BY data_votacao DESC
            LIMIT :limit OFFSET :offset
        """),
        {"id": deputado_id, "limit": pag["per_page"], "offset": pag["offset"]},
    ).mappings().all()

    return PaginatedResponse(
        total=total, page=pag["page"], per_page=pag["per_page"],
        items=[VotoDeputadoOut(**r) for r in rows],
    )


@router.get("/votacoes", response_model=PaginatedResponse)
def list_votacoes(
    data_inicio: str | None = Query(None, description="Start date YYYY-MM-DD"),
    data_fim: str | None = Query(None, description="End date YYYY-MM-DD"),
    pag: dict = Depends(pagination_params),
    db=Depends(get_db),
):
    conditions = []
    params: dict = {}

    if data_inicio:
        conditions.append("data_votacao >= :data_inicio")
        params["data_inicio"] = data_inicio
    if data_fim:
        conditions.append("data_votacao <= :data_fim")
        params["data_fim"] = data_fim

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    total = db.execute(
        text(f"SELECT COUNT(*) FROM camara_votacoes {where}"), params
    ).scalar()

    rows = db.execute(
        text(f"SELECT * FROM camara_votacoes {where} ORDER BY data_votacao DESC LIMIT :limit OFFSET :offset"),
        {**params, "limit": pag["per_page"], "offset": pag["offset"]},
    ).mappings().all()

    return PaginatedResponse(
        total=total, page=pag["page"], per_page=pag["per_page"],
        items=[VotacaoCamaraOut(**r) for r in rows],
    )


@router.get("/proposicoes", response_model=PaginatedResponse)
def list_proposicoes(
    sigla_tipo: str | None = Query(None, description="Type: PL, PEC, MP..."),
    ano: int | None = Query(None, description="Year"),
    pag: dict = Depends(pagination_params),
    db=Depends(get_db),
):
    conditions = []
    params: dict = {}

    if sigla_tipo:
        conditions.append("sigla_tipo = :sigla_tipo")
        params["sigla_tipo"] = sigla_tipo.upper()
    if ano:
        conditions.append("ano = :ano")
        params["ano"] = ano

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    total = db.execute(
        text(f"SELECT COUNT(*) FROM camara_proposicoes {where}"), params
    ).scalar()

    rows = db.execute(
        text(f"SELECT * FROM camara_proposicoes {where} ORDER BY data_apresentacao DESC LIMIT :limit OFFSET :offset"),
        {**params, "limit": pag["per_page"], "offset": pag["offset"]},
    ).mappings().all()

    return PaginatedResponse(
        total=total, page=pag["page"], per_page=pag["per_page"],
        items=[ProposicaoOut(**r) for r in rows],
    )

"""Senado Federal API routes."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text

from src.api.deps import pagination_params
from src.api.schemas import (
    PaginatedResponse,
    SenadorOut,
    SessaoVotacaoOut,
    VotoSenadorOut,
)
from src.db import get_db

router = APIRouter(prefix="/senado", tags=["Senado Federal"])


@router.get("/senadores", response_model=PaginatedResponse)
def list_senadores(
    partido: str | None = Query(None, description="Filter by party"),
    uf: str | None = Query(None, description="Filter by state"),
    nome: str | None = Query(None, description="Search by name"),
    em_exercicio: bool | None = Query(None, description="Filter active"),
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
    if em_exercicio is not None:
        conditions.append("em_exercicio = :em_exercicio")
        params["em_exercicio"] = em_exercicio

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    total = db.execute(
        text(f"SELECT COUNT(*) FROM senado_senadores {where}"), params
    ).scalar()

    rows = db.execute(
        text(f"SELECT * FROM senado_senadores {where} ORDER BY nome LIMIT :limit OFFSET :offset"),
        {**params, "limit": pag["per_page"], "offset": pag["offset"]},
    ).mappings().all()

    return PaginatedResponse(
        total=total, page=pag["page"], per_page=pag["per_page"],
        items=[SenadorOut(**r) for r in rows],
    )


@router.get("/senadores/{codigo_parlamentar}", response_model=SenadorOut)
def get_senador(codigo_parlamentar: int, db=Depends(get_db)):
    row = db.execute(
        text("SELECT * FROM senado_senadores WHERE codigo_parlamentar = :id"),
        {"id": codigo_parlamentar},
    ).mappings().first()
    if not row:
        raise HTTPException(404, "Senador not found")
    return SenadorOut(**row)


@router.get("/senadores/{codigo_parlamentar}/votos", response_model=PaginatedResponse)
def list_senador_votos(
    codigo_parlamentar: int,
    pag: dict = Depends(pagination_params),
    db=Depends(get_db),
):
    sen = db.execute(
        text("SELECT codigo_parlamentar FROM senado_senadores WHERE codigo_parlamentar = :id"),
        {"id": codigo_parlamentar},
    ).first()
    if not sen:
        raise HTTPException(404, "Senador not found")

    total = db.execute(
        text("SELECT COUNT(*) FROM vw_senado_como_votou WHERE codigo_parlamentar = :id"),
        {"id": codigo_parlamentar},
    ).scalar()

    rows = db.execute(
        text("""
            SELECT codigo_sessao_votacao, data_sessao, identificacao_materia,
                   descricao_votacao, descricao_simples, voto
            FROM vw_senado_como_votou
            WHERE codigo_parlamentar = :id
            ORDER BY data_sessao DESC
            LIMIT :limit OFFSET :offset
        """),
        {"id": codigo_parlamentar, "limit": pag["per_page"], "offset": pag["offset"]},
    ).mappings().all()

    return PaginatedResponse(
        total=total, page=pag["page"], per_page=pag["per_page"],
        items=[VotoSenadorOut(**r) for r in rows],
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
        conditions.append("data_sessao >= :data_inicio")
        params["data_inicio"] = data_inicio
    if data_fim:
        conditions.append("data_sessao <= :data_fim")
        params["data_fim"] = data_fim

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    total = db.execute(
        text(f"SELECT COUNT(*) FROM senado_sessoes_votacao {where}"), params
    ).scalar()

    rows = db.execute(
        text(f"SELECT * FROM senado_sessoes_votacao {where} ORDER BY data_sessao DESC LIMIT :limit OFFSET :offset"),
        {**params, "limit": pag["per_page"], "offset": pag["offset"]},
    ).mappings().all()

    return PaginatedResponse(
        total=total, page=pag["page"], per_page=pag["per_page"],
        items=[SessaoVotacaoOut(**r) for r in rows],
    )

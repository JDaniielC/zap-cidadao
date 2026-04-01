"""TSE (candidates/elections) API routes."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text

from src.api.deps import pagination_params
from src.api.schemas import CandidatoOut, PaginatedResponse
from src.db import get_db

router = APIRouter(prefix="/tse", tags=["TSE - Eleicoes"])


@router.get("/candidatos", response_model=PaginatedResponse)
def list_candidatos(
    ano: int | None = Query(None, description="Election year"),
    cargo: str | None = Query(None, description="Office: DEPUTADO FEDERAL, SENADOR, PRESIDENTE..."),
    uf: str | None = Query(None, description="State"),
    partido: str | None = Query(None, description="Party"),
    nome: str | None = Query(None, description="Search by name"),
    situacao: str | None = Query(None, description="Result: ELEITO, NAO ELEITO..."),
    pag: dict = Depends(pagination_params),
    db=Depends(get_db),
):
    conditions = []
    params: dict = {}

    if ano:
        conditions.append("ano_eleicao = :ano")
        params["ano"] = ano
    if cargo:
        conditions.append("descricao_cargo ILIKE :cargo")
        params["cargo"] = f"%{cargo}%"
    if uf:
        conditions.append("sigla_uf = :uf")
        params["uf"] = uf.upper()
    if partido:
        conditions.append("sigla_partido = :partido")
        params["partido"] = partido.upper()
    if nome:
        conditions.append("nome_candidato ILIKE :nome")
        params["nome"] = f"%{nome}%"
    if situacao:
        conditions.append("situacao ILIKE :situacao")
        params["situacao"] = f"%{situacao}%"

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    total = db.execute(
        text(f"SELECT COUNT(*) FROM tse_candidatos {where}"), params
    ).scalar()

    rows = db.execute(
        text(f"SELECT * FROM tse_candidatos {where} ORDER BY ano_eleicao DESC, nome_candidato LIMIT :limit OFFSET :offset"),
        {**params, "limit": pag["per_page"], "offset": pag["offset"]},
    ).mappings().all()

    return PaginatedResponse(
        total=total, page=pag["page"], per_page=pag["per_page"],
        items=[CandidatoOut(**r) for r in rows],
    )

"""ETL for the Camara dos Deputados API (api.camara.leg.br/v2)."""

import logging
from calendar import monthrange
from datetime import date

import httpx
from sqlalchemy import text
from tenacity import retry, stop_after_attempt, wait_exponential

from src.config import settings
from src.db import SessionLocal

logger = logging.getLogger(__name__)

HEADERS = {"Accept": "application/json"}
TIMEOUT = 30.0


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=30))
def _fetch(path: str, params: dict | None = None) -> dict:
    """Make an HTTP GET request to the Camara API with retry."""
    url = f"{settings.camara_base_url}{path}"
    with httpx.Client(timeout=TIMEOUT) as client:
        resp = client.get(url, headers=HEADERS, params=params)
        resp.raise_for_status()
        return resp.json()


# ------------------------------------------------------------------
# Deputies
# ------------------------------------------------------------------

def sync_deputados() -> int:
    """Sync all active deputies from the current legislature."""
    logger.info("Starting deputies sync...")
    page = 1
    total = 0

    db = SessionLocal()
    try:
        while True:
            data = _fetch("/deputados", {
                "ordem": "ASC",
                "ordenarPor": "nome",
                "itens": settings.camara_items_per_page,
                "pagina": page,
            })

            if not data.get("dados"):
                break

            for dep in data["dados"]:
                db.execute(text("""
                    INSERT INTO camara_deputados (id, nome, sigla_partido, sigla_uf,
                        id_legislatura, url_foto, email, updated_at)
                    VALUES (:id, :nome, :partido, :uf, :leg, :foto, :email, NOW())
                    ON CONFLICT (id) DO UPDATE SET
                        nome = EXCLUDED.nome,
                        sigla_partido = EXCLUDED.sigla_partido,
                        sigla_uf = EXCLUDED.sigla_uf,
                        url_foto = EXCLUDED.url_foto,
                        email = EXCLUDED.email,
                        updated_at = NOW()
                """), {
                    "id": dep["id"],
                    "nome": dep["nome"],
                    "partido": dep.get("siglaPartido"),
                    "uf": dep.get("siglaUf"),
                    "leg": dep.get("idLegislatura"),
                    "foto": dep.get("urlFoto"),
                    "email": dep.get("email"),
                })
                total += 1

            db.commit()
            logger.info(f"  Page {page}: {len(data['dados'])} deputies")

            links = {l["rel"]: l["href"] for l in data.get("links", [])}
            if "next" not in links:
                break
            page += 1

        _log_sync(db, "camara", "/deputados", total, 0)
        logger.info(f"Deputies sync complete: {total} records")
        return total
    finally:
        db.close()


def enrich_deputados() -> int:
    """Fetch detailed profile for each deputy (office, birthdate, etc.)."""
    logger.info("Enriching deputy profiles...")
    db = SessionLocal()
    enriched = 0

    try:
        rows = db.execute(text(
            "SELECT id FROM camara_deputados WHERE data_nascimento IS NULL ORDER BY id"
        )).fetchall()

        for (dep_id,) in rows:
            try:
                data = _fetch(f"/deputados/{dep_id}")
                d = data.get("dados", {})
                status = d.get("ultimoStatus", {})
                office = status.get("gabinete", {})

                db.execute(text("""
                    UPDATE camara_deputados SET
                        nome_civil = :nome_civil,
                        sexo = :sexo,
                        data_nascimento = :nasc,
                        escolaridade = :escol,
                        municipio_nascimento = :mun,
                        uf_nascimento = :uf_nasc,
                        situacao = :sit,
                        condicao_eleitoral = :cond,
                        gabinete_sala = :sala,
                        gabinete_predio = :predio,
                        gabinete_telefone = :tel,
                        updated_at = NOW()
                    WHERE id = :id
                """), {
                    "id": dep_id,
                    "nome_civil": d.get("nomeCivil"),
                    "sexo": d.get("sexo"),
                    "nasc": d.get("dataNascimento"),
                    "escol": d.get("escolaridade"),
                    "mun": d.get("municipioNascimento"),
                    "uf_nasc": d.get("ufNascimento"),
                    "sit": status.get("situacao"),
                    "cond": status.get("condicaoEleitoral"),
                    "sala": office.get("sala"),
                    "predio": office.get("predio"),
                    "tel": office.get("telefone"),
                })
                enriched += 1

                if enriched % 50 == 0:
                    db.commit()
                    logger.info(f"  Enriched: {enriched}/{len(rows)}")

            except Exception as e:
                logger.warning(f"  Error enriching deputy {dep_id}: {e}")
                continue

        db.commit()
        logger.info(f"Enrichment complete: {enriched} profiles updated")
        return enriched
    finally:
        db.close()


# ------------------------------------------------------------------
# Votes
# ------------------------------------------------------------------

def sync_votacoes(data_inicio: date | None = None, data_fim: date | None = None) -> int:
    """Sync roll-call votes and individual deputy votes.

    The Camara API rejects date ranges that are too long (400 Bad Request),
    so we split into monthly chunks.
    """
    if not data_inicio:
        data_inicio = date(2025, 1, 1)
    if not data_fim:
        data_fim = date.today()

    logger.info(f"Syncing votes: {data_inicio} to {data_fim}")
    db = SessionLocal()
    total_votes = 0
    total_individual = 0

    try:
        for chunk_start, chunk_end in _generate_monthly_chunks(data_inicio, data_fim):
            logger.info(f"  Chunk: {chunk_start} to {chunk_end}")
            page = 1

            while True:
                try:
                    data = _fetch("/votacoes", {
                        "dataInicio": chunk_start.isoformat(),
                        "dataFim": chunk_end.isoformat(),
                        "ordem": "DESC",
                        "ordenarPor": "dataHoraRegistro",
                        "itens": settings.camara_items_per_page,
                        "pagina": page,
                    })
                except Exception as e:
                    logger.warning(f"  Error on chunk {chunk_start}-{chunk_end} page {page}: {e}")
                    break

                if not data.get("dados"):
                    break

                for vot in data["dados"]:
                    vot_id = vot["id"]

                    try:
                        db.execute(text("""
                            INSERT INTO camara_votacoes (id, data_votacao, data_hora_registro,
                                sigla_orgao, descricao, aprovacao)
                            VALUES (:id, :data, :dhr, :orgao, :desc, :aprov)
                            ON CONFLICT (id) DO NOTHING
                        """), {
                            "id": vot_id,
                            "data": vot.get("data"),
                            "dhr": vot.get("dataHoraRegistro"),
                            "orgao": vot.get("siglaOrgao"),
                            "desc": vot.get("descricao"),
                            "aprov": vot.get("aprovacao"),
                        })
                        total_votes += 1

                        # Fetch individual votes (only roll-call votes return data)
                        try:
                            votes_data = _fetch(f"/votacoes/{vot_id}/votos")
                            votes = votes_data.get("dados", [])
                            for v in votes:
                                dep = v.get("deputado_", {})
                                dep_id = dep.get("id")
                                if not dep_id:
                                    continue

                                # Ensure deputy exists (may be a substitute or former member)
                                db.execute(text("""
                                    INSERT INTO camara_deputados (id, nome, sigla_partido, sigla_uf,
                                        url_foto, email, updated_at)
                                    VALUES (:id, :nome, :partido, :uf, :foto, :email, NOW())
                                    ON CONFLICT (id) DO NOTHING
                                """), {
                                    "id": dep_id,
                                    "nome": dep.get("nome"),
                                    "partido": dep.get("siglaPartido"),
                                    "uf": dep.get("siglaUf"),
                                    "foto": dep.get("urlFoto"),
                                    "email": dep.get("email"),
                                })

                                db.execute(text("""
                                    INSERT INTO camara_votos (votacao_id, deputado_id, tipo_voto, data_registro_voto)
                                    VALUES (:vot_id, :dep_id, :voto, :data_reg)
                                    ON CONFLICT (votacao_id, deputado_id) DO NOTHING
                                """), {
                                    "vot_id": vot_id,
                                    "dep_id": dep_id,
                                    "voto": v.get("tipoVoto"),
                                    "data_reg": v.get("dataRegistroVoto"),
                                })
                                total_individual += 1
                        except Exception as e:
                            db.rollback()
                            logger.debug(f"  No individual votes for {vot_id}: {e}")
                    except Exception as e:
                        db.rollback()
                        logger.warning(f"  Error saving vote {vot_id}: {e}")

                db.commit()
                logger.info(f"    Page {page}: {len(data['dados'])} votes")

                links = {l["rel"]: l["href"] for l in data.get("links", [])}
                if "next" not in links:
                    break
                page += 1

        _log_sync(db, "camara", "/votacoes", total_votes, total_individual)
        logger.info(f"Votes sync complete: {total_votes} votes, {total_individual} individual")
        return total_votes
    finally:
        db.close()


def _generate_monthly_chunks(start: date, end: date) -> list[tuple[date, date]]:
    """Generate (start, end) pairs for monthly chunks between two dates."""
    chunks = []
    current = start
    while current <= end:
        last_day = monthrange(current.year, current.month)[1]
        chunk_end = date(current.year, current.month, last_day)
        if chunk_end > end:
            chunk_end = end
        chunks.append((current, chunk_end))
        if current.month == 12:
            current = date(current.year + 1, 1, 1)
        else:
            current = date(current.year, current.month + 1, 1)
    return chunks


# ------------------------------------------------------------------
# Bills / Propositions
# ------------------------------------------------------------------

def sync_proposicoes(sigla_tipo: str = "PL", ano: int | None = None) -> int:
    """Sync legislative propositions (PLs, PECs, etc.)."""
    if not ano:
        ano = date.today().year

    logger.info(f"Syncing propositions: {sigla_tipo} {ano}")
    db = SessionLocal()
    page = 1
    total = 0

    try:
        while True:
            data = _fetch("/proposicoes", {
                "siglaTipo": sigla_tipo,
                "ano": ano,
                "ordem": "DESC",
                "ordenarPor": "id",
                "itens": settings.camara_items_per_page,
                "pagina": page,
            })

            if not data.get("dados"):
                break

            for prop in data["dados"]:
                db.execute(text("""
                    INSERT INTO camara_proposicoes (id, sigla_tipo, numero, ano, ementa, data_apresentacao, uri)
                    VALUES (:id, :tipo, :num, :ano, :ementa, :data, :uri)
                    ON CONFLICT (id) DO UPDATE SET
                        ementa = EXCLUDED.ementa,
                        updated_at = NOW()
                """), {
                    "id": prop["id"],
                    "tipo": prop.get("siglaTipo"),
                    "num": prop.get("numero"),
                    "ano": prop.get("ano") if prop.get("ano", 0) > 0 else None,
                    "ementa": prop.get("ementa"),
                    "data": prop.get("dataApresentacao"),
                    "uri": prop.get("uri"),
                })
                total += 1

            db.commit()
            logger.info(f"  Page {page}: {len(data['dados'])} propositions")

            links = {l["rel"]: l["href"] for l in data.get("links", [])}
            if "next" not in links:
                break
            page += 1

        _log_sync(db, "camara", f"/proposicoes?siglaTipo={sigla_tipo}", total, 0)
        logger.info(f"Propositions sync complete: {total} records")
        return total
    finally:
        db.close()


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _log_sync(db, source: str, endpoint: str, new_records: int, updated_records: int):
    """Log a sync operation to the sync_log table."""
    db.execute(text("""
        INSERT INTO sync_log (fonte, endpoint, registros_novos, registros_atualizados, http_status)
        VALUES (:fonte, :endpoint, :novos, :atualizados, 200)
    """), {"fonte": source, "endpoint": endpoint, "novos": new_records, "atualizados": updated_records})
    db.commit()

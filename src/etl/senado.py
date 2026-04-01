"""ETL for the Senado Federal API.

Primary endpoint: GET /dadosabertos/votacao (JSON, not deprecated)
Complementary: GET /plenario/votacao/orientacaoBancada/{YYYYMMDD}
Senator list: GET /senador/lista/atual (XML)
"""

import logging
import xml.etree.ElementTree as ET
from datetime import date

import httpx
from sqlalchemy import text
from tenacity import retry, stop_after_attempt, wait_exponential

from src.config import settings
from src.db import SessionLocal

logger = logging.getLogger(__name__)

TIMEOUT = 30.0


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=30))
def _fetch_json(path: str, params: dict | None = None) -> dict | list:
    """Make an HTTP GET request expecting JSON response."""
    url = f"{settings.senado_base_url}{path}"
    with httpx.Client(timeout=TIMEOUT) as client:
        resp = client.get(url, params=params)
        resp.raise_for_status()
        return resp.json()


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=30))
def _fetch_xml(path: str) -> ET.Element:
    """Make an HTTP GET request expecting XML response."""
    url = f"{settings.senado_base_url}{path}"
    with httpx.Client(timeout=TIMEOUT) as client:
        resp = client.get(url)
        resp.raise_for_status()
        return ET.fromstring(resp.text)


# ------------------------------------------------------------------
# Senators
# ------------------------------------------------------------------

def sync_senadores() -> int:
    """Sync active senators list (XML endpoint)."""
    logger.info("Starting senators sync...")
    root = _fetch_xml("/senador/lista/atual")
    db = SessionLocal()
    total = 0

    try:
        for parl in root.iter("Parlamentar"):
            ident = parl.find("IdentificacaoParlamentar")
            if ident is None:
                continue

            code = int(ident.findtext("CodigoParlamentar", "0"))
            if code == 0:
                continue

            db.execute(text("""
                INSERT INTO senado_senadores (codigo_parlamentar, nome, nome_completo,
                    sexo, sigla_partido, sigla_uf, email, url_foto, url_pagina, updated_at)
                VALUES (:cod, :nome, :nome_comp, :sexo, :partido, :uf, :email, :foto, :pagina, NOW())
                ON CONFLICT (codigo_parlamentar) DO UPDATE SET
                    nome = EXCLUDED.nome,
                    sigla_partido = EXCLUDED.sigla_partido,
                    sigla_uf = EXCLUDED.sigla_uf,
                    email = EXCLUDED.email,
                    url_foto = EXCLUDED.url_foto,
                    updated_at = NOW()
            """), {
                "cod": code,
                "nome": ident.findtext("NomeParlamentar"),
                "nome_comp": ident.findtext("NomeCompletoParlamentar"),
                "sexo": (ident.findtext("SexoParlamentar") or "")[:1],
                "partido": ident.findtext("SiglaPartidoParlamentar"),
                "uf": ident.findtext("UfParlamentar"),
                "email": ident.findtext("EmailParlamentar"),
                "foto": ident.findtext("UrlFotoParlamentar"),
                "pagina": ident.findtext("UrlPaginaParlamentar"),
            })
            total += 1

        db.commit()
        _log_sync(db, "senado", "/senador/lista/atual", total, 0)
        logger.info(f"Senators sync complete: {total} records")
        return total
    finally:
        db.close()


# ------------------------------------------------------------------
# Votes (new endpoint: GET /votacao)
# ------------------------------------------------------------------

def sync_votacoes(data_inicio: date | None = None, data_fim: date | None = None) -> tuple[int, int]:
    """Sync voting sessions and individual senator votes via the new /votacao endpoint.

    The Senate API also rejects date ranges that are too long (400 Bad Request),
    so we split into monthly chunks — same approach as the Camara ETL.
    """
    if not data_inicio:
        data_inicio = date(2025, 1, 1)
    if not data_fim:
        data_fim = date.today()

    logger.info(f"Syncing Senate votes: {data_inicio} to {data_fim}")

    all_sessions = []
    for chunk_start, chunk_end in _generate_monthly_chunks(data_inicio, data_fim):
        logger.info(f"  Chunk: {chunk_start} to {chunk_end}")
        try:
            data = _fetch_json("/votacao", {
                "dataInicio": chunk_start.isoformat(),
                "dataFim": chunk_end.isoformat(),
            })
        except Exception as e:
            logger.warning(f"  Error on chunk {chunk_start}-{chunk_end}: {e}")
            continue

        # Response can be a direct list or a dict with a key
        sessions = data if isinstance(data, list) else data.get("ListaVotacoes", data.get("dados", []))
        if isinstance(sessions, dict):
            sessions = sessions.get("Votacoes", sessions.get("votacoes", []))
        if sessions:
            all_sessions.extend(sessions)

    sessions = all_sessions

    db = SessionLocal()
    total_sessions = 0
    total_votes = 0

    try:
        for session in sessions:
            session_vote_code = _safe_int(session.get("codigoSessaoVotacao"))
            if not session_vote_code:
                continue

            try:
                db.execute(text("""
                    INSERT INTO senado_sessoes_votacao (
                        codigo_sessao_votacao, codigo_sessao, codigo_sessao_legislativa,
                        sigla_tipo_sessao, numero_sessao, data_sessao, sequencial_sessao,
                        votacao_secreta, descricao_votacao, resultado_votacao,
                        codigo_materia, sigla_materia, numero_materia, ano_materia,
                        identificacao_materia, ementa, id_processo,
                        total_votos_sim, total_votos_nao, total_votos_abstencao, updated_at
                    ) VALUES (
                        :csv, :cs, :csl, :sts, :ns, :ds, :seq,
                        :sec, :desc, :res,
                        :cm, :sm, :nm, :am, :im, :em, :ip,
                        :tsim, :tnao, :tabs, NOW()
                    )
                    ON CONFLICT (codigo_sessao_votacao) DO UPDATE SET
                        resultado_votacao = EXCLUDED.resultado_votacao,
                        total_votos_sim = EXCLUDED.total_votos_sim,
                        total_votos_nao = EXCLUDED.total_votos_nao,
                        total_votos_abstencao = EXCLUDED.total_votos_abstencao,
                        updated_at = NOW()
                """), {
                    "csv": session_vote_code,
                    "cs": _safe_int(session.get("codigoSessao")),
                    "csl": _safe_int(session.get("codigoSessaoLegislativa")),
                    "sts": session.get("siglaTipoSessao"),
                    "ns": _safe_int(session.get("numeroSessao")),
                    "ds": session.get("dataSessao"),
                    "seq": _safe_int(session.get("sequencialSessao")),
                    "sec": session.get("votacaoSecreta") in (True, "S", "s", "Sim", "sim"),
                    "desc": session.get("descricaoVotacao"),
                    "res": session.get("resultadoVotacao"),
                    "cm": _safe_int(session.get("codigoMateria")),
                    "sm": session.get("sigla"),
                    "nm": session.get("numero"),
                    "am": _safe_int(session.get("ano")),
                    "im": session.get("identificacao"),
                    "em": session.get("ementa"),
                    "ip": _safe_int(session.get("idProcesso")),
                    "tsim": _safe_int(session.get("totalVotosSim")),
                    "tnao": _safe_int(session.get("totalVotosNao")),
                    "tabs": _safe_int(session.get("totalVotosAbstencao")),
                })
                total_sessions += 1

                # Individual votes
                for vote in session.get("votos", []):
                    senator_code = _safe_int(vote.get("codigoParlamentar"))
                    if not senator_code:
                        continue

                    # Ensure senator exists in the table
                    db.execute(text("""
                        INSERT INTO senado_senadores (codigo_parlamentar, nome, sexo, sigla_partido, sigla_uf)
                        VALUES (:cod, :nome, :sexo, :partido, :uf)
                        ON CONFLICT (codigo_parlamentar) DO NOTHING
                    """), {
                        "cod": senator_code,
                        "nome": vote.get("nomeParlamentar"),
                        "sexo": (vote.get("sexoParlamentar") or "")[:1],
                        "partido": vote.get("siglaPartidoParlamentar"),
                        "uf": vote.get("siglaUFParlamentar"),
                    })

                    db.execute(text("""
                        INSERT INTO senado_votos (codigo_sessao_votacao, codigo_parlamentar, voto, descricao_voto)
                        VALUES (:csv, :cp, :voto, :desc)
                        ON CONFLICT (codigo_sessao_votacao, codigo_parlamentar) DO NOTHING
                    """), {
                        "csv": session_vote_code,
                        "cp": senator_code,
                        "voto": vote.get("siglaVotoParlamentar"),
                        "desc": vote.get("descricaoVotoParlamentar"),
                    })
                    total_votes += 1

            except Exception as e:
                db.rollback()
                logger.warning(f"  Error saving session {session_vote_code}: {e}")

        db.commit()
        _log_sync(db, "senado", "/votacao", total_sessions, total_votes)
        logger.info(f"Senate sync complete: {total_sessions} sessions, {total_votes} votes")
        return total_sessions, total_votes
    finally:
        db.close()


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _generate_monthly_chunks(start: date, end: date) -> list[tuple[date, date]]:
    """Generate (start, end) pairs for monthly chunks between two dates."""
    from calendar import monthrange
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


def _safe_int(val) -> int | None:
    """Safely convert a value to int, returning None on failure."""
    if val is None:
        return None
    try:
        return int(val)
    except (ValueError, TypeError):
        return None


def _log_sync(db, source: str, endpoint: str, new_records: int, updated_records: int):
    """Log a sync operation to the sync_log table."""
    db.execute(text("""
        INSERT INTO sync_log (fonte, endpoint, registros_novos, registros_atualizados, http_status)
        VALUES (:fonte, :endpoint, :novos, :atualizados, 200)
    """), {"fonte": source, "endpoint": endpoint, "novos": new_records, "atualizados": updated_records})
    db.commit()

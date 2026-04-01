"""ETL for Tribunal Superior Eleitoral (TSE) data via Open Data Portal.

Source: https://dadosabertos.tse.jus.br
CKAN API: https://dadosabertos.tse.jus.br/api/3/action

TSE CSVs use Latin-1 encoding, semicolon delimiter, and quoted fields.
The ZIP contains one CSV per state.

Office codes (CD_CARGO):
    1 = President, 3 = Governor, 5 = Senator, 6 = Federal Deputy,
    7 = State Deputy, 8 = District Deputy (Brasilia)
"""

import io
import logging
import zipfile

import httpx
import pandas as pd
from sqlalchemy import text
from tenacity import retry, stop_after_attempt, wait_exponential

from src.config import settings
from src.db import SessionLocal

logger = logging.getLogger(__name__)

TIMEOUT = 120.0
CHUNK_SIZE = 10_000

RELEVANT_OFFICES = {1, 3, 5, 6, 7, 8}

_CDN_CANDIDATES = (
    "https://cdn.tse.jus.br/estatistica/sead/odsele/"
    "consulta_cand/consulta_cand_{year}.zip"
)

# Columns we need from the candidates CSV
_CAND_COLS = [
    "ANO_ELEICAO",
    "NR_TURNO",
    "SG_UF",
    "CD_CARGO",
    "DS_CARGO",
    "NR_CANDIDATO",
    "NM_CANDIDATO",
    "NM_URNA_CANDIDATO",
    "SG_PARTIDO",
    "DS_SITUACAO_CANDIDATURA",
    "DS_SIT_TOT_TURNO",
    "DS_EMAIL",
    "SQ_CANDIDATO",
]


# ------------------------------------------------------------------
# Download
# ------------------------------------------------------------------

@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=5, max=60))
def _download_zip(url: str) -> bytes:
    """Download a ZIP file into memory (with retry)."""
    logger.info(f"Downloading {url} ...")
    with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client:
        resp = client.get(url)
        resp.raise_for_status()
        logger.info(f"  Download complete: {len(resp.content) / 1_048_576:.1f} MB")
        return resp.content


# ------------------------------------------------------------------
# CSV reading from ZIP
# ------------------------------------------------------------------

def _iter_csv_from_zip(
    zip_bytes: bytes,
    filename_prefix: str,
    usecols: list[str] | None = None,
) -> pd.DataFrame:
    """Extract and concatenate all CSVs from a ZIP matching the given prefix."""
    frames: list[pd.DataFrame] = []
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        csv_names = sorted(
            n for n in zf.namelist()
            if n.lower().endswith(".csv") and filename_prefix.lower() in n.lower()
        )
        if not csv_names:
            logger.warning(f"No CSV with prefix '{filename_prefix}' found in ZIP.")
            return pd.DataFrame()

        logger.info(f"  CSVs found: {len(csv_names)} files")

        for csv_name in csv_names:
            logger.info(f"  Reading {csv_name} ...")
            with zf.open(csv_name) as csv_file:
                reader = pd.read_csv(
                    csv_file,
                    sep=";",
                    encoding="latin-1",
                    dtype=str,
                    usecols=usecols,
                    chunksize=CHUNK_SIZE,
                    quotechar='"',
                    on_bad_lines="warn",
                )
                for chunk in reader:
                    frames.append(chunk)

    if not frames:
        return pd.DataFrame()

    df = pd.concat(frames, ignore_index=True)
    logger.info(f"  Total rows read: {len(df):,}")
    return df


# ------------------------------------------------------------------
# CKAN discovery (falls back to CDN URL)
# ------------------------------------------------------------------

@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=30))
def _discover_resources(package_id: str) -> list[dict]:
    """Query the TSE CKAN API to list resources for a dataset."""
    url = f"{settings.tse_ckan_url}/package_show"
    with httpx.Client(timeout=30, follow_redirects=True) as client:
        resp = client.get(url, params={"id": package_id})
        resp.raise_for_status()
        data = resp.json()

    if not data.get("success"):
        raise RuntimeError(f"CKAN returned success=false for {package_id}")

    resources = data["result"]["resources"]
    logger.info(f"CKAN: {len(resources)} resources in '{package_id}'")
    return [
        {"name": r.get("name", ""), "url": r["url"], "format": r.get("format", "")}
        for r in resources
    ]


def _resolve_candidates_url(year: int) -> str:
    """Try CKAN discovery first; fall back to CDN pattern."""
    try:
        resources = _discover_resources(f"candidatos-{year}")
        for r in resources:
            if "candidatos" in r["name"].lower():
                return r["url"]
    except Exception as e:
        logger.warning(f"CKAN discovery failed for candidatos-{year}: {e}")
    return _CDN_CANDIDATES.format(year=year)


# ------------------------------------------------------------------
# Sync: Candidates (includes election results)
# ------------------------------------------------------------------

def sync_candidatos(year: int = 2022) -> int:
    """Download and import candidates for an election year.

    Includes DS_SIT_TOT_TURNO (election result: ELEITO, NAO ELEITO, etc.)
    directly from the candidates CSV — no need for a separate results table.
    """
    logger.info(f"=== TSE sync_candidatos {year} ===")

    url = _resolve_candidates_url(year)
    zip_bytes = _download_zip(url)

    df = _iter_csv_from_zip(zip_bytes, filename_prefix="consulta_cand", usecols=_CAND_COLS)

    if df.empty:
        logger.warning("Candidates DataFrame is empty — nothing to import.")
        return 0

    df["CD_CARGO"] = pd.to_numeric(df["CD_CARGO"], errors="coerce")
    df["ANO_ELEICAO"] = pd.to_numeric(df["ANO_ELEICAO"], errors="coerce")
    df["NR_TURNO"] = pd.to_numeric(df["NR_TURNO"], errors="coerce")

    df = df[df["CD_CARGO"].isin(RELEVANT_OFFICES)].copy()
    logger.info(f"  After office filter: {len(df):,} candidates")

    df.drop_duplicates(
        subset=["ANO_ELEICAO", "SG_UF", "CD_CARGO", "NR_CANDIDATO"],
        keep="first",
        inplace=True,
    )
    logger.info(f"  After deduplication: {len(df):,} unique candidates")

    db = SessionLocal()
    total = 0
    errors = 0

    try:
        for start in range(0, len(df), CHUNK_SIZE):
            batch = df.iloc[start : start + CHUNK_SIZE]

            for _, row in batch.iterrows():
                try:
                    db.execute(
                        text("""
                            INSERT INTO tse_candidatos (
                                ano_eleicao, turno, sigla_uf, codigo_cargo,
                                descricao_cargo, numero_candidato, nome_candidato,
                                nome_urna, sigla_partido, situacao, email
                            ) VALUES (
                                :ano, :turno, :uf, :cd_cargo,
                                :ds_cargo, :nr_cand, :nm_cand,
                                :nm_urna, :partido, :situacao, :email
                            )
                            ON CONFLICT (ano_eleicao, sigla_uf, codigo_cargo, numero_candidato)
                            DO UPDATE SET
                                nome_candidato = EXCLUDED.nome_candidato,
                                nome_urna = EXCLUDED.nome_urna,
                                sigla_partido = EXCLUDED.sigla_partido,
                                situacao = EXCLUDED.situacao,
                                descricao_cargo = EXCLUDED.descricao_cargo,
                                email = EXCLUDED.email
                        """),
                        {
                            "ano": _safe_int(row["ANO_ELEICAO"]),
                            "turno": _safe_int(row["NR_TURNO"]),
                            "uf": _clean_str(row.get("SG_UF")),
                            "cd_cargo": _safe_int(row["CD_CARGO"]),
                            "ds_cargo": _clean_str(row.get("DS_CARGO")),
                            "nr_cand": _clean_str(row.get("NR_CANDIDATO")),
                            "nm_cand": _clean_str(row.get("NM_CANDIDATO")),
                            "nm_urna": _clean_str(row.get("NM_URNA_CANDIDATO")),
                            "partido": _clean_str(row.get("SG_PARTIDO")),
                            "situacao": _clean_str(row.get("DS_SIT_TOT_TURNO")),
                            "email": _clean_str(row.get("DS_EMAIL")),
                        },
                    )
                    total += 1
                except Exception as e:
                    errors += 1
                    if errors <= 5:
                        logger.warning(f"  Error inserting candidate: {e}")

            db.commit()
            logger.info(f"  Batch {start // CHUNK_SIZE + 1}: {min(start + CHUNK_SIZE, len(df)):,}/{len(df):,}")

        _log_sync(db, "tse", f"candidatos-{year}", total, errors)
        logger.info(f"sync_candidatos complete: {total:,} inserted/updated, {errors:,} errors")
        return total

    except Exception as e:
        db.rollback()
        _log_sync_error(db, "tse", f"candidatos-{year}", str(e))
        logger.error(f"Fatal error in sync_candidatos: {e}")
        raise
    finally:
        db.close()


# ------------------------------------------------------------------
# Full pipeline
# ------------------------------------------------------------------

def sync_tse(year: int = 2022) -> dict:
    """Run the TSE ETL pipeline for an election year.

    Imports candidates with election results (ELEITO/NAO ELEITO) directly
    from the candidates CSV. No separate results table needed.
    """
    logger.info(f"{'=' * 60}")
    logger.info(f"TSE — Pipeline for {year}")
    logger.info(f"{'=' * 60}")

    candidates = sync_candidatos(year)

    return {"year": year, "candidates": candidates}


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _safe_int(val) -> int | None:
    """Safely convert to int (handles pandas floats, strings, NaN)."""
    if val is None:
        return None
    try:
        if isinstance(val, float) and pd.isna(val):
            return None
        return int(float(val))
    except (ValueError, TypeError):
        return None


def _clean_str(val) -> str | None:
    """Clean TSE strings: strip quotes, replace '#NULO#' and '#NE#' with None."""
    if val is None:
        return None
    if isinstance(val, float) and pd.isna(val):
        return None
    s = str(val).strip().strip('"')
    if s in ("#NULO#", "#NE#", "#NULO", "-1", "-3", ""):
        return None
    return s


def _log_sync(db, source: str, endpoint: str, new_records: int, updated_records: int):
    """Log a sync operation to the sync_log table."""
    db.execute(text("""
        INSERT INTO sync_log (fonte, endpoint, registros_novos, registros_atualizados, http_status)
        VALUES (:fonte, :endpoint, :novos, :atualizados, 200)
    """), {"fonte": source, "endpoint": endpoint, "novos": new_records, "atualizados": updated_records})
    db.commit()


def _log_sync_error(db, source: str, endpoint: str, error: str):
    """Log an error to the sync_log table."""
    try:
        db.execute(text("""
            INSERT INTO sync_log (fonte, endpoint, registros_novos, registros_atualizados, http_status, erro)
            VALUES (:fonte, :endpoint, 0, 0, 500, :erro)
        """), {"fonte": source, "endpoint": endpoint, "erro": error[:500]})
        db.commit()
    except Exception:
        logger.warning("Could not log error to sync_log")

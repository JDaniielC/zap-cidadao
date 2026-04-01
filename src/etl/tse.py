"""ETL para dados do Tribunal Superior Eleitoral (TSE) via Portal de Dados Abertos.

Fonte: https://dadosabertos.tse.jus.br
API CKAN: https://dadosabertos.tse.jus.br/api/3/action

Estrutura dos dados do TSE
==========================

O TSE disponibiliza dados eleitorais em arquivos CSV compactados (ZIP),
organizados por ano de eleicao. Os dois conjuntos principais sao:

1. **Candidatos** (package_id: ``candidatos-{ano}``)
   Recurso principal: ``consulta_cand_{ano}.zip``
   URL: ``https://cdn.tse.jus.br/estatistica/sead/odsele/consulta_cand/consulta_cand_{ano}.zip``

   O ZIP contem um CSV por estado (ex: ``consulta_cand_2022_BR.csv``,
   ``consulta_cand_2022_SP.csv``, etc.), delimitado por ``;`` e codificado
   em Latin-1 (ISO-8859-1). Todas as colunas sao strings entre aspas.

   Colunas principais do CSV ``consulta_cand``::

       DT_GERACAO, HH_GERACAO, ANO_ELEICAO, CD_TIPO_ELEICAO, NM_TIPO_ELEICAO,
       NR_TURNO, CD_ELEICAO, DS_ELEICAO, DT_ELEICAO, TP_ABRANGENCIA,
       SG_UF, SG_UE, NM_UE, CD_CARGO, DS_CARGO,
       SQ_CANDIDATO, NR_CANDIDATO, NM_CANDIDATO, NM_URNA_CANDIDATO,
       NM_SOCIAL_CANDIDATO, NR_CPF_CANDIDATO, NM_EMAIL,
       CD_SITUACAO_CANDIDATURA, DS_SITUACAO_CANDIDATURA,
       CD_DETALHE_SITUACAO_CAND, DS_DETALHE_SITUACAO_CAND,
       TP_AGREMIACAO, NR_PARTIDO, SG_PARTIDO, NM_PARTIDO,
       NR_FEDERACAO, NM_FEDERACAO, SG_FEDERACAO, DS_COMPOSICAO_FEDERACAO,
       SQ_COLIGACAO, NM_COLIGACAO, DS_COMPOSICAO_COLIGACAO,
       CD_NACIONALIDADE, DS_NACIONALIDADE, SG_UF_NASCIMENTO,
       CD_MUNICIPIO_NASCIMENTO, NM_MUNICIPIO_NASCIMENTO,
       DT_NASCIMENTO, NR_IDADE_DATA_POSSE, NR_TITULO_ELEITORAL_CANDIDATO,
       CD_GENERO, DS_GENERO, CD_GRAU_INSTRUCAO, DS_GRAU_INSTRUCAO,
       CD_ESTADO_CIVIL, DS_ESTADO_CIVIL, CD_COR_RACA, DS_COR_RACA,
       CD_OCUPACAO, DS_OCUPACAO, VR_DESPESA_MAX_CAMPANHA,
       CD_SIT_TOT_TURNO, DS_SIT_TOT_TURNO,
       ST_REELEICAO, ST_DECLARAR_BENS,
       NR_PROTOCOLO_CANDIDATURA, NR_PROCESSO,
       CD_SITUACAO_CANDIDATO_PLEITO, DS_SITUACAO_CANDIDATO_PLEITO,
       CD_SITUACAO_CANDIDATO_URNA, DS_SITUACAO_CANDIDATO_URNA,
       ST_CANDIDATO_INSERIDO_URNA, NM_TIPO_DESTINACAO_VOTOS,
       CD_SITUACAO_CANDIDATO_TOT, DS_SITUACAO_CANDIDATO_TOT,
       ST_PREST_CONTAS

2. **Resultados / Votacao** (package_id: ``resultados-{ano}``)
   Recurso principal: ``votacao_candidato_munzona_{ano}.zip``
   URL: ``https://cdn.tse.jus.br/estatistica/sead/odsele/votacao_candidato_munzona/votacao_candidato_munzona_{ano}.zip``

   O ZIP contem um CSV por estado, mesma codificacao e delimitador.

   Colunas principais do CSV ``votacao_candidato_munzona``::

       DT_GERACAO, HH_GERACAO, ANO_ELEICAO, CD_TIPO_ELEICAO, NM_TIPO_ELEICAO,
       NR_TURNO, CD_ELEICAO, DS_ELEICAO, DT_ELEICAO, TP_ABRANGENCIA,
       SG_UF, SG_UE, NM_UE, CD_MUNICIPIO, NM_MUNICIPIO, NR_ZONA,
       CD_CARGO, DS_CARGO, SQ_CANDIDATO, NR_CANDIDATO,
       NM_CANDIDATO, NM_URNA_CANDIDATO, NM_SOCIAL_CANDIDATO,
       CD_SITUACAO_CANDIDATURA, DS_SITUACAO_CANDIDATURA,
       CD_DETALHE_SITUACAO_CAND, DS_DETALHE_SITUACAO_CAND,
       TP_AGREMIACAO, NR_PARTIDO, SG_PARTIDO, NM_PARTIDO,
       SQ_COLIGACAO, NM_COLIGACAO, DS_COMPOSICAO_COLIGACAO,
       CD_SIT_TOT_TURNO, DS_SIT_TOT_TURNO,
       ST_VOTO_EM_TRANSITO, QT_VOTOS_NOMINAIS

Codigos de cargo (CD_CARGO)
---------------------------
    1 = Presidente
    3 = Governador
    5 = Senador
    6 = Deputado Federal
    7 = Deputado Estadual
    8 = Deputado Distrital
   11 = Prefeito
   13 = Vereador

Este modulo filtra apenas os cargos relevantes para a plataforma:
Presidente (1), Governador (3), Senador (5), Deputado Federal (6),
Deputado Estadual (7) e Deputado Distrital (8).
"""

import io
import logging
import tempfile
import zipfile
from pathlib import Path

import httpx
import pandas as pd
from sqlalchemy import text
from tenacity import retry, stop_after_attempt, wait_exponential

from src.config import settings
from src.db import SessionLocal

logger = logging.getLogger(__name__)

TIMEOUT = 120.0  # downloads de ZIPs grandes podem demorar
CHUNK_SIZE = 10_000  # linhas por chunk na leitura do CSV

# Codigos dos cargos que nos interessam
CARGOS_RELEVANTES = {1, 3, 5, 6, 7, 8}

# URLs padrao dos CSVs no CDN do TSE
_CDN_CANDIDATOS = (
    "https://cdn.tse.jus.br/estatistica/sead/odsele/"
    "consulta_cand/consulta_cand_{ano}.zip"
)
_CDN_VOTACAO = (
    "https://cdn.tse.jus.br/estatistica/sead/odsele/"
    "votacao_candidato_munzona/votacao_candidato_munzona_{ano}.zip"
)


# ------------------------------------------------------------------
# Funcoes de download
# ------------------------------------------------------------------

@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=5, max=60))
def _download_zip(url: str) -> bytes:
    """Baixa um arquivo ZIP inteiro em memoria (com retry)."""
    logger.info(f"Baixando {url} ...")
    with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client:
        resp = client.get(url)
        resp.raise_for_status()
        logger.info(f"  Download concluido: {len(resp.content) / 1_048_576:.1f} MB")
        return resp.content


def _download_zip_to_disk(url: str, dest: Path) -> Path:
    """Baixa ZIP para disco (streaming) — melhor para arquivos muito grandes."""
    logger.info(f"Baixando {url} -> {dest} ...")
    with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client:
        with client.stream("GET", url) as resp:
            resp.raise_for_status()
            with open(dest, "wb") as f:
                for chunk in resp.iter_bytes(chunk_size=65_536):
                    f.write(chunk)
    size_mb = dest.stat().st_size / 1_048_576
    logger.info(f"  Download concluido: {size_mb:.1f} MB")
    return dest


# ------------------------------------------------------------------
# Leitura de CSV dentro do ZIP
# ------------------------------------------------------------------

def _iter_csv_from_zip(
    zip_bytes: bytes,
    filename_prefix: str,
    usecols: list[str] | None = None,
    dtype: dict | None = None,
) -> pd.DataFrame:
    """Extrai e concatena todos os CSVs de um ZIP cujo nome comeca com prefix.

    Usa leitura em chunks para evitar picos de memoria. Retorna um
    DataFrame unificado.

    Os CSVs do TSE usam:
      - encoding: latin-1 (iso-8859-1)
      - separador: ;
      - quotechar: "
    """
    frames: list[pd.DataFrame] = []
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        csv_names = sorted(
            n for n in zf.namelist()
            if n.lower().endswith(".csv") and filename_prefix.lower() in n.lower()
        )
        if not csv_names:
            logger.warning(
                f"Nenhum CSV com prefixo '{filename_prefix}' encontrado no ZIP. "
                f"Arquivos disponiveis: {zf.namelist()}"
            )
            return pd.DataFrame()

        logger.info(f"  CSVs encontrados: {csv_names}")

        for csv_name in csv_names:
            logger.info(f"  Lendo {csv_name} ...")
            with zf.open(csv_name) as csv_file:
                reader = pd.read_csv(
                    csv_file,
                    sep=";",
                    encoding="latin-1",
                    dtype=dtype or str,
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
    logger.info(f"  Total de linhas lidas: {len(df):,}")
    return df


# ------------------------------------------------------------------
# Discover via CKAN API (opcional — fallback para URLs diretas)
# ------------------------------------------------------------------

@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=30))
def discover_resources(package_id: str) -> list[dict]:
    """Consulta a API CKAN do TSE para listar recursos de um dataset.

    Exemplo de package_id: 'candidatos-2022', 'resultados-2022'.
    Retorna lista de dicts com 'name', 'url', 'format'.
    """
    url = f"{settings.tse_ckan_url}/package_show"
    with httpx.Client(timeout=30, follow_redirects=True) as client:
        resp = client.get(url, params={"id": package_id})
        resp.raise_for_status()
        data = resp.json()

    if not data.get("success"):
        raise RuntimeError(f"CKAN retornou success=false para {package_id}")

    resources = data["result"]["resources"]
    logger.info(f"CKAN: {len(resources)} recursos em '{package_id}'")
    return [
        {"name": r.get("name", ""), "url": r["url"], "format": r.get("format", "")}
        for r in resources
    ]


def _find_resource_url(resources: list[dict], keyword: str) -> str | None:
    """Encontra a URL de um recurso pelo nome (case-insensitive)."""
    for r in resources:
        if keyword.lower() in r["name"].lower():
            return r["url"]
    return None


def _resolve_candidatos_url(ano: int) -> str:
    """Tenta descobrir a URL via CKAN; se falhar, usa o padrao CDN."""
    try:
        resources = discover_resources(f"candidatos-{ano}")
        url = _find_resource_url(resources, "Candidatos")
        if url:
            return url
    except Exception as e:
        logger.warning(f"CKAN discovery falhou para candidatos-{ano}: {e}")
    return _CDN_CANDIDATOS.format(ano=ano)


def _resolve_votacao_url(ano: int) -> str:
    """Tenta descobrir a URL via CKAN; se falhar, usa o padrao CDN."""
    try:
        resources = discover_resources(f"resultados-{ano}")
        url = _find_resource_url(resources, "nominal por munic")
        if url:
            return url
    except Exception as e:
        logger.warning(f"CKAN discovery falhou para resultados-{ano}: {e}")
    return _CDN_VOTACAO.format(ano=ano)


# ------------------------------------------------------------------
# Sync: Candidatos
# ------------------------------------------------------------------

# Colunas que precisamos do CSV de candidatos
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
    "NM_EMAIL",
    "SQ_CANDIDATO",
    "CD_MUNICIPIO_NASCIMENTO",
]


def sync_candidatos(ano: int = 2022) -> int:
    """Baixa e importa candidatos de uma eleicao para ``tse_candidatos``.

    Parametros
    ----------
    ano : int
        Ano da eleicao (ex: 2018, 2020, 2022, 2024).

    Retorna
    -------
    int
        Numero total de registros inseridos/atualizados.
    """
    logger.info(f"=== TSE sync_candidatos {ano} ===")

    url = _resolve_candidatos_url(ano)
    zip_bytes = _download_zip(url)

    df = _iter_csv_from_zip(
        zip_bytes,
        filename_prefix="consulta_cand",
        usecols=_CAND_COLS,
    )

    if df.empty:
        logger.warning("DataFrame de candidatos vazio — nada a importar.")
        return 0

    # Converter tipos
    df["CD_CARGO"] = pd.to_numeric(df["CD_CARGO"], errors="coerce")
    df["ANO_ELEICAO"] = pd.to_numeric(df["ANO_ELEICAO"], errors="coerce")
    df["NR_TURNO"] = pd.to_numeric(df["NR_TURNO"], errors="coerce")

    # Filtrar cargos relevantes
    df = df[df["CD_CARGO"].isin(CARGOS_RELEVANTES)].copy()
    logger.info(f"  Apos filtro de cargos: {len(df):,} candidatos")

    # Deduplica: o mesmo candidato pode aparecer em mais de um CSV estadual
    # Chave: (ANO_ELEICAO, SG_UF, CD_CARGO, NR_CANDIDATO)
    df.drop_duplicates(
        subset=["ANO_ELEICAO", "SG_UF", "CD_CARGO", "NR_CANDIDATO"],
        keep="first",
        inplace=True,
    )
    logger.info(f"  Apos deduplicacao: {len(df):,} candidatos unicos")

    # Inserir no banco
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
                            "situacao": _clean_str(row.get("DS_SITUACAO_CANDIDATURA")),
                            "email": _clean_str(row.get("NM_EMAIL")),
                        },
                    )
                    total += 1
                except Exception as e:
                    errors += 1
                    if errors <= 5:
                        logger.warning(f"  Erro ao inserir candidato: {e}")

            db.commit()
            logger.info(
                f"  Batch {start // CHUNK_SIZE + 1}: "
                f"{min(start + CHUNK_SIZE, len(df)):,}/{len(df):,}"
            )

        _log_sync(db, "tse", f"candidatos-{ano}", total, errors)
        logger.info(
            f"sync_candidatos concluido: {total:,} inseridos/atualizados, "
            f"{errors:,} erros"
        )
        return total

    except Exception as e:
        db.rollback()
        _log_sync_error(db, "tse", f"candidatos-{ano}", str(e))
        logger.error(f"Erro fatal em sync_candidatos: {e}")
        raise
    finally:
        db.close()


# ------------------------------------------------------------------
# Sync: Resultados (Votacao)
# ------------------------------------------------------------------

# Colunas que precisamos do CSV de votacao
_VOT_COLS = [
    "ANO_ELEICAO",
    "NR_TURNO",
    "SG_UF",
    "CD_MUNICIPIO",
    "NM_MUNICIPIO",
    "CD_CARGO",
    "NR_CANDIDATO",
    "QT_VOTOS_NOMINAIS",
]


def sync_resultados(ano: int = 2022) -> int:
    """Baixa e importa resultados de votacao para ``tse_resultados``.

    Os dados sao a votacao nominal por municipio e zona. Como a tabela
    ``tse_resultados`` armazena por municipio (sem zona), os votos sao
    agregados (somados) por municipio antes da insercao.

    Parametros
    ----------
    ano : int
        Ano da eleicao.

    Retorna
    -------
    int
        Numero total de registros inseridos/atualizados.
    """
    logger.info(f"=== TSE sync_resultados {ano} ===")

    url = _resolve_votacao_url(ano)
    zip_bytes = _download_zip(url)

    df = _iter_csv_from_zip(
        zip_bytes,
        filename_prefix="votacao_candidato_munzona",
        usecols=_VOT_COLS,
    )

    if df.empty:
        logger.warning("DataFrame de resultados vazio — nada a importar.")
        return 0

    # Converter tipos
    df["CD_CARGO"] = pd.to_numeric(df["CD_CARGO"], errors="coerce")
    df["ANO_ELEICAO"] = pd.to_numeric(df["ANO_ELEICAO"], errors="coerce")
    df["NR_TURNO"] = pd.to_numeric(df["NR_TURNO"], errors="coerce")
    df["CD_MUNICIPIO"] = pd.to_numeric(df["CD_MUNICIPIO"], errors="coerce")
    df["QT_VOTOS_NOMINAIS"] = pd.to_numeric(df["QT_VOTOS_NOMINAIS"], errors="coerce")

    # Filtrar cargos relevantes
    df = df[df["CD_CARGO"].isin(CARGOS_RELEVANTES)].copy()
    logger.info(f"  Apos filtro de cargos: {len(df):,} linhas de votacao")

    # Agregar votos por municipio (o CSV tem granularidade por zona eleitoral)
    group_cols = [
        "ANO_ELEICAO", "NR_TURNO", "SG_UF", "CD_MUNICIPIO",
        "NM_MUNICIPIO", "CD_CARGO", "NR_CANDIDATO",
    ]
    df_agg = (
        df.groupby(group_cols, as_index=False, dropna=False)
        .agg({"QT_VOTOS_NOMINAIS": "sum"})
    )
    logger.info(f"  Apos agregacao por municipio: {len(df_agg):,} registros")

    # Inserir no banco
    db = SessionLocal()
    total = 0
    errors = 0

    try:
        for start in range(0, len(df_agg), CHUNK_SIZE):
            batch = df_agg.iloc[start : start + CHUNK_SIZE]

            for _, row in batch.iterrows():
                try:
                    db.execute(
                        text("""
                            INSERT INTO tse_resultados (
                                ano_eleicao, turno, sigla_uf, codigo_municipio,
                                nome_municipio, codigo_cargo, numero_candidato,
                                total_votos
                            ) VALUES (
                                :ano, :turno, :uf, :cd_mun,
                                :nm_mun, :cd_cargo, :nr_cand,
                                :votos
                            )
                            ON CONFLICT DO NOTHING
                        """),
                        {
                            "ano": _safe_int(row["ANO_ELEICAO"]),
                            "turno": _safe_int(row["NR_TURNO"]),
                            "uf": _clean_str(row.get("SG_UF")),
                            "cd_mun": _safe_int(row.get("CD_MUNICIPIO")),
                            "nm_mun": _clean_str(row.get("NM_MUNICIPIO")),
                            "cd_cargo": _safe_int(row["CD_CARGO"]),
                            "nr_cand": _clean_str(row.get("NR_CANDIDATO")),
                            "votos": _safe_int(row.get("QT_VOTOS_NOMINAIS")),
                        },
                    )
                    total += 1
                except Exception as e:
                    errors += 1
                    if errors <= 5:
                        logger.warning(f"  Erro ao inserir resultado: {e}")

            db.commit()
            logger.info(
                f"  Batch {start // CHUNK_SIZE + 1}: "
                f"{min(start + CHUNK_SIZE, len(df_agg)):,}/{len(df_agg):,}"
            )

        _log_sync(db, "tse", f"resultados-{ano}", total, errors)
        logger.info(
            f"sync_resultados concluido: {total:,} inseridos, {errors:,} erros"
        )
        return total

    except Exception as e:
        db.rollback()
        _log_sync_error(db, "tse", f"resultados-{ano}", str(e))
        logger.error(f"Erro fatal em sync_resultados: {e}")
        raise
    finally:
        db.close()


# ------------------------------------------------------------------
# Sync: Atualiza total_votos em tse_candidatos a partir de tse_resultados
# ------------------------------------------------------------------

def update_candidatos_votos(ano: int = 2022) -> int:
    """Atualiza ``total_votos`` em ``tse_candidatos`` somando votos de
    todos os municipios em ``tse_resultados`` para o mesmo ano/candidato.

    Deve ser executado apos ``sync_candidatos`` e ``sync_resultados``.
    """
    logger.info(f"=== TSE update_candidatos_votos {ano} ===")

    db = SessionLocal()
    try:
        result = db.execute(
            text("""
                UPDATE tse_candidatos c SET
                    total_votos = sub.total
                FROM (
                    SELECT
                        ano_eleicao, sigla_uf, codigo_cargo, numero_candidato,
                        SUM(total_votos) AS total
                    FROM tse_resultados
                    WHERE ano_eleicao = :ano
                    GROUP BY ano_eleicao, sigla_uf, codigo_cargo, numero_candidato
                ) sub
                WHERE c.ano_eleicao = sub.ano_eleicao
                  AND c.sigla_uf = sub.sigla_uf
                  AND c.codigo_cargo = sub.codigo_cargo
                  AND c.numero_candidato = sub.numero_candidato
            """),
            {"ano": ano},
        )
        updated = result.rowcount
        db.commit()

        _log_sync(db, "tse", f"update_votos-{ano}", 0, updated)
        logger.info(f"update_candidatos_votos: {updated:,} candidatos atualizados")
        return updated

    except Exception as e:
        db.rollback()
        logger.error(f"Erro em update_candidatos_votos: {e}")
        raise
    finally:
        db.close()


# ------------------------------------------------------------------
# Orquestrador completo
# ------------------------------------------------------------------

def sync_tse(ano: int = 2022) -> dict:
    """Executa o pipeline completo de ETL do TSE para um ano eleitoral.

    1. Importa candidatos
    2. Importa resultados de votacao
    3. Atualiza total de votos nos candidatos

    Retorna dict com contadores.
    """
    logger.info(f"{'=' * 60}")
    logger.info(f"TSE — Pipeline completo para {ano}")
    logger.info(f"{'=' * 60}")

    candidatos = sync_candidatos(ano)
    resultados = sync_resultados(ano)
    votos_atualizados = update_candidatos_votos(ano)

    return {
        "ano": ano,
        "candidatos": candidatos,
        "resultados": resultados,
        "votos_atualizados": votos_atualizados,
    }


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _safe_int(val) -> int | None:
    """Converte para int de forma segura (aceita float do pandas, strings, NaN)."""
    if val is None:
        return None
    try:
        if isinstance(val, float) and pd.isna(val):
            return None
        return int(float(val))
    except (ValueError, TypeError):
        return None


def _clean_str(val) -> str | None:
    """Limpa strings do TSE: remove aspas extras, '#NULO#' e '#NE#'."""
    if val is None:
        return None
    if isinstance(val, float) and pd.isna(val):
        return None
    s = str(val).strip().strip('"')
    if s in ("#NULO#", "#NE#", "#NULO", "-1", "-3", ""):
        return None
    return s


def _log_sync(db, fonte: str, endpoint: str, novos: int, atualizados: int):
    db.execute(text("""
        INSERT INTO sync_log (fonte, endpoint, registros_novos, registros_atualizados, http_status)
        VALUES (:fonte, :endpoint, :novos, :atualizados, 200)
    """), {"fonte": fonte, "endpoint": endpoint, "novos": novos, "atualizados": atualizados})
    db.commit()


def _log_sync_error(db, fonte: str, endpoint: str, erro: str):
    """Registra erro no sync_log."""
    try:
        db.execute(text("""
            INSERT INTO sync_log (fonte, endpoint, registros_novos, registros_atualizados, http_status, erro)
            VALUES (:fonte, :endpoint, 0, 0, 500, :erro)
        """), {"fonte": fonte, "endpoint": endpoint, "erro": erro[:500]})
        db.commit()
    except Exception:
        logger.warning("Nao foi possivel registrar erro no sync_log")

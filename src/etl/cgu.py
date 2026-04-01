"""ETL for the Portal da Transparencia API (CGU).

Source: https://api.portaldatransparencia.gov.br/api-de-dados
Auth: header `chave-api-dados` with token obtained via gov.br account
Docs: https://api.portaldatransparencia.gov.br/swagger-ui.html
OpenAPI spec: openapi.json (local)

Rate limits (verified from live portal):
  - 00:00-06:00: 700 req/min
  - 06:00-23:59: 400 req/min
  - Restricted APIs: 180 req/min

MVP focus: contracts, expenditures and parliamentary amendments (President tracking).

Response schemas (confirmed via OpenAPI spec):

ContratoDTO:
  id (int), numero, objeto, situacaoContrato, valorInicialCompra (number),
  valorFinalCompra (number), dataInicioVigencia, dataFimVigencia,
  fornecedor -> PessoaDTO { id, nome, cnpjFormatado, cpfFormatado },
  unidadeGestora -> UnidadeGestoraDTO {
    orgaoVinculado -> { nome }, orgaoMaximo -> { nome }
  }

DespesaAnualPorOrgaoDTO:
  ano (int), orgao (string), codigoOrgao (string),
  empenhado (string!), liquidado (string!), pago (string!)
  NOTE: monetary values come as STRING, not number!

ConsultaEmendasDTO:
  codigoEmenda, ano (int), tipoEmenda, nomeAutor, funcao, subfuncao,
  valorEmpenhado (string), valorLiquidado (string), valorPago (string)

Endpoint constraints:
  - /contratos: requires codigoOrgao (SIAFI)
  - /despesas/por-orgao: requires ano + at least 1 additional filter
  - /emendas: only pagina required
"""

import logging
import time
from datetime import date

import httpx
from sqlalchemy import text
from tenacity import retry, stop_after_attempt, wait_exponential

from src.config import settings
from src.db import SessionLocal

logger = logging.getLogger(__name__)

BASE_URL = "https://api.portaldatransparencia.gov.br/api-de-dados"
TIMEOUT = 30.0
PAGE_SIZE = 100

# Pause between pages to respect rate limit (400 req/min = ~6.6 req/s)
_REQUEST_INTERVAL = 0.2

# SIAFI codes for the most relevant top-level government agencies
# (required because /contratos demands codigoOrgao)
ORGAOS_SUPERIORES = {
    "20000": "Presidencia da Republica",
    "25000": "Ministerio da Fazenda",
    "26000": "Ministerio da Educacao",
    "30000": "Ministerio da Justica",
    "36000": "Ministerio da Saude",
    "39000": "Ministerio dos Transportes",
    "44000": "Ministerio do Meio Ambiente",
    "49000": "Ministerio do Desenvolvimento",
    "52000": "Ministerio da Defesa",
    "54000": "Ministerio do Turismo",
    "55000": "Ministerio da Cidadania",
}


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=30))
def _fetch(path: str, params: dict | None = None) -> list | dict:
    """Make an authenticated request to the CGU API."""
    if not settings.cgu_api_token:
        raise RuntimeError(
            "CGU_API_TOKEN not configured. "
            "See docs/guia-token-cgu.md for instructions."
        )

    url = f"{BASE_URL}{path}"
    headers = {
        "chave-api-dados": settings.cgu_api_token,
        "Accept": "application/json",
    }

    with httpx.Client(timeout=TIMEOUT) as client:
        resp = client.get(url, headers=headers, params=params)
        resp.raise_for_status()
        return resp.json()


def _fetch_all_pages(path: str, params: dict) -> list:
    """Fetch all pages from a paginated endpoint."""
    all_data = []
    page = 1

    while True:
        params_page = {**params, "pagina": page}
        data = _fetch(path, params_page)

        if not data:
            break

        all_data.extend(data)
        logger.info(f"  Page {page}: {len(data)} records")

        if len(data) < PAGE_SIZE:
            break

        page += 1
        time.sleep(_REQUEST_INTERVAL)

    return all_data


# ------------------------------------------------------------------
# Contracts
# ------------------------------------------------------------------

def sync_contratos(year: int | None = None) -> int:
    """Sync federal government contracts.

    The /contratos endpoint requires codigoOrgao (SIAFI).
    We iterate through the most relevant top-level agencies.
    Uses a wide date range (2010 to today) to capture all available data.
    """
    if not year:
        year = date.today().year

    start_year = year if year != date.today().year else 2010
    end_year = year if year != date.today().year else date.today().year

    logger.info(f"Syncing CGU contracts: {start_year} to {end_year}")
    db = SessionLocal()
    total = 0

    try:
        for code, agency_name in ORGAOS_SUPERIORES.items():
            logger.info(f"  Agency {code} - {agency_name}")
            try:
                data = _fetch_all_pages("/contratos", {
                    "codigoOrgao": code,
                    "dataInicial": f"01/01/{start_year}",
                    "dataFinal": f"31/12/{end_year}",
                })
            except Exception as e:
                logger.warning(f"  Error fetching contracts for agency {code}: {e}")
                continue

            for contract in data:
                contract_id = contract.get("id")
                if not contract_id:
                    continue

                # Navigate nested objects per OpenAPI spec
                supplier = contract.get("fornecedor") or {}
                management_unit = contract.get("unidadeGestora") or {}
                linked_agency = management_unit.get("orgaoVinculado") or {}
                top_agency = management_unit.get("orgaoMaximo") or {}

                db.execute(text("""
                    INSERT INTO cgu_contratos (id, orgao, fornecedor, cnpj_fornecedor,
                        objeto, valor_inicial, valor_final, data_inicio, data_fim, situacao)
                    VALUES (:id, :orgao, :fornecedor, :cnpj, :objeto,
                        :val_ini, :val_fim, :dt_ini, :dt_fim, :sit)
                    ON CONFLICT (id) DO UPDATE SET
                        valor_final = EXCLUDED.valor_final,
                        situacao = EXCLUDED.situacao
                """), {
                    "id": str(contract_id),
                    "orgao": linked_agency.get("nome") or top_agency.get("nome") or agency_name,
                    "fornecedor": supplier.get("nome"),
                    "cnpj": supplier.get("cnpjFormatado") or supplier.get("cpfFormatado"),
                    "objeto": contract.get("objeto"),
                    "val_ini": _safe_decimal(contract.get("valorInicialCompra")),
                    "val_fim": _safe_decimal(contract.get("valorFinalCompra")),
                    "dt_ini": _parse_date(contract.get("dataInicioVigencia")),
                    "dt_fim": _parse_date(contract.get("dataFimVigencia")),
                    "sit": contract.get("situacaoContrato"),
                })
                total += 1

            db.commit()
            time.sleep(_REQUEST_INTERVAL)

        _log_sync(db, "cgu", "/contratos", total, 0)
        logger.info(f"Contracts sync complete: {total} records")
        return total
    finally:
        db.close()


# ------------------------------------------------------------------
# Expenditures by agency
# ------------------------------------------------------------------

def sync_despesas(year: int | None = None) -> int:
    """Sync federal government expenditures aggregated by agency.

    DespesaAnualPorOrgaoDTO has flat fields (not nested).
    WARNING: monetary values (empenhado, liquidado, pago) come as STRING!
    Iterates through multiple years (2015 to current) to build a full picture.
    """
    if not year:
        year = date.today().year

    start_year = year if year != date.today().year else 2015
    end_year = year if year != date.today().year else date.today().year

    logger.info(f"Syncing CGU expenditures: {start_year} to {end_year}")
    db = SessionLocal()
    total = 0

    try:
        for yr in range(start_year, end_year + 1):
            logger.info(f"  Year {yr}")
            for code, agency_name in ORGAOS_SUPERIORES.items():
                try:
                    data = _fetch_all_pages("/despesas/por-orgao", {
                        "ano": yr,
                        "orgaoSuperior": code,
                    })
                except Exception as e:
                    logger.warning(f"  Error fetching expenditures for {code}/{yr}: {e}")
                    continue

                for expense in data:
                    db.execute(text("""
                        INSERT INTO cgu_despesas (ano, mes, orgao, funcao, subfuncao,
                            programa, acao, valor_empenhado, valor_liquidado, valor_pago)
                        VALUES (:ano, :mes, :orgao, :funcao, :subfuncao,
                            :programa, :acao, :empenhado, :liquidado, :pago)
                    """), {
                        "ano": yr,
                        "mes": None,
                        "orgao": expense.get("orgao") or agency_name,
                        "funcao": None,
                        "subfuncao": None,
                        "programa": None,
                        "acao": None,
                        "empenhado": _safe_decimal(expense.get("empenhado")),
                        "liquidado": _safe_decimal(expense.get("liquidado")),
                        "pago": _safe_decimal(expense.get("pago")),
                    })
                    total += 1

                db.commit()
                time.sleep(_REQUEST_INTERVAL)

        _log_sync(db, "cgu", "/despesas/por-orgao", total, 0)
        logger.info(f"Expenditures sync complete: {total} records")
        return total
    finally:
        db.close()


# ------------------------------------------------------------------
# Parliamentary amendments
# ------------------------------------------------------------------

def sync_emendas(year: int | None = None) -> int:
    """Sync parliamentary amendments.

    The /emendas endpoint only requires pagina.
    Monetary values come as Brazilian-formatted strings!
    Iterates through multiple years (2015 to current) to build a full picture.
    """
    if not year:
        year = date.today().year

    start_year = year if year != date.today().year else 2015
    end_year = year if year != date.today().year else date.today().year

    logger.info(f"Syncing CGU amendments: {start_year} to {end_year}")
    db = SessionLocal()
    total = 0

    try:
        for yr in range(start_year, end_year + 1):
            logger.info(f"  Year {yr}")
            data = _fetch_all_pages("/emendas", {"ano": yr})

            for amendment in data:
                code = amendment.get("codigoEmenda")
                if not code:
                    continue

                db.execute(text("""
                    INSERT INTO cgu_emendas (codigo_emenda, ano, tipo_emenda, autor,
                        nome_autor, numero_emenda, localidade_gasto, funcao, subfuncao,
                        valor_empenhado, valor_liquidado, valor_pago)
                    VALUES (:codigo, :ano, :tipo, :autor, :nome_autor, :numero,
                        :localidade, :funcao, :subfuncao, :empenhado, :liquidado, :pago)
                    ON CONFLICT (codigo_emenda) DO UPDATE SET
                        valor_empenhado = EXCLUDED.valor_empenhado,
                        valor_liquidado = EXCLUDED.valor_liquidado,
                        valor_pago = EXCLUDED.valor_pago
                """), {
                    "codigo": code,
                    "ano": amendment.get("ano") or yr,
                    "tipo": amendment.get("tipoEmenda"),
                    "autor": amendment.get("autor"),
                    "nome_autor": amendment.get("nomeAutor"),
                    "numero": amendment.get("numeroEmenda"),
                    "localidade": amendment.get("localidadeDoGasto"),
                    "funcao": amendment.get("funcao"),
                    "subfuncao": amendment.get("subfuncao"),
                    "empenhado": _safe_decimal(amendment.get("valorEmpenhado")),
                    "liquidado": _safe_decimal(amendment.get("valorLiquidado")),
                    "pago": _safe_decimal(amendment.get("valorPago")),
                })
                total += 1

            db.commit()

        _log_sync(db, "cgu", "/emendas", total, 0)
        logger.info(f"Amendments sync complete: {total} records")
        return total
    finally:
        db.close()


# ------------------------------------------------------------------
# Orchestrator
# ------------------------------------------------------------------

def sync_cgu(year: int | None = None):
    """Run the full CGU data load for a given year."""
    if not year:
        year = date.today().year

    contracts = sync_contratos(year)
    expenditures = sync_despesas(year)
    amendments = sync_emendas(year)
    logger.info(f"CGU {year}: {contracts} contracts, {expenditures} expenditures, {amendments} amendments")
    return contracts, expenditures


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _nested_get(obj: dict, key1: str, key2: str):
    """Safely access a nested dict field (obj.key1.key2)."""
    sub = obj.get(key1)
    if isinstance(sub, dict):
        return sub.get(key2)
    return None


def _safe_decimal(val) -> float | None:
    """Convert to float. WARNING: CGU returns monetary values as Brazilian-formatted strings!"""
    if val is None:
        return None
    try:
        # Remove thousands separator (.) and swap decimal comma for dot
        if isinstance(val, str):
            val = val.replace(".", "").replace(",", ".")
        return float(val)
    except (ValueError, TypeError):
        return None


def _parse_date(val: str | None) -> str | None:
    """Convert CGU dates (dd/mm/yyyy or yyyy-mm-dd) to yyyy-mm-dd."""
    if not val:
        return None
    if "-" in val and len(val) == 10:
        return val
    parts = val.split("/")
    if len(parts) == 3:
        return f"{parts[2]}-{parts[1]}-{parts[0]}"
    return None


def _log_sync(db, source: str, endpoint: str, new_records: int, updated_records: int):
    """Log a sync operation to the sync_log table."""
    db.execute(text("""
        INSERT INTO sync_log (fonte, endpoint, registros_novos, registros_atualizados, http_status)
        VALUES (:fonte, :endpoint, :novos, :atualizados, 200)
    """), {"fonte": source, "endpoint": endpoint, "novos": new_records, "atualizados": updated_records})
    db.commit()

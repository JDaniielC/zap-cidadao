"""Batch simplification of legislative text using LLM via OpenRouter.

Reads rows with NULL descricao_simples, sends to LLM for
simplification, and updates the database.
"""

import logging
import time

from openai import OpenAI
from sqlalchemy import text
from tenacity import retry, stop_after_attempt, wait_exponential

from src.config import settings
from src.db import SessionLocal

logger = logging.getLogger(__name__)

BATCH_SIZE = 10
SLEEP_BETWEEN_BATCHES = 1.0
SLEEP_BETWEEN_REQUESTS = 0.5

SYSTEM_PROMPT = (
    "You are an expert translator of Brazilian legislative language. "
    "Your job is to rewrite complex legal/parliamentary text into simple Brazilian Portuguese "
    "that a 12-year-old (6th grade) can understand.\n\n"
    "Rules:\n"
    "- Write in Brazilian Portuguese (pt-BR)\n"
    "- Maximum 2 short sentences\n"
    "- No legal jargon — replace every technical term with plain language\n"
    "- Explain the practical impact on citizens' daily lives\n"
    "- Stay factual and neutral — no opinions, no bias\n"
    "- Do NOT add prefixes like 'Simplificado:' or 'Em linguagem simples:'\n"
    "- Reply ONLY with the simplified text, nothing else\n\n"
    "Examples:\n"
    "Input: 'PEC 45/2019 - Reforma Tributaria - Substitutivo da Camara dos Deputados'\n"
    "Output: 'Proposta pra mudar como os impostos funcionam no Brasil. "
    "Pode afetar o preco dos produtos que voce compra no dia a dia.'\n\n"
    "Input: 'Requerimento de Urgencia para o PL 1234/2025'\n"
    "Output: 'Pedido pra votar mais rapido um projeto de lei, sem esperar a fila normal.'"
)


def _get_client():
    """Initialize OpenAI-compatible client for OpenRouter."""
    if not settings.openrouter_api_key:
        raise RuntimeError("OPENROUTER_API_KEY not configured")
    return OpenAI(
        api_key=settings.openrouter_api_key,
        base_url=settings.llm_base_url,
    )


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=30))
def _simplify_text(client, text_input: str) -> str:
    """Call LLM to simplify a single text."""
    response = client.chat.completions.create(
        model=settings.llm_model,
        max_tokens=256,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": text_input},
        ],
    )
    return response.choices[0].message.content.strip()


# ------------------------------------------------------------------
# Camara votacoes
# ------------------------------------------------------------------

def simplify_camara_votacoes() -> int:
    """Simplify descriptions in camara_votacoes."""
    logger.info("=== Simplifying camara_votacoes ===")
    client = _get_client()
    db = SessionLocal()
    total = 0

    try:
        while True:
            rows = db.execute(text("""
                SELECT id, descricao FROM camara_votacoes
                WHERE descricao_simples IS NULL AND descricao IS NOT NULL
                LIMIT :batch
            """), {"batch": BATCH_SIZE}).mappings().all()

            if not rows:
                break

            for row in rows:
                try:
                    simplified = _simplify_text(client, row["descricao"])
                    db.execute(text("""
                        UPDATE camara_votacoes
                        SET descricao_simples = :simples
                        WHERE id = :id
                    """), {"simples": simplified, "id": row["id"]})
                    total += 1
                    time.sleep(SLEEP_BETWEEN_REQUESTS)
                except Exception as e:
                    logger.warning(f"Error simplifying votacao {row['id']}: {e}")
                    time.sleep(SLEEP_BETWEEN_REQUESTS)

            db.commit()
            logger.info(f"  Batch done: {total} simplified so far")
            time.sleep(SLEEP_BETWEEN_BATCHES)

    finally:
        db.close()

    logger.info(f"camara_votacoes: {total} simplified")
    return total


# ------------------------------------------------------------------
# Senado sessoes votacao
# ------------------------------------------------------------------

def simplify_senado_votacoes() -> int:
    """Simplify descriptions in senado_sessoes_votacao."""
    logger.info("=== Simplifying senado_sessoes_votacao ===")
    client = _get_client()
    db = SessionLocal()
    total = 0

    try:
        while True:
            rows = db.execute(text("""
                SELECT codigo_sessao_votacao, descricao_votacao
                FROM senado_sessoes_votacao
                WHERE descricao_simples IS NULL AND descricao_votacao IS NOT NULL
                LIMIT :batch
            """), {"batch": BATCH_SIZE}).mappings().all()

            if not rows:
                break

            for row in rows:
                try:
                    simplified = _simplify_text(client, row["descricao_votacao"])
                    db.execute(text("""
                        UPDATE senado_sessoes_votacao
                        SET descricao_simples = :simples
                        WHERE codigo_sessao_votacao = :id
                    """), {"simples": simplified, "id": row["codigo_sessao_votacao"]})
                    total += 1
                    time.sleep(SLEEP_BETWEEN_REQUESTS)
                except Exception as e:
                    logger.warning(f"Error simplifying sessao {row['codigo_sessao_votacao']}: {e}")
                    time.sleep(SLEEP_BETWEEN_REQUESTS)

            db.commit()
            logger.info(f"  Batch done: {total} simplified so far")
            time.sleep(SLEEP_BETWEEN_BATCHES)

    finally:
        db.close()

    logger.info(f"senado_sessoes_votacao: {total} simplified")
    return total


# ------------------------------------------------------------------
# Camara proposicoes
# ------------------------------------------------------------------

def simplify_camara_proposicoes() -> int:
    """Simplify ementas in camara_proposicoes."""
    logger.info("=== Simplifying camara_proposicoes ===")
    client = _get_client()
    db = SessionLocal()
    total = 0

    try:
        while True:
            rows = db.execute(text("""
                SELECT id, ementa FROM camara_proposicoes
                WHERE ementa_simples IS NULL AND ementa IS NOT NULL
                LIMIT :batch
            """), {"batch": BATCH_SIZE}).mappings().all()

            if not rows:
                break

            for row in rows:
                try:
                    simplified = _simplify_text(client, row["ementa"])
                    db.execute(text("""
                        UPDATE camara_proposicoes
                        SET ementa_simples = :simples
                        WHERE id = :id
                    """), {"simples": simplified, "id": row["id"]})
                    total += 1
                    time.sleep(SLEEP_BETWEEN_REQUESTS)
                except Exception as e:
                    logger.warning(f"Error simplifying proposicao {row['id']}: {e}")
                    time.sleep(SLEEP_BETWEEN_REQUESTS)

            db.commit()
            logger.info(f"  Batch done: {total} simplified so far")
            time.sleep(SLEEP_BETWEEN_BATCHES)

    finally:
        db.close()

    logger.info(f"camara_proposicoes: {total} simplified")
    return total


# ------------------------------------------------------------------
# Full pipeline
# ------------------------------------------------------------------

def simplify_all() -> dict:
    """Run simplification on all tables."""
    return {
        "camara_votacoes": simplify_camara_votacoes(),
        "senado_votacoes": simplify_senado_votacoes(),
        "camara_proposicoes": simplify_camara_proposicoes(),
    }

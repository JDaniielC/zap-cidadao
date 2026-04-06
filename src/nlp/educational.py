"""Educational Q&A via Gemini Flash through OpenRouter.

Handles questions like "o que sao emendas?", "como funciona o senado?"
using Gemini Flash (cheap) instead of Perplexity (expensive).
"""

import logging

from openai import OpenAI
from tenacity import retry, stop_after_attempt, wait_exponential

from src.config import settings

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You are a civic education assistant for a Brazilian WhatsApp bot. "
    "Your audience is Brazilian citizens from classes C/D/E with basic education.\n\n"
    "Rules:\n"
    "- Answer in simple Brazilian Portuguese (pt-BR)\n"
    "- Maximum 4-5 short sentences\n"
    "- Explain like you're talking to a 12-year-old\n"
    "- Use everyday analogies when possible\n"
    "- Stay factual and neutral\n"
    "- Format for WhatsApp: use *bold* for key terms\n"
    "- Do NOT use technical jargon without explaining it\n"
    "- If the question is about Brazilian politics, government, or law — answer it\n"
    "- If the question is NOT about politics/government/civics, respond EXACTLY with: "
    "OFF_TOPIC"
)

_client = None


def _get_client():
    global _client
    if _client is None:
        if not settings.openrouter_api_key:
            return None
        _client = OpenAI(
            api_key=settings.openrouter_api_key,
            base_url=settings.llm_base_url,
        )
    return _client


@retry(stop=stop_after_attempt(2), wait=wait_exponential(min=1, max=5))
def _ask(client, question: str) -> str:
    """Ask Gemini Flash an educational question."""
    response = client.chat.completions.create(
        model=settings.llm_model,
        max_tokens=512,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": question},
        ],
    )
    return response.choices[0].message.content.strip()


def answer_question(question: str) -> str:
    """Answer an educational question about Brazilian politics."""
    client = _get_client()
    if not client:
        return "Nao consigo responder agora. Configure a OPENROUTER_API_KEY."

    try:
        result = _ask(client, question)
        if "OFF_TOPIC" in result:
            return _off_topic_message()
        return f"📚 *Explicacao:*\n\n{result}"
    except Exception as e:
        logger.warning(f"Educational Q&A failed: {e}")
        return "Nao consegui responder agora. Tente novamente mais tarde."


def _off_topic_message() -> str:
    return (
        "Opa! 😊 Essa pergunta foge do meu alcance.\n\n"
        "Sou especializado em *politica e cidadania brasileira*. "
        "Posso te ajudar com:\n\n"
        "🏛 Deputados e senadores\n"
        "🗳 Votacoes e eleicoes\n"
        "💰 Gastos do governo\n"
        "📚 Explicacoes sobre termos politicos\n"
        "🔍 Noticias sobre politica\n\n"
        "Manda *menu* pra ver todos os comandos!"
    )

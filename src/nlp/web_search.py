"""Web search via Perplexity Sonar through OpenRouter.

Uses the same OpenRouter API key but with a Perplexity model
that includes web search capabilities.
"""

import logging

from openai import OpenAI
from tenacity import retry, stop_after_attempt, wait_exponential

from src.config import settings

logger = logging.getLogger(__name__)

PERPLEXITY_MODEL = "perplexity/sonar"

SYSTEM_PROMPT = (
    "You are a helpful assistant for a Brazilian civic tech platform. "
    "The user is a Brazilian citizen asking about politics and government.\n\n"
    "Rules:\n"
    "- Answer in simple Brazilian Portuguese (pt-BR)\n"
    "- Maximum 4-5 short sentences\n"
    "- Focus on facts, not opinions\n"
    "- Cite sources when possible (news outlet names)\n"
    "- If the information is uncertain, say so\n"
    "- Format for WhatsApp: use *bold* for emphasis"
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
def _search(client, query: str) -> str:
    """Call Perplexity Sonar via OpenRouter for web search."""
    response = client.chat.completions.create(
        model=PERPLEXITY_MODEL,
        max_tokens=512,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": query},
        ],
    )
    return response.choices[0].message.content.strip()


def web_search(query: str) -> str:
    """Search the web and return a formatted response.

    Returns a WhatsApp-friendly summary or an error message.
    """
    client = _get_client()
    if not client:
        return "Busca web nao disponivel no momento. Configure a OPENROUTER_API_KEY."

    try:
        result = _search(client, query)
        return f"🔍 *Resultado da busca:*\n\n{result}"
    except Exception as e:
        logger.warning(f"Web search failed: {e}")
        return "Nao consegui buscar essa informacao agora. Tente novamente mais tarde."

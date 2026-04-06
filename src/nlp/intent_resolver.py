"""LLM-based fallback intent resolver via OpenRouter.

When the regex router returns 'unknown', this module asks the LLM
to map the user's message to one of the available commands.
"""

import json
import logging

from openai import OpenAI
from tenacity import retry, stop_after_attempt, wait_exponential

from src.config import settings

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You are a routing assistant for a Brazilian civic tech WhatsApp bot. "
    "The user sent a message that didn't match any known command pattern. "
    "Your job is to figure out what the user wants and map it to one of the available actions.\n\n"
    "Available actions and what they do:\n"
    "- welcome: user is greeting (oi, ola, bom dia, etc)\n"
    "- help: user wants to see the menu or list of commands\n"
    "- deputado: user wants info about a specific federal deputy (needs a name)\n"
    "- deputados: user wants a list of deputies (can filter by UF or party)\n"
    "- votos_deputado: user wants to see how a deputy voted (needs a name)\n"
    "- senador: user wants info about a specific senator (needs a name)\n"
    "- senadores: user wants a list of senators (can filter by UF or party)\n"
    "- votos_senador: user wants to see how a senator voted (needs a name)\n"
    "- candidatos: user wants election candidates (can filter by year, UF, office, name)\n"
    "- gastos: user wants a summary of government spending\n"
    "- contratos: user wants government contracts (can search by keyword)\n"
    "- despesas: user wants government expenses (can filter by year or function)\n"
    "- emendas: user wants parliamentary amendments (can search by author or function)\n"
    "- educativo: user asks a general knowledge question about politics, government, law, or civics "
    "(e.g., 'o que sao emendas?', 'como funciona o senado?', 'o que e uma PEC?'). "
    "Put the full question in the 'query' field.\n"
    "- web_search: user wants RECENT news, current events, or real-time information that requires "
    "up-to-date web data. Put the search query in the 'query' field in Portuguese.\n"
    "- off_topic: the message is NOT related to Brazilian politics, government, elections, "
    "legislation, public spending, or civics. Examples: sports, recipes, entertainment, "
    "personal questions, jokes, math, weather, tech support, shopping.\n"
    "- unknown: the message IS about politics but you cannot determine the specific action\n\n"
    "IMPORTANT PRIORITY RULES:\n"
    "1. FIRST check if the message is about politics/government/civics. If NOT, return 'off_topic'.\n"
    "2. ALWAYS prefer our database actions over web_search. We have data about: "
    "deputies, senators, their votes, election candidates, government contracts, "
    "government expenses, and parliamentary amendments.\n"
    "3. If the user asks about contratos, despesas, emendas, deputados, senadores, "
    "votos, candidatos — even with time filters like 'mes passado' or 'esse ano' — "
    "use the corresponding database action, NOT web_search.\n"
    "4. Use 'educativo' for conceptual/explanatory questions (o que e, como funciona, explica)\n"
    "5. Use 'web_search' ONLY for actual political news/journalism (o que aconteceu hoje, "
    "noticias sobre X, reportagem, escandalo, pronunciamento recente)\n"
    "6. Use 'off_topic' for ANYTHING not related to politics/government\n\n"
    "Respond with ONLY a JSON object, no markdown, no explanation:\n"
    '{"action": "<action>", "name": "<name or null>", "uf": "<UF or null>", '
    '"partido": "<party or null>", "ano": <year or null>, "cargo": "<office or null>", '
    '"query": "<search term or null>"}\n\n'
    "Examples:\n"
    'User: "quero saber como o lula votou no senado"\n'
    '{"action": "votos_senador", "name": "Lula", "uf": null, "partido": null, "ano": null, "cargo": null, "query": null}\n\n'
    'User: "me mostra os politicos de pernambuco"\n'
    '{"action": "deputados", "name": null, "uf": "PE", "partido": null, "ano": null, "cargo": null, "query": null}\n\n'
    'User: "quanto o governo gastou"\n'
    '{"action": "gastos", "name": null, "uf": null, "partido": null, "ano": null, "cargo": null, "query": null}\n\n'
    'User: "quem ganhou a eleicao em sao paulo"\n'
    '{"action": "candidatos", "name": null, "uf": "SP", "partido": null, "ano": null, "cargo": null, "query": "ELEITO"}\n\n'
    'User: "o que o lula fez essa semana"\n'
    '{"action": "web_search", "name": null, "uf": null, "partido": null, "ano": null, "cargo": null, "query": "Lula noticias essa semana politica Brasil"}\n\n'
    'User: "noticias sobre reforma tributaria"\n'
    '{"action": "web_search", "name": null, "uf": null, "partido": null, "ano": null, "cargo": null, "query": "reforma tributaria Brasil noticias recentes"}\n\n'
    'User: "bom dia"\n'
    '{"action": "welcome", "name": null, "uf": null, "partido": null, "ano": null, "cargo": null, "query": null}'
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
def _call_llm(client, message: str) -> dict:
    """Ask LLM to resolve the intent."""
    response = client.chat.completions.create(
        model=settings.llm_model,
        max_tokens=256,
        temperature=0.0,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f'User: "{message}"'},
        ],
    )
    text = response.choices[0].message.content.strip()
    # Strip markdown code fences if present
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text[3:]
        text = text.rsplit("```", 1)[0].strip()
    return json.loads(text)


def resolve_intent(message: str) -> dict | None:
    """Try to resolve an unknown message to a known intent via LLM.

    Returns a dict with action/name/uf/etc or None if LLM is unavailable
    or returns unknown.
    """
    client = _get_client()
    if not client:
        return None

    try:
        result = _call_llm(client, message)
        if result.get("action") == "unknown":
            return None
        return result
    except Exception as e:
        logger.warning(f"LLM intent resolution failed: {e}")
        return None

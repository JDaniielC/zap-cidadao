"""Conversational intent router for WhatsApp messages.

Parses user text into structured intents that map to database queries.
"""

import re
from dataclasses import dataclass

# Brazilian states
UFS = {
    "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS",
    "MT", "PA", "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC",
    "SE", "SP", "TO",
}


@dataclass
class Intent:
    action: str  # welcome, help, deputado, deputados, votos_deputado,
                 # senador, senadores, votos_senador,
                 # candidatos, gastos, contratos, emendas, unknown
    name: str | None = None
    uf: str | None = None
    partido: str | None = None
    ano: int | None = None
    cargo: str | None = None
    query: str | None = None  # raw search term


def parse(text: str) -> Intent:
    """Parse a WhatsApp message into an intent."""
    raw = text.strip()
    msg = raw.lower().strip()

    if not msg:
        return Intent(action="welcome")

    # Greetings / menu
    if msg in ("oi", "ola", "olá", "hi", "hello", "menu", "ajuda", "help", "inicio", "início"):
        return Intent(action="welcome") if msg in ("oi", "ola", "olá", "hi", "hello") else Intent(action="help")

    if msg in ("menu", "ajuda", "help"):
        return Intent(action="help")

    # --- Pagination ---
    if msg in ("mais", "proximos", "próximos", "mais resultados", "+"):
        return Intent(action="pagination")

    # --- Votos (must check before single deputado/senador) ---
    m = re.match(r"votos?\s+(?:do?\s+)?deputad[oa]\s+(.+)", msg)
    if m:
        return Intent(action="votos_deputado", name=_clean_name(m.group(1)))

    m = re.match(r"votos?\s+(?:d[oa]?\s+)?senador[a]?\s+(.+)", msg)
    if m:
        return Intent(action="votos_senador", name=_clean_name(m.group(1)))

    # --- Single deputado ---
    m = re.match(r"deputad[oa]\s+(.+)", msg)
    if m:
        return Intent(action="deputado", name=_clean_name(m.group(1)))

    # --- List deputados ---
    m = re.match(r"deputados?\s*(.*)", msg)
    if m:
        return _parse_list_filters(m.group(1), "deputados")

    # --- Single senador ---
    m = re.match(r"senador[a]?\s+(.+)", msg)
    if m:
        rest = m.group(1).strip()
        filters = _parse_list_filters(rest, "senadores")
        if filters.uf or filters.partido:
            return filters
        return Intent(action="senador", name=_clean_name(rest))

    # --- List senadores ---
    m = re.match(r"senadores?\s*(.*)", msg)
    if m:
        return _parse_list_filters(m.group(1), "senadores")

    # --- Candidatos ---
    m = re.match(r"candidatos?\s*(.*)", msg)
    if m:
        return _parse_candidatos(m.group(1))

    # --- CGU / Gastos ---
    if msg in ("gastos", "transparencia", "transparência", "cgu"):
        return Intent(action="gastos")

    m = re.match(r"contratos?\s*(.*)", msg)
    if m:
        return Intent(action="contratos", query=m.group(1).strip() or None)

    m = re.match(r"despesas?\s*(.*)", msg)
    if m:
        return _parse_despesas(m.group(1))

    m = re.match(r"emendas?\s*(.*)", msg)
    if m:
        return Intent(action="emendas", query=m.group(1).strip() or None)

    # --- Educational questions ---
    m = re.match(r"(?:o que [eé]|o que s[aã]o|como funciona|explica|me explica|qual [eé]|quais s[aã]o)\s*(.*)", msg)
    if m:
        return Intent(action="educativo", query=m.group(0).strip())

    # --- Web search ---
    m = re.match(r"(?:noticias?|buscar?|pesquisar?|news)\s*(.*)", msg)
    if m:
        return Intent(action="web_search", query=m.group(1).strip() or "politica brasil")

    # Fallback: try to guess
    return Intent(action="unknown", query=raw)


def _parse_list_filters(rest: str, action: str) -> Intent:
    """Parse optional UF/partido filters from remaining text."""
    rest = rest.strip()
    uf = None
    partido = None

    tokens = rest.upper().split()
    remaining = []

    for t in tokens:
        if t in UFS and uf is None:
            uf = t
        elif len(t) >= 2 and t.isalpha() and uf is not None:
            partido = t
        elif len(t) >= 2 and t.isalpha():
            remaining.append(t)
        else:
            remaining.append(t)

    # If single alpha token that's not a UF, treat as partido
    if not uf and len(remaining) == 1 and remaining[0].isalpha() and len(remaining[0]) <= 15:
        partido = remaining[0]
        remaining = []

    name = " ".join(remaining) if remaining else None

    return Intent(action=action, uf=uf, partido=partido, name=name)


def _parse_candidatos(rest: str) -> Intent:
    """Parse candidatos filters: year, UF, cargo, situacao."""
    rest = rest.strip()
    intent = Intent(action="candidatos")

    tokens = rest.upper().split()
    remaining = []

    for t in tokens:
        if t.isdigit() and len(t) == 4:
            intent.ano = int(t)
        elif t in UFS:
            intent.uf = t
        elif t in ("ELEITO", "ELEITOS", "ELEITA", "ELEITAS"):
            intent.query = "ELEITO"
        elif t in ("DEPUTADO", "FEDERAL", "SENADOR", "PRESIDENTE", "GOVERNADOR"):
            intent.cargo = (intent.cargo + " " + t if intent.cargo else t)
        else:
            remaining.append(t)

    if remaining:
        intent.name = " ".join(remaining)

    return intent


def _parse_despesas(rest: str) -> Intent:
    """Parse despesas filters: year, function."""
    rest = rest.strip()
    intent = Intent(action="despesas")

    tokens = rest.split()
    remaining = []

    for t in tokens:
        if t.isdigit() and len(t) == 4:
            intent.ano = int(t)
        else:
            remaining.append(t)

    if remaining:
        intent.query = " ".join(remaining)

    return intent


def _clean_name(name: str) -> str:
    """Clean and title-case a name."""
    return name.strip().title()

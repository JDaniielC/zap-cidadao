"""Context slot resolution — anaphora and auto-fill from session."""

import re

from src.whatsapp.router import Intent
from src.whatsapp.session import Session

ANAPHORA = re.compile(r"\b(dele|dela|desse|dessa|deste|desta|ele|ela)\b", re.IGNORECASE)


def resolve(intent: Intent, session: Session) -> Intent:
    """Enrich intent with context from the session."""
    intent = _resolve_anaphora(intent, session)
    intent = _auto_fill_uf(intent, session)
    return intent


def _resolve_anaphora(intent: Intent, session: Session) -> Intent:
    """Resolve pronouns like 'votos dele' using session context."""
    if not intent.query or not ANAPHORA.search(intent.query):
        if intent.name or not session.last_entity_name:
            return intent

    # Only resolve if the intent needs a name but doesn't have one
    if intent.action in ("votos_deputado", "deputado") and not intent.name:
        if session.last_entity_type == "deputado" and session.last_entity_name:
            intent.name = session.last_entity_name
            intent.action = intent.action or "votos_deputado"

    elif intent.action in ("votos_senador", "senador") and not intent.name:
        if session.last_entity_type == "senador" and session.last_entity_name:
            intent.name = session.last_entity_name

    # Generic "votos dele" without specifying deputado/senador
    elif intent.action == "unknown" and intent.query and ANAPHORA.search(intent.query):
        if "voto" in intent.query.lower():
            if session.last_entity_type == "deputado" and session.last_entity_name:
                intent.action = "votos_deputado"
                intent.name = session.last_entity_name
            elif session.last_entity_type == "senador" and session.last_entity_name:
                intent.action = "votos_senador"
                intent.name = session.last_entity_name

    return intent


def _auto_fill_uf(intent: Intent, session: Session) -> Intent:
    """Auto-fill UF from session preferences when not explicitly provided."""
    if intent.action in ("deputados", "senadores", "candidatos"):
        if not intent.uf and session.uf:
            intent.uf = session.uf
    return intent

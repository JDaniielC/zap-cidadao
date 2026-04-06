"""FSM state handlers for WhatsApp conversation flows."""

from enum import Enum

from sqlalchemy.orm import Session as DBSession

from src.whatsapp.formatter import format_help, format_welcome
from src.whatsapp.router import UFS, Intent, parse
from src.whatsapp.session import Session
from src.whatsapp.slots import resolve


class State(str, Enum):
    IDLE = "IDLE"
    ONBOARDING_UF = "ONBOARDING_UF"
    ONBOARDING_CITY = "ONBOARDING_CITY"
    BROWSING = "BROWSING"


# Global commands that work from any state
_RESET_COMMANDS = {"menu", "ajuda", "help", "inicio", "início", "sair", "cancelar"}


def dispatch(body: str, session: Session, db: DBSession) -> tuple[str, Session]:
    """Route message to the correct state handler. Returns (response, updated_session)."""
    msg = body.strip().lower()

    # Global reset commands
    if msg in _RESET_COMMANDS:
        session.state = State.IDLE
        session.result_offset = 0
        return format_help(), session

    handler = _STATE_HANDLERS.get(session.state, _handle_idle)
    return handler(body, session, db)


# ------------------------------------------------------------------
# IDLE state
# ------------------------------------------------------------------

def _handle_idle(body: str, session: Session, db: DBSession) -> tuple[str, Session]:
    from src.whatsapp.handler import dispatch_intent

    msg = body.strip().lower()

    # First-time user greeting → start onboarding
    if msg in ("oi", "ola", "olá", "hi", "hello", "") and session.is_new_user:
        session.state = State.ONBOARDING_UF
        return (
            format_welcome() + "\n\n"
            "Pra comecar, me diz: *qual seu estado?* (ex: SP, RJ, PE)"
        ), session

    # Returning user greeting
    if msg in ("oi", "ola", "olá", "hi", "hello", ""):
        welcome = format_welcome()
        if session.uf:
            welcome += f"\n\n📍 Voce esta em *{session.city or ''}/{session.uf}*"
        return welcome, session

    # Parse intent, resolve context, execute
    intent = parse(body)

    # Pagination shortcut
    if intent.action == "pagination":
        return _handle_browsing(body, session, db)

    # LLM fallback for unknown intents
    if intent.action == "unknown":
        intent = _try_llm_resolve(intent)

    intent = resolve(intent, session)
    response, session = dispatch_intent(intent, session, db)
    return response, session


def _try_llm_resolve(intent: Intent) -> Intent:
    """Try to resolve unknown intent via LLM, fallback to original."""
    try:
        from src.nlp.intent_resolver import resolve_intent
        result = resolve_intent(intent.query or "")
        if result:
            return Intent(
                action=result.get("action", "unknown"),
                name=result.get("name"),
                uf=result.get("uf"),
                partido=result.get("partido"),
                ano=result.get("ano"),
                cargo=result.get("cargo"),
                query=result.get("query"),
            )
    except Exception:
        pass
    return intent


# ------------------------------------------------------------------
# ONBOARDING: ask UF
# ------------------------------------------------------------------

def _handle_onboarding_uf(body: str, session: Session, db: DBSession) -> tuple[str, Session]:
    uf = body.strip().upper().replace(".", "")

    if uf in UFS:
        session.uf = uf
        session.state = State.ONBOARDING_CITY
        return (
            f"Otimo! *{uf}* registrado. ✅\n\n"
            "Agora me diz: *qual sua cidade?*"
        ), session

    return (
        "Nao reconheci esse estado. 🤔\n"
        "Manda a sigla com 2 letras (ex: *SP*, *RJ*, *PE*, *BA*)."
    ), session


# ------------------------------------------------------------------
# ONBOARDING: ask city
# ------------------------------------------------------------------

def _handle_onboarding_city(body: str, session: Session, db: DBSession) -> tuple[str, Session]:
    city = body.strip().title()

    if len(city) < 2:
        return "Digita o nome da sua cidade, por favor.", session

    session.city = city
    session.state = State.IDLE

    return (
        f"Pronto! Voce esta em *{city}/{session.uf}*. 🎉\n\n"
        "Agora posso personalizar suas consultas.\n"
        "Manda *menu* pra ver o que posso fazer!"
    ), session


# ------------------------------------------------------------------
# BROWSING: pagination
# ------------------------------------------------------------------

PAGE_SIZE = 10


def _handle_browsing(body: str, session: Session, db: DBSession) -> tuple[str, Session]:
    """Handle pagination or fall back to IDLE for new queries."""
    from src.whatsapp.handler import dispatch_intent

    msg = body.strip().lower()

    if msg in ("mais", "proximos", "próximos", "mais resultados", "+"):
        if session.last_action and session.result_offset + PAGE_SIZE < session.result_total:
            session.result_offset += PAGE_SIZE
            intent = Intent(
                action=session.last_action,
                name=session.last_entity_name if session.last_action in ("deputado", "senador") else None,
                uf=session.last_params.get("uf") if session.last_params else None,
                partido=session.last_params.get("partido") if session.last_params else None,
                ano=session.last_params.get("ano") if session.last_params else None,
                cargo=session.last_params.get("cargo") if session.last_params else None,
                query=session.last_params.get("query") if session.last_params else None,
            )
            response, session = dispatch_intent(intent, session, db)
            return response, session
        else:
            session.state = State.IDLE
            return "Nao ha mais resultados. Faca uma nova consulta!", session

    # Any other message: back to IDLE behavior
    session.state = State.IDLE
    return _handle_idle(body, session, db)


# ------------------------------------------------------------------
# State handler registry
# ------------------------------------------------------------------

_STATE_HANDLERS = {
    State.IDLE: _handle_idle,
    State.ONBOARDING_UF: _handle_onboarding_uf,
    State.ONBOARDING_CITY: _handle_onboarding_city,
    State.BROWSING: _handle_browsing,
}

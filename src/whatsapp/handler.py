"""Handle WhatsApp messages: session-aware, state-driven dispatch."""

import redis
from sqlalchemy import text
from sqlalchemy.orm import Session as DBSession

from src.whatsapp.formatter import (
    format_candidatos,
    format_contratos,
    format_deputado,
    format_deputado_list,
    format_emendas,
    format_gastos_resumo,
    format_help,
    format_senador,
    format_senador_list,
    format_votos,
    pagination_footer,
)
from src.whatsapp.router import Intent
from src.whatsapp.session import Session, get_or_create, save
from src.whatsapp.states import PAGE_SIZE, State, dispatch


def handle_message(body: str, phone: str, db: DBSession, r: redis.Redis) -> str:
    """Process a user message with session context."""
    session = get_or_create(r, phone)
    response, session = dispatch(body, session, db)
    save(r, session)
    return response


def handle_message_stateless(body: str, db: DBSession) -> str:
    """Stateless handler (backwards compat for tests without Redis)."""
    from src.whatsapp.router import parse
    intent = parse(body)
    session = Session(phone="test")
    response, _ = dispatch_intent(intent, session, db)
    return response


# ------------------------------------------------------------------
# Intent dispatcher (called by state handlers)
# ------------------------------------------------------------------

def dispatch_intent(intent: Intent, session: Session, db: DBSession) -> tuple[str, Session]:
    """Execute an intent and update session context."""
    handlers = {
        "welcome": lambda: (_fmt_welcome(session), session),
        "help": lambda: (format_help(), session),
        "deputado": lambda: _handle_deputado(intent, session, db),
        "deputados": lambda: _handle_deputados(intent, session, db),
        "votos_deputado": lambda: _handle_votos_deputado(intent, session, db),
        "senador": lambda: _handle_senador(intent, session, db),
        "senadores": lambda: _handle_senadores(intent, session, db),
        "votos_senador": lambda: _handle_votos_senador(intent, session, db),
        "candidatos": lambda: _handle_candidatos(intent, session, db),
        "gastos": lambda: (_handle_gastos(db), session),
        "contratos": lambda: _handle_contratos(intent, session, db),
        "despesas": lambda: (_handle_despesas(intent, db), session),
        "emendas": lambda: _handle_emendas(intent, session, db),
        "web_search": lambda: _handle_web_search(intent, session),
        "educativo": lambda: _handle_educativo(intent, session),
        "off_topic": lambda: (_off_topic_response(), session),
    }
    handler = handlers.get(intent.action)
    if handler:
        return handler()
    return (
        "Nao entendi sua mensagem. 🤔\n\n"
        "Manda *menu* pra ver o que posso fazer!"
    ), session


def _fmt_welcome(session: Session) -> str:
    from src.whatsapp.formatter import format_welcome
    if session.uf:
        return format_welcome() + f"\n\n📍 Voce esta em *{session.city or ''}/{session.uf}*"
    return format_welcome()


# ------------------------------------------------------------------
# Deputados
# ------------------------------------------------------------------

def _handle_deputado(intent: Intent, session: Session, db: DBSession) -> tuple[str, Session]:
    row = db.execute(
        text("SELECT * FROM camara_deputados WHERE nome ILIKE :nome LIMIT 1"),
        {"nome": f"%{intent.name}%"},
    ).mappings().first()
    if not row:
        return f"Deputado(a) '{intent.name}' nao encontrado(a).", session

    session.last_entity_type = "deputado"
    session.last_entity_name = row["nome"]
    session.last_entity_id = row["id"]
    return format_deputado(dict(row)), session


def _handle_deputados(intent: Intent, session: Session, db: DBSession) -> tuple[str, Session]:
    conditions = []
    params: dict = {}

    if intent.uf:
        conditions.append("sigla_uf = :uf")
        params["uf"] = intent.uf
    if intent.partido:
        conditions.append("sigla_partido = :partido")
        params["partido"] = intent.partido
    if intent.name:
        conditions.append("nome ILIKE :nome")
        params["nome"] = f"%{intent.name}%"

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    total = db.execute(
        text(f"SELECT COUNT(*) FROM camara_deputados {where}"), params
    ).scalar()

    rows = db.execute(
        text(f"SELECT * FROM camara_deputados {where} ORDER BY nome LIMIT :limit OFFSET :offset"),
        {**params, "limit": PAGE_SIZE, "offset": session.result_offset},
    ).mappings().all()

    session.last_action = "deputados"
    session.last_params = {"uf": intent.uf, "partido": intent.partido}
    session.result_total = total
    if total > session.result_offset + PAGE_SIZE:
        session.state = State.BROWSING

    response = format_deputado_list([dict(r) for r in rows])
    response += pagination_footer(total, session.result_offset, PAGE_SIZE)
    return response, session


def _handle_votos_deputado(intent: Intent, session: Session, db: DBSession) -> tuple[str, Session]:
    dep = db.execute(
        text("SELECT id, nome FROM camara_deputados WHERE nome ILIKE :nome LIMIT 1"),
        {"nome": f"%{intent.name}%"},
    ).mappings().first()
    if not dep:
        return f"Deputado(a) '{intent.name}' nao encontrado(a).", session

    session.last_entity_type = "deputado"
    session.last_entity_name = dep["nome"]
    session.last_entity_id = dep["id"]

    rows = db.execute(
        text("""
            SELECT votacao_id, data_votacao, descricao, descricao_simples, tipo_voto
            FROM vw_camara_como_votou
            WHERE deputado_id = :id
            ORDER BY data_votacao DESC
            LIMIT 10
        """),
        {"id": dep["id"]},
    ).mappings().all()

    return format_votos([dict(r) for r in rows], dep["nome"]), session


# ------------------------------------------------------------------
# Senadores
# ------------------------------------------------------------------

def _handle_senador(intent: Intent, session: Session, db: DBSession) -> tuple[str, Session]:
    row = db.execute(
        text("SELECT * FROM senado_senadores WHERE nome ILIKE :nome LIMIT 1"),
        {"nome": f"%{intent.name}%"},
    ).mappings().first()
    if not row:
        return f"Senador(a) '{intent.name}' nao encontrado(a).", session

    session.last_entity_type = "senador"
    session.last_entity_name = row["nome"]
    session.last_entity_id = row["codigo_parlamentar"]
    return format_senador(dict(row)), session


def _handle_senadores(intent: Intent, session: Session, db: DBSession) -> tuple[str, Session]:
    conditions = []
    params: dict = {}

    if intent.uf:
        conditions.append("sigla_uf = :uf")
        params["uf"] = intent.uf
    if intent.partido:
        conditions.append("sigla_partido = :partido")
        params["partido"] = intent.partido
    if intent.name:
        conditions.append("nome ILIKE :nome")
        params["nome"] = f"%{intent.name}%"

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    total = db.execute(
        text(f"SELECT COUNT(*) FROM senado_senadores {where}"), params
    ).scalar()

    rows = db.execute(
        text(f"SELECT * FROM senado_senadores {where} ORDER BY nome LIMIT :limit OFFSET :offset"),
        {**params, "limit": PAGE_SIZE, "offset": session.result_offset},
    ).mappings().all()

    session.last_action = "senadores"
    session.last_params = {"uf": intent.uf, "partido": intent.partido}
    session.result_total = total
    if total > session.result_offset + PAGE_SIZE:
        session.state = State.BROWSING

    response = format_senador_list([dict(r) for r in rows])
    response += pagination_footer(total, session.result_offset, PAGE_SIZE)
    return response, session


def _handle_votos_senador(intent: Intent, session: Session, db: DBSession) -> tuple[str, Session]:
    sen = db.execute(
        text("SELECT codigo_parlamentar, nome FROM senado_senadores WHERE nome ILIKE :nome LIMIT 1"),
        {"nome": f"%{intent.name}%"},
    ).mappings().first()
    if not sen:
        return f"Senador(a) '{intent.name}' nao encontrado(a).", session

    session.last_entity_type = "senador"
    session.last_entity_name = sen["nome"]
    session.last_entity_id = sen["codigo_parlamentar"]

    rows = db.execute(
        text("""
            SELECT codigo_sessao_votacao, data_sessao, identificacao_materia,
                   descricao_votacao, descricao_simples, voto
            FROM vw_senado_como_votou
            WHERE codigo_parlamentar = :id
            ORDER BY data_sessao DESC
            LIMIT 10
        """),
        {"id": sen["codigo_parlamentar"]},
    ).mappings().all()

    return format_votos([dict(r) for r in rows], sen["nome"]), session


# ------------------------------------------------------------------
# Candidatos
# ------------------------------------------------------------------

def _handle_candidatos(intent: Intent, session: Session, db: DBSession) -> tuple[str, Session]:
    conditions = []
    params: dict = {}

    if intent.ano:
        conditions.append("ano_eleicao = :ano")
        params["ano"] = intent.ano
    if intent.uf:
        conditions.append("sigla_uf = :uf")
        params["uf"] = intent.uf
    if intent.cargo:
        conditions.append("descricao_cargo ILIKE :cargo")
        params["cargo"] = f"%{intent.cargo}%"
    if intent.query:
        conditions.append("situacao ILIKE :situacao")
        params["situacao"] = f"%{intent.query}%"
    if intent.name:
        conditions.append("nome_candidato ILIKE :nome")
        params["nome"] = f"%{intent.name}%"

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    total = db.execute(
        text(f"SELECT COUNT(*) FROM tse_candidatos {where}"), params
    ).scalar()

    rows = db.execute(
        text(f"SELECT * FROM tse_candidatos {where} ORDER BY nome_candidato LIMIT :limit OFFSET :offset"),
        {**params, "limit": PAGE_SIZE, "offset": session.result_offset},
    ).mappings().all()

    session.last_action = "candidatos"
    session.last_params = {"uf": intent.uf, "ano": intent.ano, "cargo": intent.cargo, "query": intent.query}
    session.result_total = total
    if total > session.result_offset + PAGE_SIZE:
        session.state = State.BROWSING

    response = format_candidatos([dict(r) for r in rows])
    response += pagination_footer(total, session.result_offset, PAGE_SIZE)
    return response, session


# ------------------------------------------------------------------
# CGU
# ------------------------------------------------------------------

def _handle_gastos(db: DBSession) -> str:
    contratos = db.execute(text("SELECT COUNT(*) FROM cgu_contratos")).scalar()
    despesas = db.execute(text("SELECT COUNT(*) FROM cgu_despesas")).scalar()
    emendas = db.execute(text("SELECT COUNT(*) FROM cgu_emendas")).scalar()
    return format_gastos_resumo(contratos, despesas, emendas)


def _handle_contratos(intent: Intent, session: Session, db: DBSession) -> tuple[str, Session]:
    if intent.query:
        rows = db.execute(
            text("""
                SELECT * FROM cgu_contratos
                WHERE orgao ILIKE :q OR fornecedor ILIKE :q OR objeto ILIKE :q
                ORDER BY data_inicio DESC NULLS LAST LIMIT 10
            """),
            {"q": f"%{intent.query}%"},
        ).mappings().all()
    else:
        rows = db.execute(
            text("SELECT * FROM cgu_contratos ORDER BY data_inicio DESC NULLS LAST LIMIT 10")
        ).mappings().all()

    session.last_action = "contratos"
    session.last_params = {"query": intent.query}
    return format_contratos([dict(r) for r in rows]), session


def _handle_despesas(intent: Intent, db: DBSession) -> str:
    conditions = []
    params: dict = {}

    if intent.ano:
        conditions.append("ano = :ano")
        params["ano"] = intent.ano
    if intent.query:
        conditions.append("(funcao ILIKE :q OR orgao ILIKE :q)")
        params["q"] = f"%{intent.query}%"

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    rows = db.execute(
        text(f"""
            SELECT orgao, funcao, SUM(valor_pago) as total_pago
            FROM cgu_despesas {where}
            GROUP BY orgao, funcao
            ORDER BY total_pago DESC NULLS LAST
            LIMIT 10
        """),
        params,
    ).mappings().all()

    if not rows:
        return "Nenhuma despesa encontrada."

    lines = ["*Maiores despesas:*\n"]
    for r in rows:
        total = r["total_pago"]
        total_str = f"R$ {total:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") if total else "?"
        lines.append(f"- *{r['orgao']}* | {r['funcao']}\n  Pago: {total_str}")
    return "\n".join(lines)


def _handle_emendas(intent: Intent, session: Session, db: DBSession) -> tuple[str, Session]:
    if intent.query:
        rows = db.execute(
            text("""
                SELECT * FROM cgu_emendas
                WHERE nome_autor ILIKE :q OR funcao ILIKE :q
                ORDER BY ano DESC LIMIT 10
            """),
            {"q": f"%{intent.query}%"},
        ).mappings().all()
    else:
        rows = db.execute(
            text("SELECT * FROM cgu_emendas ORDER BY ano DESC LIMIT 10")
        ).mappings().all()

    session.last_action = "emendas"
    session.last_params = {"query": intent.query}
    return format_emendas([dict(r) for r in rows]), session


# ------------------------------------------------------------------
# Web search
# ------------------------------------------------------------------

def _handle_web_search(intent: Intent, session: Session) -> tuple[str, Session]:
    from src.nlp.web_search import web_search
    result = web_search(intent.query or "politica brasil noticias")
    session.last_action = "web_search"
    session.last_params = {"query": intent.query}
    return result, session


# ------------------------------------------------------------------
# Educational
# ------------------------------------------------------------------

def _handle_educativo(intent: Intent, session: Session) -> tuple[str, Session]:
    from src.nlp.educational import answer_question
    result = answer_question(intent.query or "")
    session.last_action = "educativo"
    session.last_params = {"query": intent.query}
    return result, session


# ------------------------------------------------------------------
# Off-topic
# ------------------------------------------------------------------

def _off_topic_response() -> str:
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

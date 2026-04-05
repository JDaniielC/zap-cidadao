"""Handle WhatsApp messages: parse intent, query DB, format response."""

from sqlalchemy import text
from sqlalchemy.orm import Session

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
    format_welcome,
)
from src.whatsapp.router import Intent, parse


def handle_message(body: str, db: Session) -> str:
    """Process a user message and return the response text."""
    intent = parse(body)
    return _dispatch(intent, db)


def _dispatch(intent: Intent, db: Session) -> str:
    handlers = {
        "welcome": lambda: format_welcome(),
        "help": lambda: format_help(),
        "deputado": lambda: _handle_deputado(intent, db),
        "deputados": lambda: _handle_deputados(intent, db),
        "votos_deputado": lambda: _handle_votos_deputado(intent, db),
        "senador": lambda: _handle_senador(intent, db),
        "senadores": lambda: _handle_senadores(intent, db),
        "votos_senador": lambda: _handle_votos_senador(intent, db),
        "candidatos": lambda: _handle_candidatos(intent, db),
        "gastos": lambda: _handle_gastos(db),
        "contratos": lambda: _handle_contratos(intent, db),
        "despesas": lambda: _handle_despesas(intent, db),
        "emendas": lambda: _handle_emendas(intent, db),
    }
    handler = handlers.get(intent.action)
    if handler:
        return handler()
    return (
        "Nao entendi sua mensagem. 🤔\n\n"
        "Manda *menu* pra ver o que posso fazer!"
    )


# ------------------------------------------------------------------
# Deputados
# ------------------------------------------------------------------

def _handle_deputado(intent: Intent, db: Session) -> str:
    row = db.execute(
        text("SELECT * FROM camara_deputados WHERE nome ILIKE :nome LIMIT 1"),
        {"nome": f"%{intent.name}%"},
    ).mappings().first()
    if not row:
        return f"Deputado(a) '{intent.name}' nao encontrado(a)."
    return format_deputado(dict(row))


def _handle_deputados(intent: Intent, db: Session) -> str:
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
    rows = db.execute(
        text(f"SELECT * FROM camara_deputados {where} ORDER BY nome LIMIT 20"),
        params,
    ).mappings().all()

    return format_deputado_list([dict(r) for r in rows])


def _handle_votos_deputado(intent: Intent, db: Session) -> str:
    dep = db.execute(
        text("SELECT id, nome FROM camara_deputados WHERE nome ILIKE :nome LIMIT 1"),
        {"nome": f"%{intent.name}%"},
    ).mappings().first()
    if not dep:
        return f"Deputado(a) '{intent.name}' nao encontrado(a)."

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

    return format_votos([dict(r) for r in rows], dep["nome"])


# ------------------------------------------------------------------
# Senadores
# ------------------------------------------------------------------

def _handle_senador(intent: Intent, db: Session) -> str:
    row = db.execute(
        text("SELECT * FROM senado_senadores WHERE nome ILIKE :nome LIMIT 1"),
        {"nome": f"%{intent.name}%"},
    ).mappings().first()
    if not row:
        return f"Senador(a) '{intent.name}' nao encontrado(a)."
    return format_senador(dict(row))


def _handle_senadores(intent: Intent, db: Session) -> str:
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
    rows = db.execute(
        text(f"SELECT * FROM senado_senadores {where} ORDER BY nome LIMIT 20"),
        params,
    ).mappings().all()

    return format_senador_list([dict(r) for r in rows])


def _handle_votos_senador(intent: Intent, db: Session) -> str:
    sen = db.execute(
        text("SELECT codigo_parlamentar, nome FROM senado_senadores WHERE nome ILIKE :nome LIMIT 1"),
        {"nome": f"%{intent.name}%"},
    ).mappings().first()
    if not sen:
        return f"Senador(a) '{intent.name}' nao encontrado(a)."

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

    return format_votos([dict(r) for r in rows], sen["nome"])


# ------------------------------------------------------------------
# Candidatos
# ------------------------------------------------------------------

def _handle_candidatos(intent: Intent, db: Session) -> str:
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
    rows = db.execute(
        text(f"SELECT * FROM tse_candidatos {where} ORDER BY nome_candidato LIMIT 20"),
        params,
    ).mappings().all()

    return format_candidatos([dict(r) for r in rows])


# ------------------------------------------------------------------
# CGU
# ------------------------------------------------------------------

def _handle_gastos(db: Session) -> str:
    contratos = db.execute(text("SELECT COUNT(*) FROM cgu_contratos")).scalar()
    despesas = db.execute(text("SELECT COUNT(*) FROM cgu_despesas")).scalar()
    emendas = db.execute(text("SELECT COUNT(*) FROM cgu_emendas")).scalar()
    return format_gastos_resumo(contratos, despesas, emendas)


def _handle_contratos(intent: Intent, db: Session) -> str:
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
    return format_contratos([dict(r) for r in rows])


def _handle_despesas(intent: Intent, db: Session) -> str:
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


def _handle_emendas(intent: Intent, db: Session) -> str:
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
    return format_emendas([dict(r) for r in rows])

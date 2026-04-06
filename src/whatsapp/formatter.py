"""Format database results into WhatsApp-friendly messages.

WhatsApp limits: 4096 chars per message, supports *bold*, _italic_, ~strike~.
"""

MAX_MSG_LEN = 4000


def format_deputado(row: dict) -> str:
    partido = row.get("sigla_partido") or "?"
    uf = row.get("sigla_uf") or "?"
    situacao = row.get("situacao") or ""
    email = row.get("email") or ""

    lines = [
        f"*{row['nome']}*",
        f"Partido: {partido} | UF: {uf}",
    ]
    if situacao:
        lines.append(f"Situacao: {situacao}")
    if email:
        lines.append(f"Email: {email}")
    return "\n".join(lines)


def format_deputado_list(rows: list[dict]) -> str:
    if not rows:
        return "Nenhum deputado encontrado."
    lines = [f"*Deputados encontrados ({len(rows)}):*\n"]
    for r in rows[:10]:
        partido = r.get("sigla_partido") or "?"
        uf = r.get("sigla_uf") or "?"
        lines.append(f"- {r['nome']} ({partido}/{uf})")
    if len(rows) > 10:
        lines.append(f"\n_...e mais {len(rows) - 10}_")
    return "\n".join(lines)


def format_senador(row: dict) -> str:
    partido = row.get("sigla_partido") or "?"
    uf = row.get("sigla_uf") or "?"
    email = row.get("email") or ""

    lines = [
        f"*{row['nome']}*",
        f"Partido: {partido} | UF: {uf}",
    ]
    if email:
        lines.append(f"Email: {email}")
    return "\n".join(lines)


def format_senador_list(rows: list[dict]) -> str:
    if not rows:
        return "Nenhum senador encontrado."
    lines = [f"*Senadores encontrados ({len(rows)}):*\n"]
    for r in rows[:10]:
        partido = r.get("sigla_partido") or "?"
        uf = r.get("sigla_uf") or "?"
        lines.append(f"- {r['nome']} ({partido}/{uf})")
    if len(rows) > 10:
        lines.append(f"\n_...e mais {len(rows) - 10}_")
    return "\n".join(lines)


def format_votos(rows: list[dict], nome: str) -> str:
    if not rows:
        return f"Nenhum voto encontrado para {nome}."
    lines = [f"*Ultimos votos de {nome}:*\n"]
    for r in rows[:5]:
        data = r.get("data_votacao") or r.get("data_sessao") or "?"
        desc = r.get("descricao_simples") or r.get("descricao") or r.get("descricao_votacao") or "Sem descricao"
        voto = r.get("tipo_voto") or r.get("voto") or "?"
        emoji = _vote_emoji(voto)
        if len(desc) > 80:
            desc = desc[:77] + "..."
        lines.append(f"{emoji} *{voto}* — {desc}\n   _{data}_")
    if len(rows) > 5:
        lines.append(f"\n_...e mais {len(rows) - 5} votos_")
    return "\n".join(lines)


def format_candidatos(rows: list[dict]) -> str:
    if not rows:
        return "Nenhum candidato encontrado."
    lines = [f"*Candidatos ({len(rows)}):*\n"]
    for r in rows[:10]:
        situacao = r.get("situacao") or "?"
        partido = r.get("sigla_partido") or "?"
        is_elected = situacao and "ELEIT" in situacao.upper() and "NAO" not in situacao.upper()
        emoji = "✅" if is_elected else "❌"
        lines.append(f"{emoji} {r['nome_candidato']} ({partido}) — {situacao}")
    if len(rows) > 10:
        lines.append(f"\n_...e mais {len(rows) - 10}_")
    return "\n".join(lines)


def format_gastos_resumo(contratos: int, despesas: int, emendas: int) -> str:
    lines = [
        "*Dados de transparencia (CGU):*\n",
        f"📋 Contratos: {contratos:,}".replace(",", "."),
        f"💰 Registros de despesas: {despesas:,}".replace(",", "."),
        f"📝 Emendas parlamentares: {emendas:,}".replace(",", "."),
        "\nPara detalhes, pergunte:",
        '- "contratos saude"',
        '- "despesas educacao 2025"',
        '- "emendas fulano"',
    ]
    return "\n".join(lines)


def format_contratos(rows: list[dict]) -> str:
    if not rows:
        return "Nenhum contrato encontrado."
    lines = [f"*Contratos ({len(rows)}):*\n"]
    for r in rows[:5]:
        orgao = r.get("orgao") or "?"
        fornecedor = r.get("fornecedor") or "?"
        valor = r.get("valor_final") or r.get("valor_inicial")
        valor_str = f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") if valor else "?"
        objeto = r.get("objeto") or ""
        if len(objeto) > 60:
            objeto = objeto[:57] + "..."
        lines.append(f"- *{orgao}* → {fornecedor}\n  {objeto}\n  Valor: {valor_str}")
    if len(rows) > 5:
        lines.append(f"\n_...e mais {len(rows) - 5}_")
    return "\n".join(lines)


def format_emendas(rows: list[dict]) -> str:
    if not rows:
        return "Nenhuma emenda encontrada."
    lines = [f"*Emendas ({len(rows)}):*\n"]
    for r in rows[:5]:
        autor = r.get("nome_autor") or "?"
        funcao = r.get("funcao") or "?"
        valor = r.get("valor_pago")
        valor_str = f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") if valor else "?"
        lines.append(f"- *{autor}* | {funcao}\n  Pago: {valor_str}")
    if len(rows) > 5:
        lines.append(f"\n_...e mais {len(rows) - 5}_")
    return "\n".join(lines)


def format_help() -> str:
    return (
        "*O que posso fazer por voce:*\n\n"
        "🏛 *Deputados*\n"
        '  - "deputado Fulano"\n'
        '  - "deputados SP" ou "deputados PT"\n'
        '  - "votos deputado Fulano"\n\n'
        "🏛 *Senadores*\n"
        '  - "senador Fulano"\n'
        '  - "senadores RJ"\n'
        '  - "votos senador Fulano"\n\n'
        "🗳 *Eleicoes*\n"
        '  - "candidatos 2022 SP"\n'
        '  - "candidatos eleitos senador"\n\n'
        "💰 *Transparencia*\n"
        '  - "gastos"\n'
        '  - "contratos saude"\n'
        '  - "emendas fulano"\n\n'
        "📚 *Aprender*\n"
        '  - "o que sao emendas?"\n'
        '  - "como funciona o senado?"\n\n'
        "🔍 *Noticias*\n"
        '  - "noticias reforma tributaria"\n'
        '  - "noticias deputado Fulano"\n\n'
        "💡 Dica: mande *oi* ou *menu* pra ver isso de novo."
    )


def format_welcome() -> str:
    return (
        "Oi! 👋 Sou o assistente de cidadania.\n\n"
        "Posso te ajudar a acompanhar seus representantes, "
        "ver como votaram e consultar gastos do governo.\n\n"
        "Manda *menu* pra ver o que posso fazer!"
    )


def pagination_footer(total: int, offset: int, page_size: int) -> str:
    """Add pagination hint if there are more results."""
    shown = min(offset + page_size, total)
    if shown < total:
        return f"\n\n_Mostrando {offset + 1}-{shown} de {total}. Mande *mais* pra ver os proximos._"
    return ""


# ------------------------------------------------------------------
# Legislative glossary (MVP language simplification)
# ------------------------------------------------------------------

_GLOSSARY = {
    "PEC": "Proposta pra mudar a Constituicao",
    "PLP": "Proposta de nova lei complementar",
    "PL": "Projeto de Lei",
    "MP": "Medida Provisoria (vale como lei por 60 dias)",
    "PDL": "Projeto de Decreto Legislativo",
    "Requerimento de urgência": "Pedido pra votar rapido",
    "Requerimento de urgencia": "Pedido pra votar rapido",
    "Destaque": "Pedido pra votar uma parte separada",
    "Emenda": "Proposta de mudanca no texto",
    "Obstrução": "Partido tenta atrasar a votacao",
    "Obstrucao": "Partido tenta atrasar a votacao",
}


def simplify_text(text: str) -> str:
    """Replace legislative jargon with simple Portuguese."""
    if not text:
        return text
    result = text
    for term, simple in _GLOSSARY.items():
        if term in result:
            result = result.replace(term, f"{term} ({simple})")
    return result


def _vote_emoji(voto: str) -> str:
    v = (voto or "").lower()
    if v in ("sim", "yes"):
        return "✅"
    if v in ("nao", "não", "no"):
        return "❌"
    return "⚪"

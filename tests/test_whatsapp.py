"""Tests for WhatsApp router, formatter, handler and webhook."""

from unittest.mock import MagicMock, patch

import pytest

from src.whatsapp.router import Intent, parse
from src.whatsapp.formatter import (
    format_deputado,
    format_deputado_list,
    format_senador_list,
    format_votos,
    format_candidatos,
    format_contratos,
    format_emendas,
    format_gastos_resumo,
    format_help,
    format_welcome,
)
from src.whatsapp.handler import handle_message


# ==================================================================
# Router tests
# ==================================================================

class TestRouterGreetings:

    def test_oi(self):
        assert parse("oi").action == "welcome"

    def test_ola(self):
        assert parse("olá").action == "welcome"

    def test_menu(self):
        assert parse("menu").action == "help"

    def test_ajuda(self):
        assert parse("ajuda").action == "help"

    def test_empty(self):
        assert parse("").action == "welcome"

    def test_whitespace(self):
        assert parse("   ").action == "welcome"


class TestRouterDeputados:

    def test_single_deputado(self):
        i = parse("deputado Acacio Favacho")
        assert i.action == "deputado"
        assert i.name == "Acacio Favacho"

    def test_deputada(self):
        i = parse("deputada Maria")
        assert i.action == "deputado"
        assert i.name == "Maria"

    def test_deputados_uf(self):
        i = parse("deputados SP")
        assert i.action == "deputados"
        assert i.uf == "SP"

    def test_deputados_partido(self):
        i = parse("deputados PT")
        assert i.action == "deputados"
        assert i.partido == "PT"

    def test_deputados_uf_and_partido(self):
        i = parse("deputados SP PT")
        assert i.action == "deputados"
        assert i.uf == "SP"

    def test_votos_deputado(self):
        i = parse("votos deputado Fulano")
        assert i.action == "votos_deputado"
        assert i.name == "Fulano"

    def test_votos_do_deputado(self):
        i = parse("votos do deputado Ciclano")
        assert i.action == "votos_deputado"
        assert i.name == "Ciclano"

    def test_voto_deputada(self):
        i = parse("voto deputada Maria")
        assert i.action == "votos_deputado"
        assert i.name == "Maria"


class TestRouterSenadores:

    def test_single_senador(self):
        i = parse("senador Alan Rick")
        assert i.action == "senador"
        assert i.name == "Alan Rick"

    def test_senadores_uf(self):
        i = parse("senadores AC")
        assert i.action == "senadores"
        assert i.uf == "AC"

    def test_votos_senador(self):
        i = parse("votos senador Alan")
        assert i.action == "votos_senador"
        assert i.name == "Alan"

    def test_votos_da_senadora(self):
        i = parse("votos da senadora Simone")
        assert i.action == "votos_senador"
        assert i.name == "Simone"


class TestRouterCandidatos:

    def test_candidatos_basic(self):
        i = parse("candidatos")
        assert i.action == "candidatos"

    def test_candidatos_year(self):
        i = parse("candidatos 2022")
        assert i.action == "candidatos"
        assert i.ano == 2022

    def test_candidatos_year_uf(self):
        i = parse("candidatos 2022 SP")
        assert i.action == "candidatos"
        assert i.ano == 2022
        assert i.uf == "SP"

    def test_candidatos_eleitos(self):
        i = parse("candidatos eleitos")
        assert i.action == "candidatos"
        assert i.query == "ELEITO"

    def test_candidatos_cargo(self):
        i = parse("candidatos senador")
        assert i.action == "candidatos"
        assert "SENADOR" in i.cargo


class TestRouterCGU:

    def test_gastos(self):
        assert parse("gastos").action == "gastos"

    def test_transparencia(self):
        assert parse("transparencia").action == "gastos"

    def test_contratos(self):
        i = parse("contratos saude")
        assert i.action == "contratos"
        assert i.query == "saude"

    def test_contratos_empty(self):
        i = parse("contratos")
        assert i.action == "contratos"
        assert i.query is None

    def test_emendas(self):
        i = parse("emendas fulano")
        assert i.action == "emendas"
        assert i.query == "fulano"

    def test_despesas_ano(self):
        i = parse("despesas educacao 2025")
        assert i.action == "despesas"
        assert i.ano == 2025
        assert i.query == "educacao"


class TestRouterUnknown:

    def test_gibberish(self):
        i = parse("xyzabc123")
        assert i.action == "unknown"
        assert i.query == "xyzabc123"


# ==================================================================
# Formatter tests
# ==================================================================

class TestFormatterDeputado:

    def test_basic(self):
        msg = format_deputado({"nome": "Fulano", "sigla_partido": "PT", "sigla_uf": "SP"})
        assert "*Fulano*" in msg
        assert "PT" in msg

    def test_missing_fields(self):
        msg = format_deputado({"nome": "Fulano"})
        assert "*Fulano*" in msg
        assert "?" in msg


class TestFormatterLists:

    def test_empty_deputados(self):
        assert "Nenhum" in format_deputado_list([])

    def test_deputados_truncated(self):
        rows = [{"nome": f"Dep{i}", "sigla_partido": "X", "sigla_uf": "SP"} for i in range(15)]
        msg = format_deputado_list(rows)
        assert "...e mais 5" in msg

    def test_empty_senadores(self):
        assert "Nenhum" in format_senador_list([])


class TestFormatterVotos:

    def test_empty(self):
        assert "Nenhum voto" in format_votos([], "Fulano")

    def test_with_votes(self):
        rows = [{"data_votacao": "2026-03-25", "descricao": "PL 123", "tipo_voto": "Sim"}]
        msg = format_votos(rows, "Fulano")
        assert "✅" in msg
        assert "*Sim*" in msg

    def test_nao_vote(self):
        rows = [{"data_votacao": "2026-03-25", "descricao": "PL 123", "tipo_voto": "Nao"}]
        msg = format_votos(rows, "Fulano")
        assert "❌" in msg

    def test_truncated(self):
        rows = [{"data_votacao": "2026-03-25", "descricao": "PL", "tipo_voto": "Sim"}] * 8
        msg = format_votos(rows, "Fulano")
        assert "...e mais 3" in msg


class TestFormatterCandidatos:

    def test_empty(self):
        assert "Nenhum" in format_candidatos([])

    def test_eleito(self):
        rows = [{"nome_candidato": "Fulano", "sigla_partido": "PT", "situacao": "ELEITO"}]
        msg = format_candidatos(rows)
        assert "✅" in msg

    def test_nao_eleito(self):
        rows = [{"nome_candidato": "Ciclano", "sigla_partido": "MDB", "situacao": "NAO ELEITO"}]
        msg = format_candidatos(rows)
        assert "❌" in msg


class TestFormatterCGU:

    def test_gastos_resumo(self):
        msg = format_gastos_resumo(300, 500, 200)
        assert "300" in msg
        assert "500" in msg

    def test_contratos_empty(self):
        assert "Nenhum" in format_contratos([])

    def test_contratos_with_data(self):
        rows = [{"orgao": "Saude", "fornecedor": "ABC", "valor_final": 100000.0, "objeto": "Material"}]
        msg = format_contratos(rows)
        assert "Saude" in msg
        assert "R$" in msg

    def test_emendas_empty(self):
        assert "Nenhuma" in format_emendas([])


class TestFormatterMeta:

    def test_help(self):
        msg = format_help()
        assert "Deputados" in msg
        assert "Senadores" in msg
        assert "Transparencia" in msg

    def test_welcome(self):
        msg = format_welcome()
        assert "menu" in msg.lower()


# ==================================================================
# Handler integration tests (with mock DB)
# ==================================================================

class FakeMapping(dict):
    def __getattr__(self, key):
        try:
            return self[key]
        except KeyError:
            raise AttributeError(key)


class FakeMappingResult:
    def __init__(self, rows):
        self._rows = [FakeMapping(r) if isinstance(r, dict) else r for r in rows]

    def mappings(self):
        return self

    def all(self):
        return self._rows

    def first(self):
        return self._rows[0] if self._rows else None

    def scalar(self):
        return self._rows[0] if self._rows else 0


class FakeHandlerDB:
    def __init__(self):
        self._responses = []
        self._idx = 0

    def queue(self, *responses):
        self._responses = list(responses)
        self._idx = 0

    def execute(self, query, params=None):
        if self._idx < len(self._responses):
            val = self._responses[self._idx]
            self._idx += 1
            return FakeMappingResult(val if isinstance(val, list) else [val])
        return FakeMappingResult([])

    def commit(self):
        pass

    def close(self):
        pass


class TestHandlerIntegration:

    def test_welcome(self):
        db = FakeHandlerDB()
        msg = handle_message("oi", db)
        assert "assistente" in msg.lower()

    def test_help(self):
        db = FakeHandlerDB()
        msg = handle_message("menu", db)
        assert "Deputados" in msg

    def test_deputado_found(self):
        db = FakeHandlerDB()
        db.queue([{"nome": "Acacio", "sigla_partido": "MDB", "sigla_uf": "AP", "email": "a@b.com", "situacao": "Exercicio"}])
        msg = handle_message("deputado Acacio", db)
        assert "*Acacio*" in msg

    def test_deputado_not_found(self):
        db = FakeHandlerDB()
        db.queue([])
        msg = handle_message("deputado XYZXYZ", db)
        assert "nao encontrado" in msg.lower()

    def test_deputados_list(self):
        db = FakeHandlerDB()
        db.queue([
            {"nome": "Dep1", "sigla_partido": "PT", "sigla_uf": "SP"},
            {"nome": "Dep2", "sigla_partido": "MDB", "sigla_uf": "RJ"},
        ])
        msg = handle_message("deputados SP", db)
        assert "Dep1" in msg

    def test_votos_deputado(self):
        db = FakeHandlerDB()
        db.queue(
            [{"id": 1, "nome": "Acacio"}],
            [{"votacao_id": "V1", "data_votacao": "2026-03-25", "descricao": "PL 123", "descricao_simples": None, "tipo_voto": "Sim"}],
        )
        msg = handle_message("votos deputado Acacio", db)
        assert "✅" in msg

    def test_senador_found(self):
        db = FakeHandlerDB()
        db.queue([{"nome": "Alan Rick", "sigla_partido": "REP", "sigla_uf": "AC", "email": "a@b.com"}])
        msg = handle_message("senador Alan Rick", db)
        assert "*Alan Rick*" in msg

    def test_gastos(self):
        db = FakeHandlerDB()
        db.queue(300, 500, 200)
        msg = handle_message("gastos", db)
        assert "Contratos" in msg

    def test_contratos_search(self):
        db = FakeHandlerDB()
        db.queue([{"orgao": "Saude", "fornecedor": "ABC", "valor_final": 50000.0, "objeto": "Mat", "valor_inicial": None}])
        msg = handle_message("contratos saude", db)
        assert "Saude" in msg

    def test_unknown(self):
        db = FakeHandlerDB()
        msg = handle_message("asdfghjkl", db)
        assert "menu" in msg.lower()

    def test_candidatos(self):
        db = FakeHandlerDB()
        db.queue([{"nome_candidato": "Fulano", "sigla_partido": "PT", "situacao": "ELEITO"}])
        msg = handle_message("candidatos 2022 SP", db)
        assert "✅" in msg


# ==================================================================
# Webhook endpoint test
# ==================================================================

class TestWebhook:

    def test_webhook_returns_twiml(self):
        from fastapi.testclient import TestClient
        from src.api.main import app
        from src.db import get_db

        db = FakeHandlerDB()
        app.dependency_overrides[get_db] = lambda: db

        client = TestClient(app)
        resp = client.post(
            "/whatsapp/webhook",
            data={"Body": "oi", "From": "whatsapp:+5511999999999", "To": "whatsapp:+14155238886"},
        )

        app.dependency_overrides.clear()

        assert resp.status_code == 200
        assert "application/xml" in resp.headers["content-type"]
        assert "<Response>" in resp.text
        assert "<Message>" in resp.text
        assert "assistente" in resp.text.lower()

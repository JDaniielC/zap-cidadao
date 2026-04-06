"""Tests for WhatsApp FSM: router, formatter, session, states, slots, handler, webhook."""

import json
import time
from unittest.mock import MagicMock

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
    pagination_footer,
    simplify_text,
)
from src.whatsapp.session import Session, get_or_create, save, _phone_key
from src.whatsapp.slots import resolve
from src.whatsapp.states import State, dispatch


# ==================================================================
# Fake DB and Redis helpers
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


class FakeDB:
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


class FakeRedis:
    """In-memory Redis substitute for tests."""

    def __init__(self):
        self._store = {}

    def get(self, key):
        return self._store.get(key)

    def setex(self, key, ttl, value):
        self._store[key] = value

    def delete(self, key):
        self._store.pop(key, None)

    def flushall(self):
        self._store.clear()


# ==================================================================
# Router tests
# ==================================================================

class TestRouterGreetings:
    def test_oi(self):
        assert parse("oi").action == "welcome"

    def test_menu(self):
        assert parse("menu").action == "help"

    def test_empty(self):
        assert parse("").action == "welcome"

    def test_pagination(self):
        assert parse("mais").action == "pagination"

    def test_proximos(self):
        assert parse("próximos").action == "pagination"


class TestRouterDeputados:
    def test_single(self):
        i = parse("deputado Acacio Favacho")
        assert i.action == "deputado"
        assert i.name == "Acacio Favacho"

    def test_list_uf(self):
        i = parse("deputados SP")
        assert i.action == "deputados"
        assert i.uf == "SP"

    def test_votos(self):
        i = parse("votos deputado Fulano")
        assert i.action == "votos_deputado"
        assert i.name == "Fulano"

    def test_votos_do(self):
        i = parse("votos do deputado Ciclano")
        assert i.action == "votos_deputado"

    def test_votos_da_senadora(self):
        i = parse("votos da senadora Simone")
        assert i.action == "votos_senador"


class TestRouterSenadores:
    def test_single(self):
        i = parse("senador Alan Rick")
        assert i.action == "senador"

    def test_list_uf(self):
        i = parse("senadores AC")
        assert i.action == "senadores"
        assert i.uf == "AC"


class TestRouterCandidatos:
    def test_year_uf(self):
        i = parse("candidatos 2022 SP")
        assert i.ano == 2022
        assert i.uf == "SP"

    def test_eleitos(self):
        i = parse("candidatos eleitos")
        assert i.query == "ELEITO"


class TestRouterCGU:
    def test_gastos(self):
        assert parse("gastos").action == "gastos"

    def test_contratos(self):
        i = parse("contratos saude")
        assert i.action == "contratos"
        assert i.query == "saude"

    def test_despesas(self):
        i = parse("despesas educacao 2025")
        assert i.action == "despesas"
        assert i.ano == 2025


class TestRouterUnknown:
    def test_gibberish(self):
        assert parse("xyzabc123").action == "unknown"


# ==================================================================
# Formatter tests
# ==================================================================

class TestFormatter:
    def test_deputado_basic(self):
        msg = format_deputado({"nome": "Fulano", "sigla_partido": "PT", "sigla_uf": "SP"})
        assert "*Fulano*" in msg

    def test_empty_list(self):
        assert "Nenhum" in format_deputado_list([])

    def test_truncated_list(self):
        rows = [{"nome": f"D{i}", "sigla_partido": "X", "sigla_uf": "SP"} for i in range(15)]
        assert "...e mais 5" in format_deputado_list(rows)

    def test_votos_empty(self):
        assert "Nenhum voto" in format_votos([], "Fulano")

    def test_votos_sim(self):
        rows = [{"data_votacao": "2026-03-25", "descricao": "PL 123", "tipo_voto": "Sim"}]
        assert "✅" in format_votos(rows, "F")

    def test_votos_nao(self):
        rows = [{"data_votacao": "2026-03-25", "descricao": "PL 123", "tipo_voto": "Nao"}]
        assert "❌" in format_votos(rows, "F")

    def test_candidato_eleito(self):
        rows = [{"nome_candidato": "F", "sigla_partido": "PT", "situacao": "ELEITO"}]
        assert "✅" in format_candidatos(rows)

    def test_candidato_nao_eleito(self):
        rows = [{"nome_candidato": "F", "sigla_partido": "PT", "situacao": "NAO ELEITO"}]
        assert "❌" in format_candidatos(rows)

    def test_gastos(self):
        msg = format_gastos_resumo(300, 500, 200)
        assert "300" in msg

    def test_contratos_empty(self):
        assert "Nenhum" in format_contratos([])

    def test_emendas_empty(self):
        assert "Nenhuma" in format_emendas([])

    def test_help_content(self):
        msg = format_help()
        assert "Deputados" in msg
        assert "Transparencia" in msg

    def test_welcome(self):
        assert "menu" in format_welcome().lower()


class TestPaginationFooter:
    def test_has_more(self):
        msg = pagination_footer(total=50, offset=0, page_size=10)
        assert "mais" in msg.lower()
        assert "1-10 de 50" in msg

    def test_last_page(self):
        msg = pagination_footer(total=50, offset=40, page_size=10)
        assert msg == ""

    def test_exact_fit(self):
        msg = pagination_footer(total=10, offset=0, page_size=10)
        assert msg == ""


class TestSimplifyText:
    def test_pec(self):
        result = simplify_text("Votacao da PEC 123/2026")
        assert "Constituicao" in result

    def test_requerimento_urgencia(self):
        result = simplify_text("Requerimento de urgencia para PL")
        assert "votar rapido" in result

    def test_none(self):
        assert simplify_text(None) is None

    def test_no_match(self):
        assert simplify_text("texto normal") == "texto normal"


# ==================================================================
# Session tests
# ==================================================================

class TestSession:
    def test_new_session(self):
        s = Session(phone="whatsapp:+5511999")
        assert s.state == "IDLE"
        assert s.is_new_user is True

    def test_not_new_after_uf(self):
        s = Session(phone="whatsapp:+5511999", uf="SP")
        assert s.is_new_user is False

    def test_json_roundtrip(self):
        s = Session(phone="test", uf="SP", city="Santos", state="BROWSING",
                    last_entity_type="deputado", last_entity_name="Silva",
                    last_params={"uf": "SP"}, result_offset=10, result_total=50)
        restored = Session.from_json(s.to_json())
        assert restored.uf == "SP"
        assert restored.city == "Santos"
        assert restored.state == "BROWSING"
        assert restored.last_params == {"uf": "SP"}
        assert restored.result_offset == 10

    def test_get_or_create_new(self):
        r = FakeRedis()
        s = get_or_create(r, "whatsapp:+5511999")
        assert s.state == "IDLE"
        assert s.phone == "whatsapp:+5511999"

    def test_get_or_create_existing(self):
        r = FakeRedis()
        original = Session(phone="whatsapp:+5511999", uf="PE", city="Recife")
        save(r, original)

        loaded = get_or_create(r, "whatsapp:+5511999")
        assert loaded.uf == "PE"
        assert loaded.city == "Recife"

    def test_save_sets_updated_at(self):
        r = FakeRedis()
        s = Session(phone="test", updated_at=0)
        save(r, s)
        assert s.updated_at > 0

    def test_phone_key_hashed(self):
        key = _phone_key("whatsapp:+5511999")
        assert key.startswith("session:")
        assert "+5511999" not in key


# ==================================================================
# Slot resolution tests
# ==================================================================

class TestSlots:
    def test_anaphora_votos_dele_deputado(self):
        session = Session(phone="t", last_entity_type="deputado", last_entity_name="Silva")
        intent = Intent(action="unknown", query="votos dele")
        resolved = resolve(intent, session)
        assert resolved.action == "votos_deputado"
        assert resolved.name == "Silva"

    def test_anaphora_votos_dela_senadora(self):
        session = Session(phone="t", last_entity_type="senador", last_entity_name="Simone")
        intent = Intent(action="unknown", query="votos dela")
        resolved = resolve(intent, session)
        assert resolved.action == "votos_senador"
        assert resolved.name == "Simone"

    def test_no_anaphora_when_name_present(self):
        session = Session(phone="t", last_entity_type="deputado", last_entity_name="Silva")
        intent = Intent(action="votos_deputado", name="Outro")
        resolved = resolve(intent, session)
        assert resolved.name == "Outro"

    def test_auto_fill_uf(self):
        session = Session(phone="t", uf="PE")
        intent = Intent(action="deputados")
        resolved = resolve(intent, session)
        assert resolved.uf == "PE"

    def test_no_auto_fill_when_explicit(self):
        session = Session(phone="t", uf="PE")
        intent = Intent(action="deputados", uf="SP")
        resolved = resolve(intent, session)
        assert resolved.uf == "SP"

    def test_no_context(self):
        session = Session(phone="t")
        intent = Intent(action="unknown", query="votos dele")
        resolved = resolve(intent, session)
        assert resolved.action == "unknown"


# ==================================================================
# State machine tests
# ==================================================================

class TestOnboardingFlow:
    def test_new_user_oi_starts_onboarding(self):
        db = FakeDB()
        session = Session(phone="t")
        response, session = dispatch("oi", session, db)
        assert session.state == State.ONBOARDING_UF
        assert "estado" in response.lower()

    def test_valid_uf_transitions_to_city(self):
        db = FakeDB()
        session = Session(phone="t", state=State.ONBOARDING_UF)
        response, session = dispatch("PE", session, db)
        assert session.state == State.ONBOARDING_CITY
        assert session.uf == "PE"
        assert "cidade" in response.lower()

    def test_invalid_uf_stays(self):
        db = FakeDB()
        session = Session(phone="t", state=State.ONBOARDING_UF)
        response, session = dispatch("XYZ", session, db)
        assert session.state == State.ONBOARDING_UF
        assert "reconheci" in response.lower()

    def test_city_completes_onboarding(self):
        db = FakeDB()
        session = Session(phone="t", state=State.ONBOARDING_CITY, uf="PE")
        response, session = dispatch("Recife", session, db)
        assert session.state == State.IDLE
        assert session.city == "Recife"
        assert "Recife" in response

    def test_full_onboarding_flow(self):
        db = FakeDB()
        session = Session(phone="t")

        # Step 1: oi
        response, session = dispatch("oi", session, db)
        assert session.state == State.ONBOARDING_UF

        # Step 2: UF
        response, session = dispatch("SP", session, db)
        assert session.state == State.ONBOARDING_CITY
        assert session.uf == "SP"

        # Step 3: City
        response, session = dispatch("Santos", session, db)
        assert session.state == State.IDLE
        assert session.city == "Santos"


class TestReturningUser:
    def test_oi_shows_welcome_without_onboarding(self):
        db = FakeDB()
        session = Session(phone="t", uf="SP", city="Santos")
        response, session = dispatch("oi", session, db)
        assert session.state == State.IDLE
        assert "Santos/SP" in response


class TestGlobalReset:
    def test_menu_resets_to_idle(self):
        db = FakeDB()
        session = Session(phone="t", state=State.ONBOARDING_UF)
        response, session = dispatch("menu", session, db)
        assert session.state == State.IDLE
        assert "Deputados" in response

    def test_ajuda_resets(self):
        db = FakeDB()
        session = Session(phone="t", state=State.BROWSING)
        response, session = dispatch("ajuda", session, db)
        assert session.state == State.IDLE


class TestBrowsing:
    def test_mais_paginates(self):
        db = FakeDB()
        db.queue(
            50,  # COUNT
            [{"nome": f"Dep{i}", "sigla_partido": "X", "sigla_uf": "SP",
              "id": i, "nome_civil": None, "url_foto": None, "email": None,
              "situacao": None, "sexo": None, "ativo": True,
              "id_legislatura": None, "condicao_eleitoral": None,
              "gabinete_sala": None, "gabinete_predio": None,
              "gabinete_telefone": None, "data_nascimento": None,
              "escolaridade": None, "municipio_nascimento": None,
              "uf_nascimento": None, "created_at": None, "updated_at": None}
             for i in range(10)],
        )
        session = Session(phone="t", state=State.BROWSING,
                          last_action="deputados", last_params={"uf": "SP", "partido": None},
                          result_offset=0, result_total=50)
        response, session = dispatch("mais", session, db)
        assert session.result_offset == 10
        assert session.state == State.BROWSING

    def test_mais_at_end(self):
        db = FakeDB()
        session = Session(phone="t", state=State.BROWSING,
                          last_action="deputados", last_params={"uf": "SP"},
                          result_offset=40, result_total=50)
        response, session = dispatch("mais", session, db)
        assert session.state == State.IDLE
        assert "mais resultados" not in response.lower() or "Nao ha" in response

    def test_new_query_exits_browsing(self):
        db = FakeDB()
        db.queue([{"nome": "Acacio", "sigla_partido": "MDB", "sigla_uf": "AP",
                   "id": 1, "nome_civil": None, "url_foto": None, "email": None,
                   "situacao": None, "sexo": None, "ativo": True,
                   "id_legislatura": None, "condicao_eleitoral": None,
                   "gabinete_sala": None, "gabinete_predio": None,
                   "gabinete_telefone": None, "data_nascimento": None,
                   "escolaridade": None, "municipio_nascimento": None,
                   "uf_nascimento": None, "created_at": None, "updated_at": None}])
        session = Session(phone="t", state=State.BROWSING,
                          last_action="deputados", last_params={},
                          result_offset=10, result_total=50)
        response, session = dispatch("deputado Acacio", session, db)
        assert "Acacio" in response


class TestIdleQueries:
    def test_deputado(self):
        db = FakeDB()
        db.queue([{"nome": "Acacio", "sigla_partido": "MDB", "sigla_uf": "AP",
                   "id": 1, "email": "a@b.com", "situacao": "Exercicio"}])
        session = Session(phone="t", uf="SP")
        response, session = dispatch("deputado Acacio", session, db)
        assert "*Acacio*" in response
        assert session.last_entity_type == "deputado"
        assert session.last_entity_name == "Acacio"

    def test_deputado_not_found(self):
        db = FakeDB()
        db.queue([])
        session = Session(phone="t", uf="SP")
        response, session = dispatch("deputado XYZXYZ", session, db)
        assert "nao encontrado" in response.lower()

    def test_gastos(self):
        db = FakeDB()
        db.queue(300, 500, 200)
        session = Session(phone="t", uf="SP")
        response, session = dispatch("gastos", session, db)
        assert "Contratos" in response

    def test_unknown_message(self):
        db = FakeDB()
        session = Session(phone="t", uf="SP")
        response, session = dispatch("asdkjhaskdj", session, db)
        assert "menu" in response.lower()


class TestContextResolution:
    def test_votos_dele_after_deputado(self):
        db = FakeDB()
        # First: find deputado
        db.queue(
            [{"nome": "Silva", "sigla_partido": "PT", "sigla_uf": "SP",
              "id": 42, "email": None, "situacao": None}]
        )
        session = Session(phone="t", uf="SP")
        response, session = dispatch("deputado Silva", session, db)
        assert session.last_entity_name == "Silva"

        # Second: votos dele
        db.queue(
            [{"id": 42, "nome": "Silva"}],
            [{"votacao_id": "V1", "data_votacao": "2026-03-25",
              "descricao": "PL 123", "descricao_simples": None, "tipo_voto": "Sim"}],
        )
        response, session = dispatch("votos dele", session, db)
        assert "✅" in response


# ==================================================================
# Webhook endpoint test
# ==================================================================

class TestWebhook:
    def test_webhook_returns_twiml(self):
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        from src.api.main import app
        from src.db import get_db

        db = FakeDB()
        fake_redis = FakeRedis()

        app.dependency_overrides[get_db] = lambda: db

        with patch("src.api.whatsapp.get_redis", return_value=fake_redis):
            client = TestClient(app)
            resp = client.post(
                "/whatsapp/webhook",
                data={"Body": "menu", "From": "whatsapp:+5511999", "To": "whatsapp:+14155238886"},
            )

        app.dependency_overrides.clear()

        assert resp.status_code == 200
        assert "application/xml" in resp.headers["content-type"]
        assert "<Message>" in resp.text
        assert "Deputados" in resp.text

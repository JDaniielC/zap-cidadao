"""Tests for the NLP simplification and intent resolution modules."""

from unittest.mock import MagicMock, patch

import pytest

from src.nlp.intent_resolver import resolve_intent, _call_llm
from src.nlp.simplifier import (
    SYSTEM_PROMPT,
    _simplify_text,
    simplify_camara_votacoes,
    simplify_senado_votacoes,
    simplify_camara_proposicoes,
    simplify_all,
)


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


class FakeDB:
    def __init__(self):
        self._responses = []
        self._idx = 0
        self.executed = []

    def queue(self, *responses):
        self._responses = list(responses)
        self._idx = 0

    def execute(self, query, params=None):
        self.executed.append({"query": str(query), "params": params})
        if self._idx < len(self._responses):
            val = self._responses[self._idx]
            self._idx += 1
            return FakeMappingResult(val if isinstance(val, list) else [val])
        return FakeMappingResult([])

    def commit(self):
        pass

    def close(self):
        pass


class FakeChoiceMessage:
    def __init__(self, content):
        self.content = content


class FakeChoice:
    def __init__(self, text):
        self.message = FakeChoiceMessage(text)


class FakeCompletion:
    def __init__(self, text):
        self.choices = [FakeChoice(text)]


class FakeCompletions:
    """Fake for client.chat.completions.create."""
    def __init__(self, responses=None):
        self._responses = responses or ["Texto simplificado."]
        self._idx = 0

    def create(self, **kwargs):
        if self._idx < len(self._responses):
            resp = self._responses[self._idx]
            self._idx += 1
            return FakeCompletion(resp)
        return FakeCompletion("Simplificado.")


class FakeChat:
    def __init__(self, responses=None):
        self.completions = FakeCompletions(responses)


class FakeOpenAIClient:
    def __init__(self, responses=None):
        self.chat = FakeChat(responses)


class TestSimplifyText:

    def test_calls_client(self):
        client = FakeOpenAIClient(["Resposta simples."])
        result = _simplify_text(client, "PEC 123/2026 - Altera dispositivo constitucional")
        assert result == "Resposta simples."

    def test_strips_whitespace(self):
        client = FakeOpenAIClient(["  Resposta com espacos.  "])
        result = _simplify_text(client, "Texto qualquer")
        assert result == "Resposta com espacos."


class TestSimplifyPrompt:

    def test_prompt_has_key_instructions(self):
        assert "6th grade" in SYSTEM_PROMPT or "12-year-old" in SYSTEM_PROMPT
        assert "2 short sentences" in SYSTEM_PROMPT
        assert "jargon" in SYSTEM_PROMPT
        assert "factual" in SYSTEM_PROMPT
        assert "Portuguese" in SYSTEM_PROMPT


class TestSimplifyCamaraVotacoes:

    def test_processes_batch(self):
        db = FakeDB()
        db.queue(
            [{"id": "V1", "descricao": "PEC 123 - Altera CF"}],
            [],  # second query returns empty = done
        )

        with patch("src.nlp.simplifier._get_client", return_value=FakeOpenAIClient()), \
             patch("src.nlp.simplifier.SessionLocal", return_value=db), \
             patch("src.nlp.simplifier.time.sleep"):
            total = simplify_camara_votacoes()

        assert total == 1
        # Check UPDATE was called
        update_calls = [c for c in db.executed if "UPDATE" in c["query"]]
        assert len(update_calls) == 1
        assert update_calls[0]["params"]["id"] == "V1"

    def test_skips_on_error(self):
        db = FakeDB()
        db.queue(
            [{"id": "V1", "descricao": "Texto"}],
            [],
        )
        error_model = MagicMock()
        error_model.generate_content.side_effect = Exception("API error")

        with patch("src.nlp.simplifier._get_client", return_value=error_model), \
             patch("src.nlp.simplifier.SessionLocal", return_value=db), \
             patch("src.nlp.simplifier.time.sleep"), \
             patch("src.nlp.simplifier._simplify_text", side_effect=Exception("fail")):
            total = simplify_camara_votacoes()

        assert total == 0

    def test_empty_table(self):
        db = FakeDB()
        db.queue([])

        with patch("src.nlp.simplifier._get_client", return_value=FakeOpenAIClient()), \
             patch("src.nlp.simplifier.SessionLocal", return_value=db):
            total = simplify_camara_votacoes()

        assert total == 0


class TestSimplifySenado:

    def test_processes_batch(self):
        db = FakeDB()
        db.queue(
            [{"codigo_sessao_votacao": 7051, "descricao_votacao": "Votacao PLP 77"}],
            [],
        )

        with patch("src.nlp.simplifier._get_client", return_value=FakeOpenAIClient()), \
             patch("src.nlp.simplifier.SessionLocal", return_value=db), \
             patch("src.nlp.simplifier.time.sleep"):
            total = simplify_senado_votacoes()

        assert total == 1

    def test_empty_table(self):
        db = FakeDB()
        db.queue([])

        with patch("src.nlp.simplifier._get_client", return_value=FakeOpenAIClient()), \
             patch("src.nlp.simplifier.SessionLocal", return_value=db):
            total = simplify_senado_votacoes()

        assert total == 0


class TestSimplifyProposicoes:

    def test_processes_batch(self):
        db = FakeDB()
        db.queue(
            [{"id": 12345, "ementa": "Dispoe sobre transparencia"}],
            [],
        )

        with patch("src.nlp.simplifier._get_client", return_value=FakeOpenAIClient()), \
             patch("src.nlp.simplifier.SessionLocal", return_value=db), \
             patch("src.nlp.simplifier.time.sleep"):
            total = simplify_camara_proposicoes()

        assert total == 1

    def test_empty_table(self):
        db = FakeDB()
        db.queue([])

        with patch("src.nlp.simplifier._get_client", return_value=FakeOpenAIClient()), \
             patch("src.nlp.simplifier.SessionLocal", return_value=db):
            total = simplify_camara_proposicoes()

        assert total == 0


class TestSimplifyAll:

    def test_calls_all_three(self):
        with patch("src.nlp.simplifier.simplify_camara_votacoes", return_value=10) as mc, \
             patch("src.nlp.simplifier.simplify_senado_votacoes", return_value=5) as ms, \
             patch("src.nlp.simplifier.simplify_camara_proposicoes", return_value=3) as mp:
            result = simplify_all()

        assert result == {"camara_votacoes": 10, "senado_votacoes": 5, "camara_proposicoes": 3}
        mc.assert_called_once()
        ms.assert_called_once()
        mp.assert_called_once()


# ==================================================================
# Intent resolver tests
# ==================================================================

class FakeResolverClient:
    """Fake OpenAI client for intent resolver tests."""
    def __init__(self, response_text):
        self.chat = FakeChat([response_text])


class TestIntentResolver:

    def test_resolves_deputado_query(self):
        response = '{"action": "deputados", "name": null, "uf": "PE", "partido": null, "ano": null, "cargo": null, "query": null}'
        client = FakeResolverClient(response)

        with patch("src.nlp.intent_resolver._get_client", return_value=client):
            result = resolve_intent("me mostra os politicos de pernambuco")

        assert result["action"] == "deputados"
        assert result["uf"] == "PE"

    def test_resolves_gastos(self):
        response = '{"action": "gastos", "name": null, "uf": null, "partido": null, "ano": null, "cargo": null, "query": null}'
        client = FakeResolverClient(response)

        with patch("src.nlp.intent_resolver._get_client", return_value=client):
            result = resolve_intent("quanto o governo gastou")

        assert result["action"] == "gastos"

    def test_resolves_votos(self):
        response = '{"action": "votos_deputado", "name": "Silva", "uf": null, "partido": null, "ano": null, "cargo": null, "query": null}'
        client = FakeResolverClient(response)

        with patch("src.nlp.intent_resolver._get_client", return_value=client):
            result = resolve_intent("como que o silva votou na camara")

        assert result["action"] == "votos_deputado"
        assert result["name"] == "Silva"

    def test_returns_none_for_unknown(self):
        response = '{"action": "unknown", "name": null, "uf": null, "partido": null, "ano": null, "cargo": null, "query": null}'
        client = FakeResolverClient(response)

        with patch("src.nlp.intent_resolver._get_client", return_value=client):
            result = resolve_intent("asldkjaslkdj")

        assert result is None

    def test_returns_none_without_api_key(self):
        with patch("src.nlp.intent_resolver._get_client", return_value=None):
            result = resolve_intent("qualquer coisa")

        assert result is None

    def test_returns_none_on_error(self):
        with patch("src.nlp.intent_resolver._get_client", return_value=FakeResolverClient("{}")), \
             patch("src.nlp.intent_resolver._call_llm", side_effect=Exception("API error")):
            result = resolve_intent("qualquer coisa")

        assert result is None

    def test_handles_markdown_fenced_json(self):
        response = '```json\n{"action": "gastos", "name": null, "uf": null, "partido": null, "ano": null, "cargo": null, "query": null}\n```'
        client = FakeResolverClient(response)

        with patch("src.nlp.intent_resolver._get_client", return_value=client):
            result = resolve_intent("gastos do governo")

        assert result["action"] == "gastos"


class TestLLMFallbackInStates:

    def test_unknown_triggers_llm(self):
        from src.whatsapp.states import _try_llm_resolve
        from src.whatsapp.router import Intent

        with patch("src.nlp.intent_resolver.resolve_intent",
                   return_value={"action": "gastos", "name": None, "uf": None,
                                 "partido": None, "ano": None, "cargo": None, "query": None}):
            intent = _try_llm_resolve(Intent(action="unknown", query="quanto gastaram"))

        assert intent.action == "gastos"

    def test_llm_failure_keeps_unknown(self):
        from src.whatsapp.states import _try_llm_resolve
        from src.whatsapp.router import Intent

        with patch("src.nlp.intent_resolver.resolve_intent", return_value=None):
            intent = _try_llm_resolve(Intent(action="unknown", query="asdf"))

        assert intent.action == "unknown"

    def test_llm_routes_to_web_search(self):
        from src.whatsapp.states import _try_llm_resolve
        from src.whatsapp.router import Intent

        with patch("src.nlp.intent_resolver.resolve_intent",
                   return_value={"action": "web_search", "name": None, "uf": None,
                                 "partido": None, "ano": None, "cargo": None,
                                 "query": "Lula noticias semana"}):
            intent = _try_llm_resolve(Intent(action="unknown", query="o que o lula fez essa semana"))

        assert intent.action == "web_search"
        assert intent.query == "Lula noticias semana"

    def test_llm_routes_off_topic(self):
        from src.whatsapp.states import _try_llm_resolve
        from src.whatsapp.router import Intent

        with patch("src.nlp.intent_resolver.resolve_intent",
                   return_value={"action": "off_topic", "name": None, "uf": None,
                                 "partido": None, "ano": None, "cargo": None,
                                 "query": None}):
            intent = _try_llm_resolve(Intent(action="unknown", query="qual o placar do jogo"))

        assert intent.action == "off_topic"


class TestOffTopicHandler:

    def test_off_topic_response(self):
        from src.whatsapp.handler import _off_topic_response
        result = _off_topic_response()
        assert "foge do meu alcance" in result
        assert "politica" in result.lower()
        assert "menu" in result.lower()


# ==================================================================
# Web search tests
# ==================================================================

class TestWebSearch:

    def test_search_success(self):
        from src.nlp.web_search import web_search
        client = FakeOpenAIClient(["Lula assinou novo decreto sobre educacao."])

        with patch("src.nlp.web_search._get_client", return_value=client):
            result = web_search("lula noticias")

        assert "🔍" in result
        assert "Lula" in result

    def test_search_no_api_key(self):
        from src.nlp.web_search import web_search

        with patch("src.nlp.web_search._get_client", return_value=None):
            result = web_search("qualquer coisa")

        assert "nao disponivel" in result.lower()

    def test_search_error(self):
        from src.nlp.web_search import web_search

        with patch("src.nlp.web_search._get_client", return_value=FakeOpenAIClient()), \
             patch("src.nlp.web_search._search", side_effect=Exception("API down")):
            result = web_search("qualquer coisa")

        assert "Tente novamente" in result


class TestRouterWebSearch:

    def test_noticias(self):
        from src.whatsapp.router import parse
        i = parse("noticias reforma tributaria")
        assert i.action == "web_search"
        assert i.query == "reforma tributaria"

    def test_buscar(self):
        from src.whatsapp.router import parse
        i = parse("buscar deputado fulano")
        assert i.action == "web_search"
        assert i.query == "deputado fulano"

    def test_noticias_empty(self):
        from src.whatsapp.router import parse
        i = parse("noticias")
        assert i.action == "web_search"
        assert i.query == "politica brasil"


# ==================================================================
# Educational tests
# ==================================================================

class TestEducational:

    def test_answer_success(self):
        from src.nlp.educational import answer_question
        client = FakeOpenAIClient(["Emendas sao propostas de mudanca em projetos de lei."])

        with patch("src.nlp.educational._get_client", return_value=client):
            result = answer_question("o que sao emendas?")

        assert "📚" in result
        assert "Emendas" in result

    def test_answer_no_api_key(self):
        from src.nlp.educational import answer_question

        with patch("src.nlp.educational._get_client", return_value=None):
            result = answer_question("qualquer coisa")

        assert "Nao consigo" in result

    def test_answer_error(self):
        from src.nlp.educational import answer_question

        with patch("src.nlp.educational._get_client", return_value=FakeOpenAIClient()), \
             patch("src.nlp.educational._ask", side_effect=Exception("fail")):
            result = answer_question("qualquer coisa")

        assert "Tente novamente" in result

    def test_off_topic(self):
        from src.nlp.educational import answer_question
        client = FakeOpenAIClient(["OFF_TOPIC"])

        with patch("src.nlp.educational._get_client", return_value=client):
            result = answer_question("qual o placar do jogo de ontem?")

        assert "foge do meu alcance" in result
        assert "politica" in result.lower()


class TestRouterEducativo:

    def test_o_que_sao(self):
        from src.whatsapp.router import parse
        i = parse("o que sao emendas")
        assert i.action == "educativo"
        assert "emendas" in i.query

    def test_o_que_e(self):
        from src.whatsapp.router import parse
        i = parse("o que é uma PEC")
        assert i.action == "educativo"

    def test_como_funciona(self):
        from src.whatsapp.router import parse
        i = parse("como funciona o senado")
        assert i.action == "educativo"

    def test_explica(self):
        from src.whatsapp.router import parse
        i = parse("explica o que e votacao nominal")
        assert i.action == "educativo"

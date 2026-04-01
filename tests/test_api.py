"""Tests for the FastAPI REST API endpoints."""

from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from src.api.main import app
from src.db import get_db


# ------------------------------------------------------------------
# Fake DB for API tests
# ------------------------------------------------------------------

class FakeRow(dict):
    """Dict that also supports attribute access (SQLAlchemy Row compat)."""
    def __getattr__(self, key):
        try:
            return self[key]
        except KeyError:
            raise AttributeError(key)


class FakeResult:
    def __init__(self, rows):
        self._rows = rows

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
        self._call_index = 0

    def queue(self, *responses):
        """Queue responses in order: each execute() call pops the next one."""
        self._responses = list(responses)
        self._call_index = 0
        return self

    def execute(self, query, params=None):
        if self._call_index < len(self._responses):
            val = self._responses[self._call_index]
            self._call_index += 1
            return FakeResult(val if isinstance(val, list) else [val])
        return FakeResult([])

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


@pytest.fixture
def fake_db():
    return FakeDB()


@pytest.fixture
def client(fake_db):
    app.dependency_overrides[get_db] = lambda: fake_db
    yield TestClient(app)
    app.dependency_overrides.clear()


# ------------------------------------------------------------------
# Sample data
# ------------------------------------------------------------------

DEPUTADO = FakeRow(
    id=204379, nome="Acacio Favacho", nome_civil="Acacio Favacho Neto",
    sigla_partido="MDB", sigla_uf="AP", url_foto="http://foto.jpg",
    email="dep@camara.leg.br", situacao="Exercicio", sexo="M",
    ativo=True, id_legislatura=57, condicao_eleitoral="Titular",
    gabinete_sala="379", gabinete_predio="4", gabinete_telefone="1234",
    data_nascimento="1983-09-28", escolaridade="Superior",
    municipio_nascimento="Macapa", uf_nascimento="AP",
    created_at="2026-01-01", updated_at="2026-01-01",
)

SENADOR = FakeRow(
    codigo_parlamentar=5672, nome="Alan Rick",
    nome_completo="Alan Rick Miranda de Souza",
    sigla_partido="REPUBLICANOS", sigla_uf="AC", sexo="M",
    url_foto="http://foto.jpg", url_pagina="http://senado.leg.br",
    email="alan@senado.leg.br", em_exercicio=True,
    created_at="2026-01-01", updated_at="2026-01-01",
)

CANDIDATO = FakeRow(
    id=1, ano_eleicao=2022, turno=1, sigla_uf="SP",
    codigo_cargo=6, descricao_cargo="DEPUTADO FEDERAL",
    numero_candidato="1234", nome_candidato="Fulano da Silva",
    nome_urna="FULANO", sigla_partido="PT", situacao="ELEITO",
    email="fulano@email.com", url_foto=None,
    created_at="2026-01-01",
)

CONTRATO = FakeRow(
    id="123", orgao="Ministerio da Saude", fornecedor="Empresa ABC",
    cnpj_fornecedor="12.345.678/0001-90", objeto="Material hospitalar",
    valor_inicial=100000.00, valor_final=120000.00,
    data_inicio="2026-01-01", data_fim="2026-12-31",
    situacao="Vigente", created_at="2026-01-01",
)

DESPESA = FakeRow(
    id=1, ano=2025, mes=6, orgao="Ministerio da Educacao",
    funcao="Educacao", subfuncao="Ensino Superior",
    programa="Programa Uni", acao="Acao X",
    valor_empenhado=5000000.00, valor_liquidado=4500000.00,
    valor_pago=4000000.00, created_at="2026-01-01",
)

EMENDA = FakeRow(
    codigo_emenda="EM001", ano=2025, tipo_emenda="Individual",
    autor="Deputado X", nome_autor="Fulano de Tal",
    numero_emenda="12345", localidade_gasto="Sao Paulo - SP",
    funcao="Saude", subfuncao="Atencao Basica",
    valor_empenhado=1000000.00, valor_liquidado=800000.00,
    valor_pago=500000.00, created_at="2026-01-01",
)

VOTO_DEPUTADO = FakeRow(
    votacao_id="2595984-34", data_votacao="2026-03-25",
    descricao="PL 1234/2026", descricao_simples=None, tipo_voto="Sim",
)

VOTO_SENADOR = FakeRow(
    codigo_sessao_votacao=7051, data_sessao="2026-03-24",
    identificacao_materia="PLP 77/2026",
    descricao_votacao="Votacao da PLP 77/2026",
    descricao_simples=None, voto="Sim",
)

VOTACAO_CAMARA = FakeRow(
    id="2595984-34", data_votacao="2026-03-25", data_hora_registro=None,
    sigla_orgao="PLEN", descricao="PL 1234/2026",
    descricao_simples=None, descricao_simples_aprovada=False,
    aprovacao=1, votos_sim=300, votos_nao=100, votos_abstencao=5,
    impacto="alto", created_at="2026-01-01",
)

SESSAO_SENADO = FakeRow(
    codigo_sessao_votacao=7051, codigo_sessao=550535,
    codigo_sessao_legislativa=14, sigla_tipo_sessao="DOR",
    numero_sessao=25, data_sessao="2026-03-24",
    sequencial_sessao=1, votacao_secreta=False,
    descricao_votacao="Votacao da PLP 77/2026",
    resultado_votacao="A", codigo_materia=158293,
    sigla_materia="PLP", numero_materia="77", ano_materia=2026,
    identificacao_materia="PLP 77/2026",
    ementa="Altera lei complementar", id_processo=12345,
    total_votos_sim=55, total_votos_nao=20, total_votos_abstencao=2,
    descricao_simples=None, descricao_simples_aprovada=False,
    impacto=None, created_at="2026-01-01", updated_at="2026-01-01",
)

PROPOSICAO = FakeRow(
    id=2612345, sigla_tipo="PL", numero=1234, ano=2026,
    ementa="Dispoe sobre transparencia", ementa_simples=None,
    data_apresentacao="2026-03-15", status="Tramitando",
    uri="http://camara.leg.br", created_at="2026-01-01",
    updated_at="2026-01-01",
)


# ------------------------------------------------------------------
# Health
# ------------------------------------------------------------------

class TestHealth:

    def test_health_ok(self, client, fake_db):
        # health calls: SELECT 1, then 4 COUNT queries
        fake_db.queue(1, 555, 86, 28150, 309)
        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["database"] == "connected"


# ------------------------------------------------------------------
# Camara
# ------------------------------------------------------------------

class TestCamaraDeputados:

    def test_list_deputados(self, client, fake_db):
        fake_db.queue(1, [DEPUTADO])
        resp = client.get("/camara/deputados")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 1
        assert data["items"][0]["nome"] == "Acacio Favacho"

    def test_list_deputados_filter_partido(self, client, fake_db):
        fake_db.queue(1, [DEPUTADO])
        resp = client.get("/camara/deputados?partido=MDB")
        assert resp.status_code == 200

    def test_list_deputados_filter_uf(self, client, fake_db):
        fake_db.queue(1, [DEPUTADO])
        resp = client.get("/camara/deputados?uf=AP")
        assert resp.status_code == 200

    def test_list_deputados_search_nome(self, client, fake_db):
        fake_db.queue(1, [DEPUTADO])
        resp = client.get("/camara/deputados?nome=acacio")
        assert resp.status_code == 200
        assert resp.json()["total"] == 1

    def test_list_deputados_empty(self, client, fake_db):
        fake_db.queue(0, [])
        resp = client.get("/camara/deputados")
        assert resp.status_code == 200
        assert resp.json()["items"] == []

    def test_get_deputado(self, client, fake_db):
        fake_db.queue(DEPUTADO)
        resp = client.get("/camara/deputados/204379")
        assert resp.status_code == 200
        assert resp.json()["id"] == 204379

    def test_get_deputado_not_found(self, client, fake_db):
        fake_db.queue([])
        resp = client.get("/camara/deputados/999999")
        assert resp.status_code == 404

    def test_list_deputado_votos(self, client, fake_db):
        # 1st call: check deputy exists, 2nd: count, 3rd: rows
        fake_db.queue([DEPUTADO], 2, [VOTO_DEPUTADO, VOTO_DEPUTADO])
        resp = client.get("/camara/deputados/204379/votos")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 2
        assert data["items"][0]["tipo_voto"] == "Sim"

    def test_list_deputado_votos_not_found(self, client, fake_db):
        fake_db.queue([])
        resp = client.get("/camara/deputados/999999/votos")
        assert resp.status_code == 404


class TestCamaraVotacoes:

    def test_list_votacoes(self, client, fake_db):
        fake_db.queue(1, [VOTACAO_CAMARA])
        resp = client.get("/camara/votacoes")
        assert resp.status_code == 200
        assert resp.json()["items"][0]["id"] == "2595984-34"

    def test_list_votacoes_date_filter(self, client, fake_db):
        fake_db.queue(1, [VOTACAO_CAMARA])
        resp = client.get("/camara/votacoes?data_inicio=2026-03-01&data_fim=2026-03-31")
        assert resp.status_code == 200


class TestCamaraProposicoes:

    def test_list_proposicoes(self, client, fake_db):
        fake_db.queue(1, [PROPOSICAO])
        resp = client.get("/camara/proposicoes")
        assert resp.status_code == 200
        assert resp.json()["items"][0]["sigla_tipo"] == "PL"

    def test_list_proposicoes_filter(self, client, fake_db):
        fake_db.queue(1, [PROPOSICAO])
        resp = client.get("/camara/proposicoes?sigla_tipo=PL&ano=2026")
        assert resp.status_code == 200


# ------------------------------------------------------------------
# Senado
# ------------------------------------------------------------------

class TestSenadoSenadores:

    def test_list_senadores(self, client, fake_db):
        fake_db.queue(1, [SENADOR])
        resp = client.get("/senado/senadores")
        assert resp.status_code == 200
        assert resp.json()["items"][0]["nome"] == "Alan Rick"

    def test_list_senadores_filter_partido(self, client, fake_db):
        fake_db.queue(1, [SENADOR])
        resp = client.get("/senado/senadores?partido=REPUBLICANOS")
        assert resp.status_code == 200

    def test_list_senadores_filter_uf(self, client, fake_db):
        fake_db.queue(1, [SENADOR])
        resp = client.get("/senado/senadores?uf=AC")
        assert resp.status_code == 200

    def test_get_senador(self, client, fake_db):
        fake_db.queue(SENADOR)
        resp = client.get("/senado/senadores/5672")
        assert resp.status_code == 200
        assert resp.json()["codigo_parlamentar"] == 5672

    def test_get_senador_not_found(self, client, fake_db):
        fake_db.queue([])
        resp = client.get("/senado/senadores/999999")
        assert resp.status_code == 404

    def test_list_senador_votos(self, client, fake_db):
        fake_db.queue([SENADOR], 3, [VOTO_SENADOR, VOTO_SENADOR, VOTO_SENADOR])
        resp = client.get("/senado/senadores/5672/votos")
        assert resp.status_code == 200
        assert resp.json()["total"] == 3

    def test_list_senador_votos_not_found(self, client, fake_db):
        fake_db.queue([])
        resp = client.get("/senado/senadores/999999/votos")
        assert resp.status_code == 404


class TestSenadoVotacoes:

    def test_list_votacoes(self, client, fake_db):
        fake_db.queue(1, [SESSAO_SENADO])
        resp = client.get("/senado/votacoes")
        assert resp.status_code == 200
        assert resp.json()["items"][0]["codigo_sessao_votacao"] == 7051

    def test_list_votacoes_date_filter(self, client, fake_db):
        fake_db.queue(1, [SESSAO_SENADO])
        resp = client.get("/senado/votacoes?data_inicio=2026-03-01")
        assert resp.status_code == 200


# ------------------------------------------------------------------
# TSE
# ------------------------------------------------------------------

class TestTseCandidatos:

    def test_list_candidatos(self, client, fake_db):
        fake_db.queue(1, [CANDIDATO])
        resp = client.get("/tse/candidatos")
        assert resp.status_code == 200
        assert resp.json()["items"][0]["nome_candidato"] == "Fulano da Silva"

    def test_filter_by_year(self, client, fake_db):
        fake_db.queue(1, [CANDIDATO])
        resp = client.get("/tse/candidatos?ano=2022")
        assert resp.status_code == 200

    def test_filter_by_cargo(self, client, fake_db):
        fake_db.queue(1, [CANDIDATO])
        resp = client.get("/tse/candidatos?cargo=DEPUTADO+FEDERAL")
        assert resp.status_code == 200

    def test_filter_by_uf_and_partido(self, client, fake_db):
        fake_db.queue(1, [CANDIDATO])
        resp = client.get("/tse/candidatos?uf=SP&partido=PT")
        assert resp.status_code == 200

    def test_filter_by_situacao(self, client, fake_db):
        fake_db.queue(1, [CANDIDATO])
        resp = client.get("/tse/candidatos?situacao=ELEITO")
        assert resp.status_code == 200

    def test_search_by_name(self, client, fake_db):
        fake_db.queue(1, [CANDIDATO])
        resp = client.get("/tse/candidatos?nome=fulano")
        assert resp.status_code == 200

    def test_empty_results(self, client, fake_db):
        fake_db.queue(0, [])
        resp = client.get("/tse/candidatos?ano=2030")
        assert resp.status_code == 200
        assert resp.json()["items"] == []


# ------------------------------------------------------------------
# CGU
# ------------------------------------------------------------------

class TestCguContratos:

    def test_list_contratos(self, client, fake_db):
        fake_db.queue(1, [CONTRATO])
        resp = client.get("/cgu/contratos")
        assert resp.status_code == 200
        assert resp.json()["items"][0]["fornecedor"] == "Empresa ABC"

    def test_filter_by_orgao(self, client, fake_db):
        fake_db.queue(1, [CONTRATO])
        resp = client.get("/cgu/contratos?orgao=saude")
        assert resp.status_code == 200

    def test_filter_by_fornecedor(self, client, fake_db):
        fake_db.queue(1, [CONTRATO])
        resp = client.get("/cgu/contratos?fornecedor=empresa")
        assert resp.status_code == 200


class TestCguDespesas:

    def test_list_despesas(self, client, fake_db):
        fake_db.queue(1, [DESPESA])
        resp = client.get("/cgu/despesas")
        assert resp.status_code == 200
        assert resp.json()["items"][0]["orgao"] == "Ministerio da Educacao"

    def test_filter_by_ano(self, client, fake_db):
        fake_db.queue(1, [DESPESA])
        resp = client.get("/cgu/despesas?ano=2025")
        assert resp.status_code == 200

    def test_filter_by_funcao(self, client, fake_db):
        fake_db.queue(1, [DESPESA])
        resp = client.get("/cgu/despesas?funcao=educacao")
        assert resp.status_code == 200


class TestCguEmendas:

    def test_list_emendas(self, client, fake_db):
        fake_db.queue(1, [EMENDA])
        resp = client.get("/cgu/emendas")
        assert resp.status_code == 200
        assert resp.json()["items"][0]["codigo_emenda"] == "EM001"

    def test_filter_by_ano(self, client, fake_db):
        fake_db.queue(1, [EMENDA])
        resp = client.get("/cgu/emendas?ano=2025")
        assert resp.status_code == 200

    def test_filter_by_autor(self, client, fake_db):
        fake_db.queue(1, [EMENDA])
        resp = client.get("/cgu/emendas?autor=fulano")
        assert resp.status_code == 200


# ------------------------------------------------------------------
# Pagination
# ------------------------------------------------------------------

class TestPagination:

    def test_custom_page_and_per_page(self, client, fake_db):
        fake_db.queue(50, [DEPUTADO] * 10)
        resp = client.get("/camara/deputados?page=2&per_page=10")
        assert resp.status_code == 200
        data = resp.json()
        assert data["page"] == 2
        assert data["per_page"] == 10

    def test_invalid_page(self, client, fake_db):
        resp = client.get("/camara/deputados?page=0")
        assert resp.status_code == 422

    def test_per_page_too_large(self, client, fake_db):
        resp = client.get("/camara/deputados?per_page=200")
        assert resp.status_code == 422

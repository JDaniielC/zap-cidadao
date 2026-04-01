"""Shared fixtures for all tests."""

import pytest
from unittest.mock import MagicMock, patch


# ----------------------------------------------------------------
# Fake DB session that records all executed queries
# ----------------------------------------------------------------

class FakeDBSession:
    """Simulates a SQLAlchemy session for tests without a real database."""

    def __init__(self):
        self.executed = []
        self._fetchall_result = []

    def execute(self, query, params=None):
        self.executed.append({"query": str(query), "params": params})
        result = MagicMock()
        result.fetchall.return_value = self._fetchall_result
        return result

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass

    def set_fetchall(self, rows):
        self._fetchall_result = rows


@pytest.fixture
def fake_db():
    return FakeDBSession()


@pytest.fixture
def patch_session_local(fake_db):
    """Patch SessionLocal to return the fake_db."""
    with patch("src.etl.camara.SessionLocal", return_value=fake_db):
        with patch("src.etl.senado.SessionLocal", return_value=fake_db):
            yield fake_db


# ----------------------------------------------------------------
# Sample API data
# ----------------------------------------------------------------

@pytest.fixture
def sample_deputado():
    return {
        "id": 204379,
        "uri": "https://dadosabertos.camara.leg.br/api/v2/deputados/204379",
        "nome": "Acacio Favacho",
        "siglaPartido": "MDB",
        "uriPartido": "https://dadosabertos.camara.leg.br/api/v2/partidos/36899",
        "siglaUf": "AP",
        "idLegislatura": 57,
        "urlFoto": "https://www.camara.leg.br/internet/deputado/bandep/204379.jpg",
        "email": "dep.acaciofavacho@camara.leg.br",
    }


@pytest.fixture
def sample_deputado_detail():
    return {
        "dados": {
            "id": 204379,
            "nomeCivil": "ACACIO DA SILVA FAVACHO NETO",
            "cpf": "12345678900",
            "sexo": "M",
            "dataNascimento": "1983-09-28",
            "ufNascimento": "AP",
            "municipioNascimento": "Macapa",
            "escolaridade": "Superior",
            "ultimoStatus": {
                "nome": "Acacio Favacho",
                "situacao": "Exercicio",
                "condicaoEleitoral": "Titular",
                "gabinete": {
                    "nome": "379",
                    "predio": "4",
                    "sala": "379",
                    "andar": "3",
                    "telefone": "3215-5379",
                    "email": "dep.acaciofavacho@camara.leg.br",
                },
            },
        }
    }


@pytest.fixture
def sample_votacao():
    return {
        "id": "2595984-34",
        "uri": "https://dadosabertos.camara.leg.br/api/v2/votacoes/2595984-34",
        "data": "2026-03-25",
        "dataHoraRegistro": "2026-03-25T19:30:00",
        "siglaOrgao": "PLEN",
        "descricao": "PL 6.359/2025 - Requerimento de urgencia",
        "aprovacao": 1,
    }


@pytest.fixture
def sample_voto_individual():
    return {
        "tipoVoto": "Sim",
        "dataRegistroVoto": "2026-03-25T19:30:15",
        "deputado_": {
            "id": 204379,
            "uri": "https://dadosabertos.camara.leg.br/api/v2/deputados/204379",
            "nome": "Acacio Favacho",
            "siglaPartido": "MDB",
            "siglaUf": "AP",
            "idLegislatura": 57,
            "urlFoto": "https://www.camara.leg.br/internet/deputado/bandep/204379.jpg",
            "email": "dep.acaciofavacho@camara.leg.br",
        },
    }


@pytest.fixture
def sample_proposicao():
    return {
        "id": 2612345,
        "siglaTipo": "PL",
        "codTipo": 139,
        "numero": 1234,
        "ano": 2026,
        "ementa": "Dispoe sobre a transparencia em dados publicos",
        "dataApresentacao": "2026-03-15T10:00:00",
        "uri": "https://dadosabertos.camara.leg.br/api/v2/proposicoes/2612345",
    }


@pytest.fixture
def sample_senado_votacao():
    """Response from the GET /dadosabertos/votacao Senate endpoint."""
    return [
        {
            "codigoSessaoVotacao": 7051,
            "codigoSessao": 550535,
            "codigoSessaoLegislativa": 14,
            "siglaTipoSessao": "DOR",
            "numeroSessao": 25,
            "dataSessao": "2026-03-24",
            "sequencialSessao": 1,
            "votacaoSecreta": False,
            "descricaoVotacao": "Votacao da PLP 77/2026",
            "resultadoVotacao": "A",
            "codigoMateria": 158293,
            "sigla": "PLP",
            "numero": "77",
            "ano": 2026,
            "identificacao": "PLP 77/2026",
            "ementa": "Altera a Lei Complementar sobre financas publicas",
            "idProcesso": 12345,
            "totalVotosSim": 55,
            "totalVotosNao": 20,
            "totalVotosAbstencao": 2,
            "votos": [
                {
                    "codigoParlamentar": 5672,
                    "nomeParlamentar": "Alan Rick",
                    "sexoParlamentar": "Masculino",
                    "siglaPartidoParlamentar": "REPUBLICANOS",
                    "siglaUFParlamentar": "AC",
                    "siglaVotoParlamentar": "Sim",
                    "descricaoVotoParlamentar": None,
                },
                {
                    "codigoParlamentar": 5982,
                    "nomeParlamentar": "Alessandro Vieira",
                    "sexoParlamentar": "Masculino",
                    "siglaPartidoParlamentar": "MDB",
                    "siglaUFParlamentar": "SE",
                    "siglaVotoParlamentar": "Nao",
                    "descricaoVotoParlamentar": None,
                },
            ],
        }
    ]


SAMPLE_SENADORES_XML = """<?xml version="1.0" encoding="UTF-8"?>
<ListaParlamentarEmExercicio>
  <Metadados>
    <Versao>1</Versao>
  </Metadados>
  <Parlamentares>
    <Parlamentar>
      <IdentificacaoParlamentar>
        <CodigoParlamentar>5672</CodigoParlamentar>
        <NomeParlamentar>Alan Rick</NomeParlamentar>
        <NomeCompletoParlamentar>Alan Rick Miranda de Souza</NomeCompletoParlamentar>
        <SexoParlamentar>Masculino</SexoParlamentar>
        <SiglaPartidoParlamentar>REPUBLICANOS</SiglaPartidoParlamentar>
        <UfParlamentar>AC</UfParlamentar>
        <EmailParlamentar>alan.rick@senado.leg.br</EmailParlamentar>
        <UrlFotoParlamentar>https://www.senado.leg.br/senadores/img/fotos-oficiais/senador5672.jpg</UrlFotoParlamentar>
        <UrlPaginaParlamentar>https://www.senado.leg.br/senadores/senador/5672</UrlPaginaParlamentar>
      </IdentificacaoParlamentar>
    </Parlamentar>
    <Parlamentar>
      <IdentificacaoParlamentar>
        <CodigoParlamentar>5982</CodigoParlamentar>
        <NomeParlamentar>Alessandro Vieira</NomeParlamentar>
        <NomeCompletoParlamentar>Alessandro Vieira dos Santos</NomeCompletoParlamentar>
        <SexoParlamentar>Masculino</SexoParlamentar>
        <SiglaPartidoParlamentar>MDB</SiglaPartidoParlamentar>
        <UfParlamentar>SE</UfParlamentar>
        <EmailParlamentar>alessandro.vieira@senado.leg.br</EmailParlamentar>
        <UrlFotoParlamentar>https://www.senado.leg.br/senadores/img/fotos-oficiais/senador5982.jpg</UrlFotoParlamentar>
        <UrlPaginaParlamentar>https://www.senado.leg.br/senadores/senador/5982</UrlPaginaParlamentar>
      </IdentificacaoParlamentar>
    </Parlamentar>
  </Parlamentares>
</ListaParlamentarEmExercicio>"""

"""Tests for the Senado Federal ETL."""

import xml.etree.ElementTree as ET
from datetime import date
from unittest.mock import patch, MagicMock

import httpx
import pytest

from src.etl.senado import (
    _fetch_json,
    _fetch_xml,
    _safe_int,
    sync_senadores,
    sync_votacoes,
)
from tests.conftest import SAMPLE_SENADORES_XML


class TestSafeInt:

    def test_none(self):
        assert _safe_int(None) is None

    def test_int(self):
        assert _safe_int(42) == 42

    def test_string_int(self):
        assert _safe_int("7051") == 7051

    def test_string_invalid(self):
        assert _safe_int("abc") is None

    def test_float(self):
        assert _safe_int(3.7) == 3

    def test_empty_string(self):
        assert _safe_int("") is None

    def test_zero(self):
        assert _safe_int(0) == 0

    def test_negative(self):
        assert _safe_int(-5) == -5


class TestFetchHelpers:

    def test_json_success(self):
        with patch("src.etl.senado.httpx.Client") as mock_client:
            mock_resp = MagicMock()
            mock_resp.json.return_value = [{"codigoSessaoVotacao": 7051}]
            mock_resp.raise_for_status.return_value = None
            mock_client.return_value.__enter__ = lambda s: s
            mock_client.return_value.__exit__ = MagicMock(return_value=False)
            mock_client.return_value.get.return_value = mock_resp

            result = _fetch_json("/votacao", {"dataInicio": "2026-03-24"})
            assert result == [{"codigoSessaoVotacao": 7051}]

    def test_xml_success(self):
        with patch("src.etl.senado.httpx.Client") as mock_client:
            mock_resp = MagicMock()
            mock_resp.text = SAMPLE_SENADORES_XML
            mock_resp.raise_for_status.return_value = None
            mock_client.return_value.__enter__ = lambda s: s
            mock_client.return_value.__exit__ = MagicMock(return_value=False)
            mock_client.return_value.get.return_value = mock_resp

            root = _fetch_xml("/senador/lista/atual")
            assert root.tag == "ListaParlamentarEmExercicio"

    def test_json_builds_url(self):
        with patch("src.etl.senado.httpx.Client") as mock_client:
            mock_resp = MagicMock()
            mock_resp.json.return_value = []
            mock_resp.raise_for_status.return_value = None
            mock_client.return_value.__enter__ = lambda s: s
            mock_client.return_value.__exit__ = MagicMock(return_value=False)
            mock_client.return_value.get.return_value = mock_resp

            _fetch_json("/votacao", {"dataInicio": "2026-01-01"})
            call_args = mock_client.return_value.get.call_args
            assert "/votacao" in call_args[0][0]


class TestSyncSenadores:

    def test_parses_xml_correctly(self, patch_session_local):
        root = ET.fromstring(SAMPLE_SENADORES_XML)
        with patch("src.etl.senado._fetch_xml", return_value=root):
            total = sync_senadores()
        assert total == 2

    def test_stores_correct_fields(self, patch_session_local):
        root = ET.fromstring(SAMPLE_SENADORES_XML)
        with patch("src.etl.senado._fetch_xml", return_value=root):
            sync_senadores()
        params = patch_session_local.executed[0]["params"]
        assert params["cod"] == 5672
        assert params["nome"] == "Alan Rick"
        assert params["nome_comp"] == "Alan Rick Miranda de Souza"
        assert params["partido"] == "REPUBLICANOS"
        assert params["uf"] == "AC"

    def test_skips_invalid_code(self, patch_session_local):
        xml = """<?xml version="1.0"?>
        <ListaParlamentarEmExercicio><Parlamentares><Parlamentar>
          <IdentificacaoParlamentar>
            <CodigoParlamentar>0</CodigoParlamentar>
            <NomeParlamentar>Invalido</NomeParlamentar>
          </IdentificacaoParlamentar>
        </Parlamentar></Parlamentares></ListaParlamentarEmExercicio>"""
        with patch("src.etl.senado._fetch_xml", return_value=ET.fromstring(xml)):
            assert sync_senadores() == 0

    def test_skips_missing_identification(self, patch_session_local):
        xml = """<?xml version="1.0"?>
        <ListaParlamentarEmExercicio><Parlamentares><Parlamentar>
          <Mandato><CodigoMandato>123</CodigoMandato></Mandato>
        </Parlamentar></Parlamentares></ListaParlamentarEmExercicio>"""
        with patch("src.etl.senado._fetch_xml", return_value=ET.fromstring(xml)):
            assert sync_senadores() == 0

    def test_empty_xml(self, patch_session_local):
        xml = """<?xml version="1.0"?>
        <ListaParlamentarEmExercicio><Parlamentares></Parlamentares></ListaParlamentarEmExercicio>"""
        with patch("src.etl.senado._fetch_xml", return_value=ET.fromstring(xml)):
            assert sync_senadores() == 0

    def test_handles_missing_optional_fields(self, patch_session_local):
        xml = """<?xml version="1.0"?>
        <ListaParlamentarEmExercicio><Parlamentares><Parlamentar>
          <IdentificacaoParlamentar>
            <CodigoParlamentar>9999</CodigoParlamentar>
            <NomeParlamentar>Teste</NomeParlamentar>
          </IdentificacaoParlamentar>
        </Parlamentar></Parlamentares></ListaParlamentarEmExercicio>"""
        with patch("src.etl.senado._fetch_xml", return_value=ET.fromstring(xml)):
            assert sync_senadores() == 1
        params = patch_session_local.executed[0]["params"]
        assert params["email"] is None
        assert params["foto"] is None


class TestSyncVotacoes:

    def test_list_response(self, patch_session_local, sample_senado_votacao):
        with patch("src.etl.senado._fetch_json", return_value=sample_senado_votacao):
            sessions, votes = sync_votacoes(data_inicio=date(2026, 3, 24), data_fim=date(2026, 3, 25))
        assert sessions == 1
        assert votes == 2

    def test_stores_session_fields(self, patch_session_local, sample_senado_votacao):
        with patch("src.etl.senado._fetch_json", return_value=sample_senado_votacao):
            sync_votacoes(data_inicio=date(2026, 3, 24), data_fim=date(2026, 3, 25))
        params = patch_session_local.executed[0]["params"]
        assert params["csv"] == 7051
        assert params["ds"] == "2026-03-24"
        assert params["res"] == "A"
        assert params["tsim"] == 55

    def test_stores_individual_votes(self, patch_session_local, sample_senado_votacao):
        with patch("src.etl.senado._fetch_json", return_value=sample_senado_votacao):
            sync_votacoes(data_inicio=date(2026, 3, 24), data_fim=date(2026, 3, 25))
        vote_inserts = [c for c in patch_session_local.executed if "senado_votos" in c["query"] and "INSERT" in c["query"]]
        assert len(vote_inserts) == 2
        assert vote_inserts[0]["params"]["voto"] == "Sim"
        assert vote_inserts[1]["params"]["voto"] == "Nao"

    def test_creates_senator_on_the_fly(self, patch_session_local, sample_senado_votacao):
        with patch("src.etl.senado._fetch_json", return_value=sample_senado_votacao):
            sync_votacoes(data_inicio=date(2026, 3, 24), data_fim=date(2026, 3, 25))
        senator_inserts = [c for c in patch_session_local.executed if "senado_senadores" in c["query"] and "INSERT" in c["query"]]
        assert len(senator_inserts) == 2

    def test_empty_response(self, patch_session_local):
        with patch("src.etl.senado._fetch_json", return_value=[]):
            sessions, votes = sync_votacoes(data_inicio=date(2026, 3, 24), data_fim=date(2026, 3, 25))
        assert sessions == 0
        assert votes == 0

    def test_skips_session_without_code(self, patch_session_local):
        with patch("src.etl.senado._fetch_json", return_value=[{"descricaoVotacao": "no code", "votos": []}]):
            sessions, _ = sync_votacoes(data_inicio=date(2026, 3, 24), data_fim=date(2026, 3, 25))
        assert sessions == 0

    def test_skips_vote_without_senator_code(self, patch_session_local):
        data = [{"codigoSessaoVotacao": 9999, "codigoSessao": 1, "dataSessao": "2026-03-24",
                 "descricaoVotacao": "Test", "votos": [{"nomeParlamentar": "No Code", "siglaVotoParlamentar": "Sim"}]}]
        with patch("src.etl.senado._fetch_json", return_value=data):
            _, votes = sync_votacoes(data_inicio=date(2026, 3, 24), data_fim=date(2026, 3, 25))
        assert votes == 0

    def test_default_dates(self, patch_session_local):
        """Without explicit dates, defaults to 2025-01-01 as start."""
        with patch("src.etl.senado._fetch_json", return_value=[]) as mock_fetch:
            sync_votacoes()
        # First call uses the first monthly chunk starting from 2025-01-01
        first_call_params = mock_fetch.call_args_list[0][0][1]
        assert first_call_params["dataInicio"] == "2025-01-01"

    def test_dict_response_format(self, patch_session_local, sample_senado_votacao):
        with patch("src.etl.senado._fetch_json", return_value={"ListaVotacoes": sample_senado_votacao}):
            sessions, votes = sync_votacoes(data_inicio=date(2026, 3, 24), data_fim=date(2026, 3, 25))
        assert sessions == 1
        assert votes == 2

    def test_truncates_sex_field(self, patch_session_local):
        data = [{"codigoSessaoVotacao": 8888, "codigoSessao": 1, "dataSessao": "2026-03-24",
                 "descricaoVotacao": "Test", "votos": [{"codigoParlamentar": 1234, "nomeParlamentar": "Test",
                 "sexoParlamentar": "Masculino", "siglaPartidoParlamentar": "PT",
                 "siglaUFParlamentar": "SP", "siglaVotoParlamentar": "Sim"}]}]
        with patch("src.etl.senado._fetch_json", return_value=data):
            sync_votacoes(data_inicio=date(2026, 3, 24), data_fim=date(2026, 3, 25))
        senator_inserts = [c for c in patch_session_local.executed if "senado_senadores" in c["query"] and "INSERT" in c["query"]]
        assert senator_inserts[0]["params"]["sexo"] == "M"

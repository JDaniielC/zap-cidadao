"""Tests for the Camara dos Deputados ETL."""

from datetime import date
from unittest.mock import patch, MagicMock

import httpx
import pytest

from src.etl.camara import (
    _fetch,
    sync_deputados,
    enrich_deputados,
    sync_votacoes,
    sync_proposicoes,
)


class TestFetch:

    def test_success(self, sample_deputado):
        response_data = {"dados": [sample_deputado], "links": []}
        with patch("src.etl.camara.httpx.Client") as mock_client:
            mock_resp = MagicMock()
            mock_resp.json.return_value = response_data
            mock_resp.raise_for_status.return_value = None
            mock_client.return_value.__enter__ = lambda s: s
            mock_client.return_value.__exit__ = MagicMock(return_value=False)
            mock_client.return_value.get.return_value = mock_resp

            result = _fetch("/deputados", {"itens": 1})
            assert result == response_data

    def test_retries_on_failure(self):
        """Verify _fetch retries after HTTP error (via tenacity)."""
        call_count = 0

        def fake_get(url, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                resp = MagicMock()
                resp.raise_for_status.side_effect = httpx.HTTPStatusError(
                    "504", request=MagicMock(), response=MagicMock(status_code=504)
                )
                return resp
            resp = MagicMock()
            resp.json.return_value = {"dados": []}
            resp.raise_for_status.return_value = None
            return resp

        with patch("src.etl.camara.httpx.Client") as mock_client:
            mock_client.return_value.__enter__ = lambda s: s
            mock_client.return_value.__exit__ = MagicMock(return_value=False)
            mock_client.return_value.get.side_effect = fake_get

            result = _fetch("/deputados")
            assert result == {"dados": []}
            assert call_count == 2

    def test_builds_correct_url(self):
        with patch("src.etl.camara.httpx.Client") as mock_client:
            mock_resp = MagicMock()
            mock_resp.json.return_value = {"dados": []}
            mock_resp.raise_for_status.return_value = None
            mock_client.return_value.__enter__ = lambda s: s
            mock_client.return_value.__exit__ = MagicMock(return_value=False)
            mock_client.return_value.get.return_value = mock_resp

            _fetch("/deputados/12345")
            call_args = mock_client.return_value.get.call_args
            assert "/deputados/12345" in call_args[0][0]


class TestSyncDeputados:

    def _make_api_response(self, deputies, has_next=False):
        links = [{"rel": "self", "href": "..."}]
        if has_next:
            links.append({"rel": "next", "href": "..."})
        return {"dados": deputies, "links": links}

    def test_single_page(self, patch_session_local, sample_deputado):
        resp = self._make_api_response([sample_deputado], has_next=False)
        with patch("src.etl.camara._fetch", return_value=resp):
            total = sync_deputados()
        assert total == 1
        assert len(patch_session_local.executed) >= 2

    def test_multiple_pages(self, patch_session_local, sample_deputado):
        dep2 = {**sample_deputado, "id": 204380, "nome": "Outro Deputado"}
        page1 = self._make_api_response([sample_deputado], has_next=True)
        page2 = self._make_api_response([dep2], has_next=False)
        with patch("src.etl.camara._fetch", side_effect=[page1, page2]):
            total = sync_deputados()
        assert total == 2

    def test_empty_response(self, patch_session_local):
        resp = self._make_api_response([], has_next=False)
        with patch("src.etl.camara._fetch", return_value=resp):
            total = sync_deputados()
        assert total == 0

    def test_stores_correct_fields(self, patch_session_local, sample_deputado):
        resp = self._make_api_response([sample_deputado], has_next=False)
        with patch("src.etl.camara._fetch", return_value=resp):
            sync_deputados()
        params = patch_session_local.executed[0]["params"]
        assert params["id"] == 204379
        assert params["nome"] == "Acacio Favacho"
        assert params["partido"] == "MDB"
        assert params["uf"] == "AP"

    def test_handles_missing_optional_fields(self, patch_session_local):
        dep_minimal = {"id": 999, "nome": "Teste"}
        resp = self._make_api_response([dep_minimal], has_next=False)
        with patch("src.etl.camara._fetch", return_value=resp):
            total = sync_deputados()
        assert total == 1
        params = patch_session_local.executed[0]["params"]
        assert params["partido"] is None
        assert params["uf"] is None


class TestEnrichDeputados:

    def test_updates_profile(self, patch_session_local, sample_deputado_detail):
        db = patch_session_local
        db.set_fetchall([(204379,)])
        with patch("src.etl.camara._fetch", return_value=sample_deputado_detail):
            enriched = enrich_deputados()
        assert enriched == 1
        update_calls = [c for c in db.executed if "UPDATE" in c["query"]]
        assert len(update_calls) == 1
        params = update_calls[0]["params"]
        assert params["nome_civil"] == "ACACIO DA SILVA FAVACHO NETO"
        assert params["sexo"] == "M"
        assert params["nasc"] == "1983-09-28"
        assert params["sit"] == "Exercicio"
        assert params["sala"] == "379"

    def test_no_pending(self, patch_session_local):
        patch_session_local.set_fetchall([])
        assert enrich_deputados() == 0

    def test_handles_api_error(self, patch_session_local):
        patch_session_local.set_fetchall([(204379,), (204380,)])

        def side_effect(path):
            if "204379" in path:
                raise httpx.HTTPStatusError("500", request=MagicMock(), response=MagicMock())
            return {
                "dados": {
                    "nomeCivil": "Outro", "sexo": "F", "dataNascimento": "1990-01-01",
                    "escolaridade": "Medio", "municipioNascimento": "SP", "ufNascimento": "SP",
                    "ultimoStatus": {
                        "situacao": "Exercicio", "condicaoEleitoral": "Titular",
                        "gabinete": {"sala": "1", "predio": "2", "telefone": "3"},
                    },
                }
            }

        with patch("src.etl.camara._fetch", side_effect=side_effect):
            enriched = enrich_deputados()
        assert enriched == 1


class TestSyncVotacoes:

    def _make_response(self, votes, has_next=False):
        links = [{"rel": "self", "href": "..."}]
        if has_next:
            links.append({"rel": "next", "href": "..."})
        return {"dados": votes, "links": links}

    def test_with_individual_votes(self, patch_session_local, sample_votacao, sample_voto_individual):
        vot_resp = self._make_response([sample_votacao], has_next=False)
        votes_resp = {"dados": [sample_voto_individual]}
        with patch("src.etl.camara._fetch", side_effect=[vot_resp, votes_resp]):
            total = sync_votacoes(data_inicio=date(2026, 3, 25), data_fim=date(2026, 3, 26))
        assert total == 1

    def test_without_individual_votes(self, patch_session_local, sample_votacao):
        vot_resp = self._make_response([sample_votacao], has_next=False)
        votes_resp = {"dados": []}
        with patch("src.etl.camara._fetch", side_effect=[vot_resp, votes_resp]):
            total = sync_votacoes(data_inicio=date(2026, 3, 25), data_fim=date(2026, 3, 26))
        assert total == 1

    def test_individual_votes_endpoint_fails(self, patch_session_local, sample_votacao):
        """Vote is still saved even if the individual votes endpoint fails."""
        vot_resp = self._make_response([sample_votacao], has_next=False)
        call_count = 0

        def side_effect(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return vot_resp
            raise httpx.HTTPStatusError("404", request=MagicMock(), response=MagicMock())

        with patch("src.etl.camara._fetch", side_effect=side_effect):
            total = sync_votacoes(data_inicio=date(2026, 3, 25), data_fim=date(2026, 3, 26))
        assert total == 1

    def test_stores_correct_fields(self, patch_session_local, sample_votacao):
        vot_resp = self._make_response([sample_votacao], has_next=False)
        votes_resp = {"dados": []}
        with patch("src.etl.camara._fetch", side_effect=[vot_resp, votes_resp]):
            sync_votacoes(data_inicio=date(2026, 3, 25), data_fim=date(2026, 3, 26))
        params = patch_session_local.executed[0]["params"]
        assert params["id"] == "2595984-34"
        assert params["data"] == "2026-03-25"
        assert params["orgao"] == "PLEN"
        assert params["aprov"] == 1

    def test_default_dates(self, patch_session_local):
        """Without explicit dates, defaults to 2025-01-01 as start."""
        empty_resp = self._make_response([], has_next=False)
        with patch("src.etl.camara._fetch", return_value=empty_resp) as mock_fetch:
            sync_votacoes()
        # First call uses the first monthly chunk starting from 2025-01-01
        first_call_params = mock_fetch.call_args_list[0][0][1]
        assert first_call_params["dataInicio"] == "2025-01-01"


class TestSyncProposicoes:

    def _make_response(self, props, has_next=False):
        links = [{"rel": "self", "href": "..."}]
        if has_next:
            links.append({"rel": "next", "href": "..."})
        return {"dados": props, "links": links}

    def test_sync(self, patch_session_local, sample_proposicao):
        resp = self._make_response([sample_proposicao], has_next=False)
        with patch("src.etl.camara._fetch", return_value=resp):
            total = sync_proposicoes(sigla_tipo="PL", ano=2026)
        assert total == 1

    def test_filters_invalid_year(self, patch_session_local):
        prop = {"id": 999, "siglaTipo": "PAR", "numero": 1, "ano": 0, "ementa": "Test", "dataApresentacao": None, "uri": None}
        resp = self._make_response([prop], has_next=False)
        with patch("src.etl.camara._fetch", return_value=resp):
            sync_proposicoes(sigla_tipo="PAR", ano=2026)
        assert patch_session_local.executed[0]["params"]["ano"] is None

    def test_stores_fields(self, patch_session_local, sample_proposicao):
        resp = self._make_response([sample_proposicao], has_next=False)
        with patch("src.etl.camara._fetch", return_value=resp):
            sync_proposicoes(sigla_tipo="PL", ano=2026)
        params = patch_session_local.executed[0]["params"]
        assert params["id"] == 2612345
        assert params["tipo"] == "PL"
        assert params["num"] == 1234
        assert params["ano"] == 2026

    def test_default_year(self, patch_session_local):
        empty_resp = self._make_response([], has_next=False)
        with patch("src.etl.camara._fetch", return_value=empty_resp) as mock_fetch:
            sync_proposicoes(sigla_tipo="PL")
        call_params = mock_fetch.call_args[0][1]
        assert call_params["ano"] == date.today().year

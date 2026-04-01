"""Tests for the CGU (Portal da Transparencia) ETL."""

from unittest.mock import patch, MagicMock

import pytest
import tenacity

from src.etl.cgu import (
    _fetch,
    _fetch_all_pages,
    _nested_get,
    _safe_decimal,
    _parse_date,
    sync_contratos,
    sync_despesas,
    sync_emendas,
    sync_cgu,
)


class TestNestedGet:

    def test_exists(self):
        assert _nested_get({"a": {"b": "value"}}, "a", "b") == "value"

    def test_missing_key1(self):
        assert _nested_get({}, "a", "b") is None

    def test_missing_key2(self):
        assert _nested_get({"a": {"c": 1}}, "a", "b") is None

    def test_not_dict(self):
        assert _nested_get({"a": "string"}, "a", "b") is None


class TestSafeDecimal:

    def test_float(self):
        assert _safe_decimal(1234.56) == 1234.56

    def test_int(self):
        assert _safe_decimal(100) == 100.0

    def test_plain_string(self):
        assert _safe_decimal("99999") == 99999.0

    def test_brazilian_format(self):
        """CGU returns values like '1.000.000,00' (Brazilian format)."""
        assert _safe_decimal("1.000.000,00") == 1000000.00

    def test_brazilian_small(self):
        assert _safe_decimal("500,50") == 500.50

    def test_none(self):
        assert _safe_decimal(None) is None

    def test_invalid(self):
        assert _safe_decimal("abc") is None

    def test_zero(self):
        assert _safe_decimal(0) == 0.0


class TestParseDate:

    def test_iso_format(self):
        assert _parse_date("2026-03-15") == "2026-03-15"

    def test_brazilian_format(self):
        assert _parse_date("15/03/2026") == "2026-03-15"

    def test_none(self):
        assert _parse_date(None) is None

    def test_empty(self):
        assert _parse_date("") is None

    def test_invalid(self):
        assert _parse_date("abc") is None


class TestFetch:

    def test_raises_without_token(self):
        with patch("src.etl.cgu.settings") as mock_settings:
            mock_settings.cgu_api_token = ""
            with pytest.raises(tenacity.RetryError):
                _fetch("/contratos")

    def test_sends_auth_header(self):
        with patch("src.etl.cgu.settings") as mock_settings, \
             patch("src.etl.cgu.httpx.Client") as mock_client:
            mock_settings.cgu_api_token = "test_token_123"
            mock_resp = MagicMock()
            mock_resp.json.return_value = []
            mock_resp.raise_for_status.return_value = None
            mock_client.return_value.__enter__ = lambda s: s
            mock_client.return_value.__exit__ = MagicMock(return_value=False)
            mock_client.return_value.get.return_value = mock_resp

            _fetch("/contratos")
            headers = mock_client.return_value.get.call_args[1]["headers"]
            assert headers["chave-api-dados"] == "test_token_123"


class TestFetchAllPages:

    def test_single_page(self):
        data = [{"id": 1}, {"id": 2}]
        with patch("src.etl.cgu._fetch", return_value=data) as mock_fetch:
            result = _fetch_all_pages("/contratos", {"ano": 2026})
        assert len(result) == 2
        assert mock_fetch.call_args[0][1]["pagina"] == 1

    def test_multiple_pages(self):
        page1 = [{"id": i} for i in range(100)]
        page2 = [{"id": i} for i in range(100, 150)]
        with patch("src.etl.cgu._fetch", side_effect=[page1, page2]), \
             patch("src.etl.cgu.time.sleep"):
            result = _fetch_all_pages("/contratos", {})
        assert len(result) == 150

    def test_empty_response(self):
        with patch("src.etl.cgu._fetch", return_value=[]):
            assert _fetch_all_pages("/contratos", {}) == []


class TestSyncContratos:

    def _make_contract(self, id_val=123):
        return {
            "id": id_val, "numero": "001/2026",
            "objeto": "Equipment supply", "situacaoContrato": "Vigente",
            "valorInicialCompra": 100000.00, "valorFinalCompra": 120000.00,
            "dataInicioVigencia": "01/01/2026", "dataFimVigencia": "31/12/2026",
            "fornecedor": {"id": 1, "nome": "Empresa ABC", "cnpjFormatado": "12.345.678/0001-90"},
            "unidadeGestora": {
                "codigo": "123456", "nome": "UG Test",
                "orgaoVinculado": {"codigo": "36000", "nome": "Ministerio da Saude"},
                "orgaoMaximo": {"codigo": "36000", "nome": "Ministerio da Saude"},
            },
        }

    def test_stores_correct_fields(self):
        contract = self._make_contract(999)
        with patch("src.etl.cgu._fetch_all_pages", return_value=[contract]), \
             patch("src.etl.cgu.ORGAOS_SUPERIORES", {"36000": "Ministerio da Saude"}), \
             patch("src.etl.cgu.SessionLocal") as mock_cls, \
             patch("src.etl.cgu.time.sleep"):
            mock_db = MagicMock()
            mock_cls.return_value = mock_db
            total = sync_contratos(year=2026)
        assert total == 1
        params = mock_db.execute.call_args_list[0][0][1]
        assert params["id"] == "999"
        assert params["orgao"] == "Ministerio da Saude"
        assert params["fornecedor"] == "Empresa ABC"

    def test_skips_without_id(self):
        with patch("src.etl.cgu._fetch_all_pages", return_value=[{"objeto": "No ID"}]), \
             patch("src.etl.cgu.ORGAOS_SUPERIORES", {"20000": "PR"}), \
             patch("src.etl.cgu.SessionLocal") as mock_cls, \
             patch("src.etl.cgu.time.sleep"):
            mock_cls.return_value = MagicMock()
            assert sync_contratos(year=2026) == 0

    def test_iterates_agencies(self):
        with patch("src.etl.cgu._fetch_all_pages", return_value=[]) as mock_fetch, \
             patch("src.etl.cgu.SessionLocal") as mock_cls, \
             patch("src.etl.cgu.time.sleep"):
            mock_cls.return_value = MagicMock()
            sync_contratos(year=2026)
        from src.etl.cgu import ORGAOS_SUPERIORES
        assert mock_fetch.call_count == len(ORGAOS_SUPERIORES)


class TestSyncDespesas:

    def _make_expense(self):
        return {
            "ano": 2020, "orgao": "Ministerio da Saude", "codigoOrgao": "36000",
            "orgaoSuperior": "Ministerio da Saude", "codigoOrgaoSuperior": "36000",
            "empenhado": "5.000.000,00", "liquidado": "4.500.000,00", "pago": "4.000.000,00",
        }

    def test_iterates_agencies_single_year(self):
        """When a specific year is passed (not current), iterates only that year."""
        with patch("src.etl.cgu._fetch_all_pages", return_value=[]) as mock_fetch, \
             patch("src.etl.cgu.SessionLocal") as mock_cls, \
             patch("src.etl.cgu.time.sleep"):
            mock_cls.return_value = MagicMock()
            sync_despesas(year=2020)
        from src.etl.cgu import ORGAOS_SUPERIORES
        assert mock_fetch.call_count == len(ORGAOS_SUPERIORES)

    def test_stores_expense(self):
        expense = self._make_expense()
        with patch("src.etl.cgu._fetch_all_pages", return_value=[expense]), \
             patch("src.etl.cgu.ORGAOS_SUPERIORES", {"36000": "Ministerio da Saude"}), \
             patch("src.etl.cgu.SessionLocal") as mock_cls, \
             patch("src.etl.cgu.time.sleep"):
            mock_db = MagicMock()
            mock_cls.return_value = mock_db
            total = sync_despesas(year=2020)
        assert total == 1
        params = mock_db.execute.call_args_list[0][0][1]
        assert params["orgao"] == "Ministerio da Saude"
        assert params["empenhado"] == 5000000.00


class TestSyncEmendas:

    def _make_amendment(self):
        return {
            "codigoEmenda": "EM001", "ano": 2026, "tipoEmenda": "Individual",
            "autor": "Deputado X", "nomeAutor": "Fulano de Tal", "numeroEmenda": "12345",
            "localidadeDoGasto": "Sao Paulo - SP", "funcao": "Saude", "subfuncao": "Atencao Basica",
            "valorEmpenhado": "1.000.000,00", "valorLiquidado": "800.000,00", "valorPago": "500.000,00",
        }

    def test_success(self):
        """When a specific year is passed (not current), fetches only that year."""
        with patch("src.etl.cgu._fetch_all_pages", return_value=[self._make_amendment()]), \
             patch("src.etl.cgu.SessionLocal") as mock_cls:
            mock_cls.return_value = MagicMock()
            assert sync_emendas(year=2020) == 1

    def test_skips_without_code(self):
        with patch("src.etl.cgu._fetch_all_pages", return_value=[{"ano": 2020}]), \
             patch("src.etl.cgu.SessionLocal") as mock_cls:
            mock_cls.return_value = MagicMock()
            assert sync_emendas(year=2020) == 0


class TestSyncCgu:

    def test_calls_all(self):
        with patch("src.etl.cgu.sync_contratos", return_value=10) as mc, \
             patch("src.etl.cgu.sync_despesas", return_value=50) as md, \
             patch("src.etl.cgu.sync_emendas", return_value=20) as me:
            contracts, expenditures = sync_cgu(year=2026)
        assert contracts == 10
        assert expenditures == 50
        mc.assert_called_once_with(2026)
        md.assert_called_once_with(2026)
        me.assert_called_once_with(2026)

    def test_default_year(self):
        with patch("src.etl.cgu.sync_contratos", return_value=0) as mc, \
             patch("src.etl.cgu.sync_despesas", return_value=0), \
             patch("src.etl.cgu.sync_emendas", return_value=0):
            sync_cgu()
        from datetime import date
        mc.assert_called_once_with(date.today().year)

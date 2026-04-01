"""Tests for the CLI ETL script."""

import sys
from unittest.mock import patch, call

import pytest

from scripts.run_etl import main, run_camara_full, run_senado_full, run_daily


class TestMainCLI:

    def test_all_flag(self):
        with patch("scripts.run_etl.run_camara_full") as mock_camara, \
             patch("scripts.run_etl.run_senado_full") as mock_senado, \
             patch("scripts.run_etl.run_tse") as mock_tse, \
             patch("scripts.run_etl.run_cgu") as mock_cgu:
            with patch("sys.argv", ["run_etl", "--all"]):
                main()
            mock_camara.assert_called_once()
            mock_senado.assert_called_once()
            mock_tse.assert_called_once_with(2022)
            mock_cgu.assert_called_once()

    def test_all_flag_skips_cgu_without_token(self):
        """--all continues even if CGU fails due to missing token."""
        with patch("scripts.run_etl.run_camara_full"), \
             patch("scripts.run_etl.run_senado_full"), \
             patch("scripts.run_etl.run_tse"), \
             patch("scripts.run_etl.run_cgu", side_effect=RuntimeError("no token")):
            with patch("sys.argv", ["run_etl", "--all"]):
                main()

    def test_daily_flag(self):
        with patch("scripts.run_etl.run_daily") as mock_daily:
            with patch("sys.argv", ["run_etl", "--daily"]):
                main()
            mock_daily.assert_called_once()

    def test_camara_flag(self):
        with patch("scripts.run_etl.run_camara_full") as mock_camara:
            with patch("sys.argv", ["run_etl", "--camara"]):
                main()
            mock_camara.assert_called_once()

    def test_senado_flag(self):
        with patch("scripts.run_etl.run_senado_full") as mock_senado:
            with patch("sys.argv", ["run_etl", "--senado"]):
                main()
            mock_senado.assert_called_once()

    def test_tse_flag(self):
        with patch("scripts.run_etl.run_tse") as mock_tse:
            with patch("sys.argv", ["run_etl", "--tse"]):
                main()
            mock_tse.assert_called_once_with(2022)

    def test_tse_flag_with_custom_year(self):
        with patch("scripts.run_etl.run_tse") as mock_tse:
            with patch("sys.argv", ["run_etl", "--tse", "--ano", "2018"]):
                main()
            mock_tse.assert_called_once_with(2018)

    def test_cgu_flag(self):
        with patch("scripts.run_etl.run_cgu") as mock_cgu:
            with patch("sys.argv", ["run_etl", "--cgu"]):
                main()
            mock_cgu.assert_called_once()

    def test_no_flag_exits(self):
        with patch("sys.argv", ["run_etl"]):
            with pytest.raises(SystemExit) as exc_info:
                main()
            assert exc_info.value.code == 1


class TestRunCamaraFull:

    def test_calls_all_sync_functions(self):
        with patch("src.etl.camara.sync_deputados", return_value=513), \
             patch("src.etl.camara.enrich_deputados", return_value=500), \
             patch("src.etl.camara.sync_votacoes", return_value=100), \
             patch("src.etl.camara.sync_proposicoes", return_value=50) as mock_props:
            run_camara_full()
            assert mock_props.call_count == 6

    def test_proposition_types_and_years(self):
        with patch("src.etl.camara.sync_deputados", return_value=0), \
             patch("src.etl.camara.enrich_deputados", return_value=0), \
             patch("src.etl.camara.sync_votacoes", return_value=0), \
             patch("src.etl.camara.sync_proposicoes", return_value=0) as mock_props:
            run_camara_full()
            expected = [
                call(sigla_tipo="PL", ano=2025), call(sigla_tipo="PL", ano=2026),
                call(sigla_tipo="PEC", ano=2025), call(sigla_tipo="PEC", ano=2026),
                call(sigla_tipo="MP", ano=2025), call(sigla_tipo="MP", ano=2026),
            ]
            mock_props.assert_has_calls(expected, any_order=True)


class TestRunSenadoFull:

    def test_calls_all_sync_functions(self):
        with patch("src.etl.senado.sync_senadores", return_value=81), \
             patch("src.etl.senado.sync_votacoes", return_value=(50, 4050)):
            run_senado_full()


class TestRunDaily:

    def test_calls_all_sources(self):
        with patch("src.etl.camara.sync_deputados", return_value=513), \
             patch("src.etl.camara.sync_votacoes", return_value=5) as mock_cv, \
             patch("src.etl.senado.sync_senadores", return_value=81), \
             patch("src.etl.senado.sync_votacoes", return_value=(1, 81)) as mock_sv:
            run_daily()
            assert mock_cv.call_args.kwargs.get("data_inicio") or len(mock_cv.call_args.args) > 0
            assert mock_sv.call_args.kwargs.get("data_inicio") or len(mock_sv.call_args.args) > 0

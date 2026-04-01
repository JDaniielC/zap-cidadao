"""Tests for configuration and database module."""

from unittest.mock import patch, MagicMock

import pytest


class TestSettings:

    def test_default_values(self):
        from src.config import Settings
        with patch.dict("os.environ", {"CGU_API_TOKEN": ""}, clear=False):
            s = Settings()
            assert "cidadao" in s.database_url
            assert "localhost" in s.redis_url
            assert s.camara_items_per_page == 100
            assert "dadosabertos.camara.leg.br" in s.camara_base_url
            assert "legis.senado.leg.br" in s.senado_base_url
            assert "dadosabertos.tse.jus.br" in s.tse_ckan_url

    def test_env_override(self):
        from src.config import Settings
        with patch.dict("os.environ", {"DATABASE_URL": "postgresql://test:test@db/test"}):
            s = Settings()
            assert s.database_url == "postgresql://test:test@db/test"

    def test_camara_base_url_format(self):
        from src.config import Settings
        s = Settings()
        assert s.camara_base_url.startswith("https://")
        assert s.camara_base_url.endswith("/v2")

    def test_senado_base_url_format(self):
        from src.config import Settings
        s = Settings()
        assert s.senado_base_url.startswith("https://")
        assert "dadosabertos" in s.senado_base_url


class TestGetDb:

    def test_yields_and_closes(self):
        from src.db import get_db
        with patch("src.db.SessionLocal") as mock_session_cls:
            mock_session = MagicMock()
            mock_session_cls.return_value = mock_session
            gen = get_db()
            db = next(gen)
            assert db == mock_session
            try:
                next(gen)
            except StopIteration:
                pass
            mock_session.close.assert_called_once()

    def test_closes_on_exception(self):
        from src.db import get_db
        with patch("src.db.SessionLocal") as mock_session_cls:
            mock_session = MagicMock()
            mock_session_cls.return_value = mock_session
            gen = get_db()
            next(gen)
            try:
                gen.throw(ValueError("test error"))
            except ValueError:
                pass
            mock_session.close.assert_called_once()

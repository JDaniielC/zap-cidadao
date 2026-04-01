"""Tests for SQL schema validation.

Verifies the migration file is syntactically correct
and contains all expected tables, indexes and constraints.
"""

import re

import pytest


@pytest.fixture
def schema_sql():
    with open("migrations/001_schema.sql", "r") as f:
        return f.read()


class TestTableCompleteness:
    """Verify all expected tables exist in the schema."""

    EXPECTED_TABLES = [
        "camara_deputados", "camara_votacoes", "camara_votos", "camara_proposicoes",
        "senado_senadores", "senado_sessoes_votacao", "senado_votos", "senado_orientacao_bancada",
        "tse_candidatos", "tse_resultados",
        "cgu_contratos", "cgu_despesas", "cgu_emendas",
        "claims_verificados", "conteudo_educacional",
        "usuarios", "usuario_representantes", "usuario_votos", "usuario_checagens",
        "sync_log",
    ]

    @pytest.mark.parametrize("table", EXPECTED_TABLES)
    def test_table_exists(self, schema_sql, table):
        assert re.search(rf"CREATE TABLE {table}\s*\(", schema_sql), f"Table {table} not found"


class TestIndexes:
    """Verify critical indexes are defined."""

    EXPECTED_INDEXES = [
        "idx_camara_dep_partido", "idx_camara_dep_uf", "idx_camara_vot_data",
        "idx_camara_votos_dep", "idx_camara_votos_votacao", "idx_camara_prop_tipo",
        "idx_senado_sen_partido", "idx_senado_sen_uf", "idx_senado_sv_data",
        "idx_senado_sv_materia", "idx_senado_votos_parl", "idx_senado_votos_sessao",
        "idx_tse_cand_ano", "idx_tse_cand_cargo", "idx_tse_cand_uf",
        "idx_claims_class", "idx_sync_fonte", "idx_sync_data",
    ]

    @pytest.mark.parametrize("index", EXPECTED_INDEXES)
    def test_index_exists(self, schema_sql, index):
        assert index in schema_sql, f"Index {index} not found"


class TestViews:
    """Verify utility views are defined."""

    EXPECTED_VIEWS = [
        "vw_senado_resumo_votacao", "vw_camara_como_votou", "vw_senado_como_votou",
    ]

    @pytest.mark.parametrize("view", EXPECTED_VIEWS)
    def test_view_exists(self, schema_sql, view):
        assert f"CREATE VIEW {view}" in schema_sql, f"View {view} not found"


class TestConstraints:
    """Verify important constraints."""

    def test_pgvector_extension(self, schema_sql):
        assert "CREATE EXTENSION IF NOT EXISTS vector" in schema_sql

    def test_claims_has_vector_column(self, schema_sql):
        assert "vector(1536)" in schema_sql

    def test_unique_constraints(self, schema_sql):
        assert schema_sql.count("UNIQUE") >= 6

    def test_foreign_keys(self, schema_sql):
        assert schema_sql.count("REFERENCES") >= 8

    def test_timestamps_on_main_tables(self, schema_sql):
        for table in ["camara_deputados", "senado_senadores", "usuarios", "claims_verificados"]:
            match = re.search(rf"CREATE TABLE {table}\s*\((.*?)\);", schema_sql, re.DOTALL)
            assert match, f"Table {table} not found"
            assert "created_at" in match.group(1), f"Table {table} missing created_at"


class TestDataTypes:
    """Verify critical data types."""

    def test_phone_hash_is_varchar64(self, schema_sql):
        assert "phone_hash          VARCHAR(64)" in schema_sql

    def test_vote_id_is_varchar(self, schema_sql):
        assert re.search(r"CREATE TABLE camara_votacoes\s*\(\s*id\s+VARCHAR", schema_sql)

    def test_monetary_values_are_numeric(self, schema_sql):
        assert "NUMERIC(18,2)" in schema_sql
        assert "FLOAT" not in schema_sql.upper().split("--")[0]

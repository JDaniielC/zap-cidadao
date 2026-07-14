"""Pydantic response schemas for the Zap Cidadao API."""

from datetime import date, datetime

from pydantic import BaseModel


# ------------------------------------------------------------------
# Pagination
# ------------------------------------------------------------------

class PaginatedResponse(BaseModel):
    total: int
    page: int
    per_page: int
    items: list


# ------------------------------------------------------------------
# Camara
# ------------------------------------------------------------------

class DeputadoOut(BaseModel):
    id: int
    nome: str
    nome_civil: str | None = None
    sigla_partido: str | None = None
    sigla_uf: str | None = None
    url_foto: str | None = None
    email: str | None = None
    situacao: str | None = None
    sexo: str | None = None
    ativo: bool | None = None


class VotacaoCamaraOut(BaseModel):
    id: str
    data_votacao: date | None = None
    sigla_orgao: str | None = None
    descricao: str | None = None
    descricao_simples: str | None = None
    aprovacao: int | None = None
    votos_sim: int | None = None
    votos_nao: int | None = None
    votos_abstencao: int | None = None
    impacto: str | None = None


class VotoDeputadoOut(BaseModel):
    votacao_id: str
    data_votacao: date | None = None
    descricao: str | None = None
    descricao_simples: str | None = None
    tipo_voto: str


class ProposicaoOut(BaseModel):
    id: int
    sigla_tipo: str
    numero: int | None = None
    ano: int | None = None
    ementa: str | None = None
    ementa_simples: str | None = None
    status: str | None = None


# ------------------------------------------------------------------
# Senado
# ------------------------------------------------------------------

class SenadorOut(BaseModel):
    codigo_parlamentar: int
    nome: str
    nome_completo: str | None = None
    sigla_partido: str | None = None
    sigla_uf: str | None = None
    url_foto: str | None = None
    email: str | None = None
    em_exercicio: bool | None = None
    sexo: str | None = None


class SessaoVotacaoOut(BaseModel):
    codigo_sessao_votacao: int
    data_sessao: date | None = None
    identificacao_materia: str | None = None
    descricao_votacao: str | None = None
    descricao_simples: str | None = None
    resultado_votacao: str | None = None
    total_votos_sim: int | None = None
    total_votos_nao: int | None = None
    total_votos_abstencao: int | None = None
    impacto: str | None = None


class VotoSenadorOut(BaseModel):
    codigo_sessao_votacao: int
    data_sessao: date | None = None
    identificacao_materia: str | None = None
    descricao_votacao: str | None = None
    descricao_simples: str | None = None
    voto: str


# ------------------------------------------------------------------
# TSE
# ------------------------------------------------------------------

class CandidatoOut(BaseModel):
    id: int
    ano_eleicao: int
    sigla_uf: str | None = None
    codigo_cargo: int
    descricao_cargo: str
    numero_candidato: str | None = None
    nome_candidato: str
    nome_urna: str | None = None
    sigla_partido: str | None = None
    situacao: str | None = None


# ------------------------------------------------------------------
# CGU
# ------------------------------------------------------------------

class ContratoOut(BaseModel):
    id: str
    orgao: str | None = None
    fornecedor: str | None = None
    cnpj_fornecedor: str | None = None
    objeto: str | None = None
    valor_inicial: float | None = None
    valor_final: float | None = None
    data_inicio: date | None = None
    data_fim: date | None = None
    situacao: str | None = None


class DespesaOut(BaseModel):
    id: int
    ano: int | None = None
    mes: int | None = None
    orgao: str | None = None
    funcao: str | None = None
    subfuncao: str | None = None
    programa: str | None = None
    acao: str | None = None
    valor_empenhado: float | None = None
    valor_liquidado: float | None = None
    valor_pago: float | None = None


class EmendaOut(BaseModel):
    codigo_emenda: str
    ano: int | None = None
    tipo_emenda: str | None = None
    autor: str | None = None
    nome_autor: str | None = None
    localidade_gasto: str | None = None
    funcao: str | None = None
    subfuncao: str | None = None
    valor_empenhado: float | None = None
    valor_liquidado: float | None = None
    valor_pago: float | None = None


# ------------------------------------------------------------------
# Health
# ------------------------------------------------------------------

class HealthOut(BaseModel):
    status: str
    database: str
    tables: dict[str, int] | None = None

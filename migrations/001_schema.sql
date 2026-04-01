-- ============================================================
-- CIDADAO - Schema do Banco de Dados
-- MVP: Deputado Federal, Senador, Presidente
-- ============================================================

CREATE EXTENSION IF NOT EXISTS vector;

-- ============================================================
-- 1. CAMARA DOS DEPUTADOS
-- Fonte: api.camara.leg.br/v2
-- ============================================================

CREATE TABLE camara_deputados (
    id                  INTEGER PRIMARY KEY,        -- id da API
    nome                VARCHAR(200) NOT NULL,       -- nome parlamentar
    nome_civil          VARCHAR(300),
    sigla_partido       VARCHAR(30),
    sigla_uf            CHAR(2),
    id_legislatura      INTEGER,
    url_foto            TEXT,
    email               VARCHAR(200),
    situacao            VARCHAR(50),                 -- "Exercicio", "Suplencia", etc.
    condicao_eleitoral  VARCHAR(50),                 -- "Titular", "Suplente"
    gabinete_sala       VARCHAR(20),
    gabinete_predio     VARCHAR(50),
    gabinete_telefone   VARCHAR(50),
    sexo                CHAR(1),
    data_nascimento     DATE,
    escolaridade        VARCHAR(100),
    municipio_nascimento VARCHAR(200),
    uf_nascimento       CHAR(2),
    ativo               BOOLEAN DEFAULT TRUE,
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    updated_at          TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_camara_dep_partido ON camara_deputados(sigla_partido);
CREATE INDEX idx_camara_dep_uf ON camara_deputados(sigla_uf);

CREATE TABLE camara_votacoes (
    id                  VARCHAR(50) PRIMARY KEY,     -- formato "SESSAO-SEQUENCIA"
    data_votacao        DATE NOT NULL,
    data_hora_registro  TIMESTAMPTZ,
    sigla_orgao         VARCHAR(20),                 -- "PLEN", etc.
    descricao           TEXT,
    aprovacao           SMALLINT,                    -- 1=aprovada, 0=rejeitada, null=indeterminado
    -- campos extraidos da descricao (parsing)
    votos_sim           INTEGER,
    votos_nao           INTEGER,
    votos_abstencao     INTEGER,
    -- simplificacao editorial (HITL)
    descricao_simples   TEXT,
    descricao_simples_aprovada BOOLEAN DEFAULT FALSE,
    impacto             VARCHAR(20),                 -- alto/medio/baixo (editorial)
    created_at          TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_camara_vot_data ON camara_votacoes(data_votacao);

CREATE TABLE camara_votos (
    id                  SERIAL PRIMARY KEY,
    votacao_id          VARCHAR(50) NOT NULL REFERENCES camara_votacoes(id),
    deputado_id         INTEGER NOT NULL REFERENCES camara_deputados(id),
    tipo_voto           VARCHAR(30) NOT NULL,        -- "Sim", "Nao", "Abstencao", etc.
    data_registro_voto  TIMESTAMPTZ,
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(votacao_id, deputado_id)
);

CREATE INDEX idx_camara_votos_dep ON camara_votos(deputado_id);
CREATE INDEX idx_camara_votos_votacao ON camara_votos(votacao_id);

CREATE TABLE camara_proposicoes (
    id                  INTEGER PRIMARY KEY,
    sigla_tipo          VARCHAR(20) NOT NULL,         -- "PL", "PEC", "MP", etc.
    numero              INTEGER,
    ano                 INTEGER,
    ementa              TEXT,
    ementa_simples      TEXT,                         -- editorial (HITL)
    data_apresentacao   TIMESTAMPTZ,
    status              VARCHAR(100),
    uri                 TEXT,
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    updated_at          TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_camara_prop_tipo ON camara_proposicoes(sigla_tipo);
CREATE INDEX idx_camara_prop_ano ON camara_proposicoes(ano);


-- ============================================================
-- 2. SENADO FEDERAL
-- Fonte: legis.senado.leg.br/dadosabertos
-- Endpoint principal: GET /dadosabertos/votacao
-- ============================================================

CREATE TABLE senado_senadores (
    codigo_parlamentar  INTEGER PRIMARY KEY,
    nome                VARCHAR(200) NOT NULL,
    nome_completo       VARCHAR(300),
    sexo                CHAR(1),
    sigla_partido       VARCHAR(30),
    sigla_uf            CHAR(2),
    email               VARCHAR(200),
    url_foto            TEXT,
    url_pagina          TEXT,
    em_exercicio        BOOLEAN DEFAULT TRUE,
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    updated_at          TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_senado_sen_partido ON senado_senadores(sigla_partido);
CREATE INDEX idx_senado_sen_uf ON senado_senadores(sigla_uf);

CREATE TABLE senado_sessoes_votacao (
    codigo_sessao_votacao   INTEGER PRIMARY KEY,
    codigo_sessao           INTEGER NOT NULL,
    codigo_sessao_legislativa INTEGER,
    sigla_tipo_sessao       VARCHAR(10),             -- DOR, DEX, etc.
    numero_sessao           INTEGER,
    data_sessao             DATE NOT NULL,
    sequencial_sessao       INTEGER,
    votacao_secreta         BOOLEAN DEFAULT FALSE,
    descricao_votacao       TEXT NOT NULL,
    resultado_votacao       VARCHAR(1),              -- A=Aprovado, R=Rejeitado
    -- materia legislativa
    codigo_materia          INTEGER,
    sigla_materia           VARCHAR(10),             -- PLP, PL, PEC, etc.
    numero_materia          VARCHAR(20),
    ano_materia             INTEGER,
    identificacao_materia   VARCHAR(100),            -- "PLP 77/2026"
    ementa                  TEXT,
    id_processo             INTEGER,
    -- totais
    total_votos_sim         INTEGER,
    total_votos_nao         INTEGER,
    total_votos_abstencao   INTEGER,
    -- simplificacao editorial (HITL)
    descricao_simples       TEXT,
    descricao_simples_aprovada BOOLEAN DEFAULT FALSE,
    impacto                 VARCHAR(20),
    created_at              TIMESTAMPTZ DEFAULT NOW(),
    updated_at              TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_senado_sv_data ON senado_sessoes_votacao(data_sessao);
CREATE INDEX idx_senado_sv_materia ON senado_sessoes_votacao(codigo_materia);

CREATE TABLE senado_votos (
    id                      SERIAL PRIMARY KEY,
    codigo_sessao_votacao   INTEGER NOT NULL REFERENCES senado_sessoes_votacao(codigo_sessao_votacao),
    codigo_parlamentar      INTEGER NOT NULL REFERENCES senado_senadores(codigo_parlamentar),
    voto                    VARCHAR(20) NOT NULL,    -- Sim, Nao, Abstencao, AP, P-NRV
    descricao_voto          VARCHAR(200),
    created_at              TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(codigo_sessao_votacao, codigo_parlamentar)
);

CREATE INDEX idx_senado_votos_parl ON senado_votos(codigo_parlamentar);
CREATE INDEX idx_senado_votos_sessao ON senado_votos(codigo_sessao_votacao);

CREATE TABLE senado_orientacao_bancada (
    id                      SERIAL PRIMARY KEY,
    codigo_sessao_votacao   INTEGER NOT NULL REFERENCES senado_sessoes_votacao(codigo_sessao_votacao),
    partido                 VARCHAR(50) NOT NULL,
    orientacao_voto         VARCHAR(20) NOT NULL,    -- SIM, NAO, LIBERADO, OBSTRUCAO
    created_at              TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(codigo_sessao_votacao, partido)
);


-- ============================================================
-- 3. TSE - DADOS ELEITORAIS
-- Fonte: dadosabertos.tse.jus.br (CSV batch)
-- Cobre todos os 6 cargos
-- ============================================================

CREATE TABLE tse_candidatos (
    id                  SERIAL PRIMARY KEY,
    ano_eleicao         INTEGER NOT NULL,
    turno               SMALLINT,
    sigla_uf            CHAR(2),
    codigo_municipio    INTEGER,
    codigo_cargo        INTEGER NOT NULL,
    descricao_cargo     VARCHAR(100) NOT NULL,       -- "DEPUTADO FEDERAL", "SENADOR", etc.
    numero_candidato    VARCHAR(10),
    nome_candidato      VARCHAR(200) NOT NULL,
    nome_urna           VARCHAR(200),
    sigla_partido       VARCHAR(30),
    situacao            VARCHAR(100),                -- eleito, nao eleito, suplente, etc.
    total_votos         INTEGER,
    email               VARCHAR(200),
    url_foto            TEXT,
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(ano_eleicao, sigla_uf, codigo_cargo, numero_candidato)
);

CREATE INDEX idx_tse_cand_ano ON tse_candidatos(ano_eleicao);
CREATE INDEX idx_tse_cand_cargo ON tse_candidatos(codigo_cargo);
CREATE INDEX idx_tse_cand_uf ON tse_candidatos(sigla_uf);

CREATE TABLE tse_resultados (
    id                  SERIAL PRIMARY KEY,
    ano_eleicao         INTEGER NOT NULL,
    turno               SMALLINT,
    sigla_uf            CHAR(2),
    codigo_municipio    INTEGER,
    nome_municipio      VARCHAR(200),
    codigo_cargo        INTEGER NOT NULL,
    numero_candidato    VARCHAR(10),
    total_votos         INTEGER,
    created_at          TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_tse_res_mun ON tse_resultados(codigo_municipio);
CREATE INDEX idx_tse_res_ano ON tse_resultados(ano_eleicao);


-- ============================================================
-- 4. CGU - PORTAL DA TRANSPARENCIA
-- Fonte: api.portaldatransparencia.gov.br (requer token)
-- Foco: gastos do governo federal (Presidente)
-- ============================================================

CREATE TABLE cgu_contratos (
    id                  VARCHAR(100) PRIMARY KEY,
    orgao               VARCHAR(300),
    fornecedor          VARCHAR(300),
    cnpj_fornecedor     VARCHAR(20),
    objeto              TEXT,
    valor_inicial       NUMERIC(18,2),
    valor_final         NUMERIC(18,2),
    data_inicio         DATE,
    data_fim            DATE,
    situacao            VARCHAR(100),
    created_at          TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE cgu_despesas (
    id                  SERIAL PRIMARY KEY,
    ano                 INTEGER,
    mes                 INTEGER,
    orgao               VARCHAR(300),
    funcao              VARCHAR(200),
    subfuncao           VARCHAR(200),
    programa            VARCHAR(300),
    acao                VARCHAR(300),
    valor_empenhado     NUMERIC(18,2),
    valor_liquidado     NUMERIC(18,2),
    valor_pago          NUMERIC(18,2),
    created_at          TIMESTAMPTZ DEFAULT NOW()
);


CREATE TABLE cgu_emendas (
    codigo_emenda       VARCHAR(50) PRIMARY KEY,
    ano                 INTEGER,
    tipo_emenda         VARCHAR(100),
    autor               VARCHAR(200),
    nome_autor          VARCHAR(200),
    numero_emenda       VARCHAR(50),
    localidade_gasto    VARCHAR(300),
    funcao              VARCHAR(200),
    subfuncao           VARCHAR(200),
    valor_empenhado     NUMERIC(18,2),
    valor_liquidado     NUMERIC(18,2),
    valor_pago          NUMERIC(18,2),
    created_at          TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_cgu_emendas_ano ON cgu_emendas(ano);
CREATE INDEX idx_cgu_emendas_autor ON cgu_emendas(nome_autor);


-- ============================================================
-- 5. FACT-CHECKING E CONTEUDO
-- Base de claims verificados + conteudo editorial
-- ============================================================

CREATE TABLE claims_verificados (
    id                  SERIAL PRIMARY KEY,
    conteudo_original   TEXT NOT NULL,
    conteudo_normalizado TEXT,
    classificacao       VARCHAR(30) NOT NULL,         -- verdadeiro, falso, enganoso, sem_contexto, nao_verificavel
    explicacao_simples  TEXT,                         -- linguagem de 6o ano
    fontes              TEXT[],                       -- array de URLs
    agencia_origem      VARCHAR(100),                -- "Lupa", "Comprova", "editorial interno"
    confianca           NUMERIC(3,2),                -- 0.00 a 1.00
    data_verificacao    TIMESTAMPTZ,
    aprovado_por        VARCHAR(100),                -- editor responsavel
    embedding           vector(1536),                -- para busca semantica
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    updated_at          TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_claims_class ON claims_verificados(classificacao);
CREATE INDEX idx_claims_data ON claims_verificados(data_verificacao);

CREATE TABLE conteudo_educacional (
    id                  SERIAL PRIMARY KEY,
    tipo                VARCHAR(50) NOT NULL,         -- cargo, glossario, quiz, explicacao_votacao
    titulo              VARCHAR(300) NOT NULL,
    conteudo_simples    TEXT NOT NULL,                -- linguagem de 6o ano
    conteudo_detalhado  TEXT,
    tags                TEXT[],
    aprovado            BOOLEAN DEFAULT FALSE,
    embedding           vector(1536),
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    updated_at          TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_conteudo_tipo ON conteudo_educacional(tipo);


-- ============================================================
-- 6. USUARIOS (anonimizado)
-- Identificacao minima, LGPD-compliant
-- ============================================================

CREATE TABLE usuarios (
    id                  SERIAL PRIMARY KEY,
    phone_hash          VARCHAR(64) UNIQUE NOT NULL,  -- SHA-256 do telefone
    municipio           VARCHAR(200),
    sigla_uf            CHAR(2),
    preferencia_alerta  VARCHAR(20) DEFAULT 'semanal', -- tempo_real, diario, semanal
    ativo               BOOLEAN DEFAULT TRUE,
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    updated_at          TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE usuario_representantes (
    id                  SERIAL PRIMARY KEY,
    usuario_id          INTEGER NOT NULL REFERENCES usuarios(id),
    cargo               VARCHAR(50) NOT NULL,         -- deputado_federal, senador, presidente
    parlamentar_fonte   VARCHAR(20) NOT NULL,         -- camara, senado, presidente
    parlamentar_id      INTEGER NOT NULL,             -- id na tabela de origem
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(usuario_id, cargo, parlamentar_id)
);

CREATE TABLE usuario_votos (
    id                  SERIAL PRIMARY KEY,
    usuario_id          INTEGER NOT NULL REFERENCES usuarios(id),
    ano_eleicao         INTEGER NOT NULL,
    cargo               VARCHAR(50) NOT NULL,
    nome_votado         VARCHAR(200),                 -- registro voluntario
    numero_votado       VARCHAR(10),
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(usuario_id, ano_eleicao, cargo)
);

CREATE TABLE usuario_checagens (
    id                  SERIAL PRIMARY KEY,
    usuario_id          INTEGER NOT NULL REFERENCES usuarios(id),
    claim_id            INTEGER REFERENCES claims_verificados(id),
    conteudo_enviado    TEXT,                          -- hash ou resumo, nao o conteudo completo
    resultado           VARCHAR(30),
    respondido_em       TIMESTAMPTZ,
    auto_resposta       BOOLEAN DEFAULT FALSE,        -- true = IA, false = humano
    created_at          TIMESTAMPTZ DEFAULT NOW()
);


-- ============================================================
-- 7. CONTROLE DE SINCRONIZACAO
-- ============================================================

CREATE TABLE sync_log (
    id                  SERIAL PRIMARY KEY,
    fonte               VARCHAR(50) NOT NULL,         -- camara, senado, tse, cgu
    endpoint            VARCHAR(300) NOT NULL,
    parametros          JSONB,
    registros_novos     INTEGER DEFAULT 0,
    registros_atualizados INTEGER DEFAULT 0,
    http_status         INTEGER,
    tempo_ms            INTEGER,
    erro                TEXT,
    created_at          TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_sync_fonte ON sync_log(fonte);
CREATE INDEX idx_sync_data ON sync_log(created_at);


-- ============================================================
-- VIEWS UTEIS
-- ============================================================

-- Resumo de votacao do Senado
CREATE VIEW vw_senado_resumo_votacao AS
SELECT
    sv.codigo_sessao_votacao,
    sv.data_sessao,
    sv.identificacao_materia,
    sv.descricao_votacao,
    sv.resultado_votacao,
    sv.total_votos_sim,
    sv.total_votos_nao,
    sv.total_votos_abstencao,
    sv.descricao_simples,
    sv.impacto
FROM senado_sessoes_votacao sv
ORDER BY sv.data_sessao DESC;

-- Como meu deputado votou (join para consulta rapida)
CREATE VIEW vw_camara_como_votou AS
SELECT
    d.id AS deputado_id,
    d.nome AS deputado_nome,
    d.sigla_partido,
    d.sigla_uf,
    v.id AS votacao_id,
    v.data_votacao,
    v.descricao,
    v.descricao_simples,
    cv.tipo_voto
FROM camara_votos cv
JOIN camara_deputados d ON d.id = cv.deputado_id
JOIN camara_votacoes v ON v.id = cv.votacao_id
ORDER BY v.data_votacao DESC;

-- Como meu senador votou
CREATE VIEW vw_senado_como_votou AS
SELECT
    s.codigo_parlamentar,
    s.nome AS senador_nome,
    s.sigla_partido,
    s.sigla_uf,
    sv.codigo_sessao_votacao,
    sv.data_sessao,
    sv.identificacao_materia,
    sv.descricao_votacao,
    sv.descricao_simples,
    v.voto
FROM senado_votos v
JOIN senado_senadores s ON s.codigo_parlamentar = v.codigo_parlamentar
JOIN senado_sessoes_votacao sv ON sv.codigo_sessao_votacao = v.codigo_sessao_votacao
ORDER BY sv.data_sessao DESC;

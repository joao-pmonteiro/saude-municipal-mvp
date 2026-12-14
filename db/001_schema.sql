-- Schema do MVP de gestão de saúde municipal
-- Dados públicos ficam em tabelas compartilhadas por (ibge6, competência);
-- alertas, carteiras e tokens são por organização (tenant).

CREATE TABLE IF NOT EXISTS municipio (
    ibge6           CHAR(6) PRIMARY KEY,
    ibge7           CHAR(7) UNIQUE NOT NULL,
    nome            TEXT NOT NULL,
    uf              CHAR(2) NOT NULL,
    regiao_saude    TEXT,
    populacao       INTEGER,
    populacao_ano   SMALLINT,
    atualizado_em   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Catálogo de fontes e a competência de cada uma (rodapé "competência por fonte")
CREATE TABLE IF NOT EXISTS fonte (
    codigo          TEXT PRIMARY KEY,           -- ex.: 'fns', 'siops', 'cnes', 'sia', 'sih'
    nome            TEXT NOT NULL,
    periodicidade   TEXT NOT NULL,              -- diaria | mensal | bimestral | anual
    url_referencia  TEXT
);

CREATE TABLE IF NOT EXISTS competencia_fonte (
    fonte           TEXT NOT NULL REFERENCES fonte(codigo),
    escopo          TEXT NOT NULL DEFAULT 'BR',  -- 'BR', UF ou ibge6, conforme a fonte publica
    competencia     CHAR(6) NOT NULL,            -- AAAAMM (bimestre: AAAA0B; ano: AAAA00)
    status          TEXT NOT NULL DEFAULT 'completa', -- completa | consolidando | parcial | preliminar
    hash_arquivo    TEXT,
    linhas          INTEGER,
    extraido_em     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (fonte, escopo, competencia)
);

CREATE TABLE IF NOT EXISTS etl_run (
    id              BIGSERIAL PRIMARY KEY,
    fonte           TEXT NOT NULL,
    escopo          TEXT NOT NULL DEFAULT 'BR',
    competencia     CHAR(6),
    etapa           TEXT NOT NULL,              -- monitor | ingestao | alertas
    status          TEXT NOT NULL,              -- ok | sem_novidade | erro
    linhas          INTEGER DEFAULT 0,
    mensagem        TEXT,
    iniciado_em     TIMESTAMPTZ NOT NULL DEFAULT now(),
    finalizado_em   TIMESTAMPTZ
);

-- ---------- Fatos por fonte ----------

-- FNS: repasses fundo a fundo
CREATE TABLE IF NOT EXISTS fns_repasse (
    ibge6           CHAR(6) NOT NULL REFERENCES municipio(ibge6),
    competencia     CHAR(6) NOT NULL,
    bloco           TEXT NOT NULL,              -- custeio | investimento
    acao            TEXT NOT NULL,              -- programa/ação orçamentária
    componente      TEXT NOT NULL DEFAULT '',
    valor           NUMERIC(16,2) NOT NULL,
    PRIMARY KEY (ibge6, competencia, bloco, acao, componente)
);

-- SIOPS: indicadores bimestrais (3.2 = % de recursos próprios em ASPS)
CREATE TABLE IF NOT EXISTS siops_indicador (
    ibge6           CHAR(6) NOT NULL REFERENCES municipio(ibge6),
    ano             SMALLINT NOT NULL,
    bimestre        SMALLINT NOT NULL,
    indicador       TEXT NOT NULL,
    valor           NUMERIC(16,4),
    receita_base    NUMERIC(16,2),              -- receita de impostos e transferências (base LC 141)
    despesa_asps    NUMERIC(16,2),
    transmitido_em  DATE,
    PRIMARY KEY (ibge6, ano, bimestre, indicador)
);

-- Pagamento APS por equipe/componente na parcela
CREATE TABLE IF NOT EXISTS aps_pagamento (
    ibge6           CHAR(6) NOT NULL REFERENCES municipio(ibge6),
    competencia     CHAR(6) NOT NULL,           -- parcela AAAAMM
    ine             TEXT NOT NULL,              -- '' para componentes não vinculados a equipe
    modalidade      TEXT NOT NULL,              -- eSF, eAP, eSB, eMulti, ACS, per_capita...
    componente      TEXT NOT NULL,              -- fixo | qualidade | vinculo | implantacao
    valor_pago      NUMERIC(14,2) NOT NULL DEFAULT 0,
    valor_potencial NUMERIC(14,2) NOT NULL DEFAULT 0, -- valor tabelado que seria devido
    situacao        TEXT,                        -- paga | glosada | suspensa | proporcional
    versao          TEXT NOT NULL DEFAULT 'final', -- provisoria | final
    PRIMARY KEY (ibge6, competencia, ine, modalidade, componente)
);

-- CNES: equipes e profissionais
CREATE TABLE IF NOT EXISTS cnes_equipe (
    ibge6           CHAR(6) NOT NULL REFERENCES municipio(ibge6),
    competencia     CHAR(6) NOT NULL,
    ine             TEXT NOT NULL,
    cnes            CHAR(7) NOT NULL,
    tipo            TEXT NOT NULL,              -- eSF, eAP, eSB, eMulti...
    ativa           BOOLEAN NOT NULL DEFAULT TRUE,
    PRIMARY KEY (ibge6, competencia, ine)
);

CREATE TABLE IF NOT EXISTS cnes_profissional (
    ibge6           CHAR(6) NOT NULL REFERENCES municipio(ibge6),
    competencia     CHAR(6) NOT NULL,
    cnes            CHAR(7) NOT NULL,
    ine             TEXT NOT NULL DEFAULT '',
    cns_hash        TEXT NOT NULL,              -- CNS nunca é guardado em claro
    cbo             CHAR(6) NOT NULL,
    carga_horaria   SMALLINT NOT NULL DEFAULT 0,
    PRIMARY KEY (ibge6, competencia, cnes, ine, cns_hash, cbo)
);

CREATE TABLE IF NOT EXISTS cnes_habilitacao (
    ibge6           CHAR(6) NOT NULL REFERENCES municipio(ibge6),
    competencia     CHAR(6) NOT NULL,
    cnes            CHAR(7) NOT NULL,
    habilitacao     CHAR(4) NOT NULL,
    PRIMARY KEY (ibge6, competencia, cnes, habilitacao)
);

-- Produção APS por equipe (para meses seguidos sem produção)
CREATE TABLE IF NOT EXISTS aps_producao (
    ibge6           CHAR(6) NOT NULL REFERENCES municipio(ibge6),
    competencia     CHAR(6) NOT NULL,
    ine             TEXT NOT NULL,
    registros       INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (ibge6, competencia, ine)
);

-- SIA: produção ambulatorial agregada por estabelecimento x procedimento
CREATE TABLE IF NOT EXISTS sia_producao (
    ibge6           CHAR(6) NOT NULL REFERENCES municipio(ibge6), -- município do estabelecimento
    competencia     CHAR(6) NOT NULL,
    cnes            CHAR(7) NOT NULL,
    procedimento    CHAR(10) NOT NULL,
    cbo             CHAR(6) NOT NULL DEFAULT '',
    gestao          CHAR(1) NOT NULL DEFAULT 'M', -- M municipal | E estadual
    financiamento   TEXT NOT NULL DEFAULT '',
    qtd_apresentada INTEGER NOT NULL DEFAULT 0,
    qtd_aprovada    INTEGER NOT NULL DEFAULT 0,
    valor_apresentado NUMERIC(14,2) NOT NULL DEFAULT 0,
    valor_aprovado  NUMERIC(14,2) NOT NULL DEFAULT 0,
    PRIMARY KEY (ibge6, competencia, cnes, procedimento, cbo, gestao, financiamento)
);

-- SIH: AIH agregadas por estabelecimento x procedimento x situação
CREATE TABLE IF NOT EXISTS sih_aih (
    ibge6           CHAR(6) NOT NULL REFERENCES municipio(ibge6),
    competencia     CHAR(6) NOT NULL,
    cnes            CHAR(7) NOT NULL,
    procedimento    CHAR(10) NOT NULL,
    situacao        TEXT NOT NULL,              -- aprovada | rejeitada | reapresentada
    gestao          CHAR(1) NOT NULL DEFAULT 'M',
    quantidade      INTEGER NOT NULL DEFAULT 0,
    valor           NUMERIC(14,2) NOT NULL DEFAULT 0,
    obitos          INTEGER NOT NULL DEFAULT 0,
    dias_permanencia INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (ibge6, competencia, cnes, procedimento, situacao, gestao)
);

-- Teto MAC (SISMAC)
CREATE TABLE IF NOT EXISTS mac_teto (
    ibge6           CHAR(6) NOT NULL REFERENCES municipio(ibge6),
    competencia     CHAR(6) NOT NULL,
    teto_livre      NUMERIC(16,2) NOT NULL DEFAULT 0,   -- teto sem incentivo, mensal
    incentivos      NUMERIC(16,2) NOT NULL DEFAULT 0,
    PRIMARY KEY (ibge6, competencia)
);

-- SIGTAP: compatibilidades (versão por competência)
CREATE TABLE IF NOT EXISTS sigtap_procedimento (
    competencia     CHAR(6) NOT NULL,
    procedimento    CHAR(10) NOT NULL,
    nome            TEXT NOT NULL,
    valor_sa        NUMERIC(12,2),
    PRIMARY KEY (competencia, procedimento)
);
CREATE TABLE IF NOT EXISTS sigtap_proc_cbo (
    competencia     CHAR(6) NOT NULL,
    procedimento    CHAR(10) NOT NULL,
    cbo             CHAR(6) NOT NULL,
    PRIMARY KEY (competencia, procedimento, cbo)
);
CREATE TABLE IF NOT EXISTS sigtap_proc_habilitacao (
    competencia     CHAR(6) NOT NULL,
    procedimento    CHAR(10) NOT NULL,
    habilitacao     CHAR(4) NOT NULL,
    PRIMARY KEY (competencia, procedimento, habilitacao)
);

-- Emendas parlamentares (Portal da Transparência)
CREATE TABLE IF NOT EXISTS emenda (
    codigo          TEXT PRIMARY KEY,
    ibge6           CHAR(6) REFERENCES municipio(ibge6),
    ano             SMALLINT NOT NULL,
    autor           TEXT,
    tipo            TEXT,
    funcao          TEXT,
    empenhado       NUMERIC(16,2) NOT NULL DEFAULT 0,
    liquidado       NUMERIC(16,2) NOT NULL DEFAULT 0,
    pago            NUMERIC(16,2) NOT NULL DEFAULT 0,
    ultima_mudanca  DATE NOT NULL DEFAULT CURRENT_DATE,
    atualizado_em   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------- Multi-tenant ----------

CREATE TABLE IF NOT EXISTS organizacao (
    id              BIGSERIAL PRIMARY KEY,
    nome            TEXT NOT NULL,
    criado_em       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS carteira (
    organizacao_id  BIGINT NOT NULL REFERENCES organizacao(id) ON DELETE CASCADE,
    ibge6           CHAR(6) NOT NULL REFERENCES municipio(ibge6),
    PRIMARY KEY (organizacao_id, ibge6)
);

CREATE TABLE IF NOT EXISTS usuario (
    id              BIGSERIAL PRIMARY KEY,
    organizacao_id  BIGINT NOT NULL REFERENCES organizacao(id) ON DELETE CASCADE,
    email           TEXT UNIQUE NOT NULL,
    nome            TEXT NOT NULL,
    perfil          TEXT NOT NULL DEFAULT 'leitor', -- admin | gestor | leitor
    api_token_hash  TEXT UNIQUE,
    criado_em       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS token_publico (
    token_hash      TEXT PRIMARY KEY,
    organizacao_id  BIGINT NOT NULL REFERENCES organizacao(id) ON DELETE CASCADE,
    ibge6           CHAR(6) NOT NULL REFERENCES municipio(ibge6),
    descricao       TEXT,
    revogado        BOOLEAN NOT NULL DEFAULT FALSE,
    criado_em       TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Alertas: gerados pelo motor de verificadores; dedup por fingerprint
CREATE TABLE IF NOT EXISTS alerta (
    id              BIGSERIAL PRIMARY KEY,
    fingerprint     TEXT UNIQUE NOT NULL,       -- regra|ibge6|entidade|competencia
    regra           TEXT NOT NULL,
    ibge6           CHAR(6) NOT NULL REFERENCES municipio(ibge6),
    entidade        TEXT NOT NULL DEFAULT '',
    competencia     CHAR(6) NOT NULL,
    severidade      TEXT NOT NULL,              -- critica | alta | media
    titulo          TEXT NOT NULL,
    mensagem        TEXT NOT NULL,
    valor_risco     NUMERIC(16,2) NOT NULL DEFAULT 0,
    acao            TEXT,
    link            TEXT,
    status          TEXT NOT NULL DEFAULT 'novo', -- novo | resolvido
    criado_em       TIMESTAMPTZ NOT NULL DEFAULT now(),
    visto_em        TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolvido_em    TIMESTAMPTZ,
    resolucao       TEXT                        -- auto (sumiu na origem) | manual (usuário)
);
CREATE INDEX IF NOT EXISTS alerta_ibge_status ON alerta (ibge6, status);

INSERT INTO fonte (codigo, nome, periodicidade, url_referencia) VALUES
 ('ibge',     'IBGE — municípios e população',         'anual',     'https://servicodados.ibge.gov.br'),
 ('fns',      'Fundo Nacional de Saúde — repasses',    'diaria',    'https://consultafns.saude.gov.br'),
 ('siops',    'SIOPS — aplicação em saúde (LC 141)',   'bimestral', 'https://www.gov.br/saude/pt-br/acesso-a-informacao/siops'),
 ('aps_pag',  'Relatório de Pagamento APS',            'mensal',    'https://relatorioaps.saude.gov.br'),
 ('cnes',     'CNES — estabelecimentos, equipes, profissionais', 'mensal', 'ftp://ftp.datasus.gov.br/dissemin/publicos/CNES'),
 ('sia',      'SIA/SUS — produção ambulatorial',       'mensal',    'ftp://ftp.datasus.gov.br/dissemin/publicos/SIASUS'),
 ('sih',      'SIH/SUS — internações',                 'mensal',    'ftp://ftp.datasus.gov.br/dissemin/publicos/SIHSUS'),
 ('sigtap',   'SIGTAP — tabela de procedimentos',      'mensal',    'ftp://ftp2.datasus.gov.br/pub/sistemas/tup/downloads'),
 ('sismac',   'SISMAC — teto MAC',                     'mensal',    'https://sismac.saude.gov.br'),
 ('emendas',  'Portal da Transparência — emendas',     'diaria',    'https://api.portaldatransparencia.gov.br')
ON CONFLICT (codigo) DO NOTHING;

-- Emenda: só move ultima_mudanca quando algum valor muda (base do alerta de emenda parada)
CREATE OR REPLACE FUNCTION emenda_preserva_mudanca() RETURNS trigger AS $$
BEGIN
  IF NEW.empenhado = OLD.empenhado AND NEW.liquidado = OLD.liquidado AND NEW.pago = OLD.pago THEN
    NEW.ultima_mudanca := OLD.ultima_mudanca;
  ELSE
    NEW.ultima_mudanca := CURRENT_DATE;
  END IF;
  NEW.atualizado_em := now();
  RETURN NEW;
END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS emenda_mudanca ON emenda;
CREATE TRIGGER emenda_mudanca BEFORE UPDATE ON emenda
  FOR EACH ROW EXECUTE FUNCTION emenda_preserva_mudanca();

-- Valor mensal de referência por modalidade de equipe APS.
-- Preencher com os valores vigentes da portaria de financiamento da APS; sem valor, o alerta sai com R$ 0.
CREATE TABLE IF NOT EXISTS aps_valor_referencia (
    modalidade      TEXT PRIMARY KEY,
    valor_mensal    NUMERIC(12,2) NOT NULL,
    norma           TEXT
);

-- Formatação brasileira usada nas mensagens dos alertas (independe do locale do servidor)
CREATE OR REPLACE FUNCTION brl(v numeric) RETURNS text AS $$
  SELECT translate(to_char(COALESCE(v, 0), 'FM999,999,999,990.00'), ',.', '.,')
$$ LANGUAGE sql IMMUTABLE;
CREATE OR REPLACE FUNCTION pct(v numeric) RETURNS text AS $$
  SELECT replace(round(COALESCE(v, 0), 1)::text, '.', ',')
$$ LANGUAGE sql IMMUTABLE;

-- Estruturas para os coletores automáticos validados nos portais.

-- FNS: o portal publica o acumulado do ano por ação. Guardamos uma foto por dia
-- e derivamos o valor do mês pela diferença entre fotos (ver ColetorFNS.pos_carga).
CREATE TABLE IF NOT EXISTS fns_acumulado (
    ibge6           CHAR(6) NOT NULL REFERENCES municipio(ibge6),
    ano             SMALLINT NOT NULL,
    data_ref        DATE NOT NULL,
    bloco           TEXT NOT NULL,
    acao            TEXT NOT NULL,
    componente      TEXT NOT NULL DEFAULT '',
    valor_total     NUMERIC(16,2) NOT NULL DEFAULT 0,
    valor_desconto  NUMERIC(16,2) NOT NULL DEFAULT 0,
    valor_liquido   NUMERIC(16,2) NOT NULL DEFAULT 0,
    PRIMARY KEY (ibge6, ano, data_ref, bloco, acao, componente)
);
ALTER TABLE fns_repasse ADD COLUMN IF NOT EXISTS origem TEXT NOT NULL DEFAULT 'arquivo';

-- Relatório de Pagamento APS: situação de cada equipe na parcela
CREATE TABLE IF NOT EXISTS aps_equipe_validacao (
    ibge6           CHAR(6) NOT NULL REFERENCES municipio(ibge6),
    competencia     CHAR(6) NOT NULL,                -- parcela
    ine             TEXT NOT NULL,
    cnes            TEXT,
    componente      TEXT NOT NULL,
    tipo_equipe     TEXT,
    composicao      NUMERIC(6,2),
    st_pagamento    TEXT,
    st_equipe_ativa TEXT,
    st_suspensao_producao TEXT,
    st_suspensao_duplicidade TEXT,
    st_suspensao_composicao TEXT,
    st_suspensao_orgao_controle TEXT,
    comp_cnes       CHAR(6),
    PRIMARY KEY (ibge6, competencia, ine)
);

-- Totais oficiais por componente na parcela (qtd. teto, credenciadas, pagas, classificação)
CREATE TABLE IF NOT EXISTS aps_componente (
    ibge6           CHAR(6) NOT NULL REFERENCES municipio(ibge6),
    competencia     CHAR(6) NOT NULL,
    componente      TEXT NOT NULL,
    plano_orcamentario TEXT,
    qt_teto         INTEGER,
    qt_credenciado  INTEGER,
    qt_homologado   INTEGER,
    qt_pago         INTEGER,
    classificacao_qualidade TEXT,
    classificacao_vinculo TEXT,
    vl_fixo         NUMERIC(14,2),
    vl_qualidade    NUMERIC(14,2),
    vl_vinculo      NUMERIC(14,2),
    vl_ajuste       NUMERIC(14,2),
    vl_desconto     NUMERIC(14,2),
    vl_total        NUMERIC(14,2),
    PRIMARY KEY (ibge6, competencia, componente)
);

-- SISMAC: lançamentos que formam o teto
CREATE TABLE IF NOT EXISTS mac_teto_anual (
    ibge6           CHAR(6) NOT NULL REFERENCES municipio(ibge6),
    ano             SMALLINT NOT NULL,
    data_ref        DATE NOT NULL,
    sem_incentivos  NUMERIC(16,2),
    incentivos      NUMERIC(16,2),
    teto_total      NUMERIC(16,2),
    PRIMARY KEY (ibge6, ano, data_ref)
);

UPDATE fonte SET modo = 'automatico' WHERE codigo IN ('fns', 'siops', 'aps_pag', 'sismac');
UPDATE fonte SET modo = 'arquivo' WHERE codigo = 'aps_prod';
UPDATE fonte SET url_referencia = 'https://relatorioaps-prd.saude.gov.br' WHERE codigo = 'aps_pag';
UPDATE fonte SET url_referencia = 'http://siops.datasus.gov.br' WHERE codigo = 'siops';
UPDATE fonte SET url_referencia = 'https://sismac.saude.gov.br/teto_financeiro_detalhado' WHERE codigo = 'sismac';

-- Acesso por e-mail e senha, perfis, sessões e troca obrigatória de senha.

ALTER TABLE usuario ADD COLUMN IF NOT EXISTS senha_hash TEXT;
ALTER TABLE usuario ADD COLUMN IF NOT EXISTS troca_senha BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE usuario ADD COLUMN IF NOT EXISTS ativo BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE usuario ADD COLUMN IF NOT EXISTS ultimo_acesso TIMESTAMPTZ;
ALTER TABLE usuario ADD COLUMN IF NOT EXISTS tentativas_falhas SMALLINT NOT NULL DEFAULT 0;
ALTER TABLE usuario ADD COLUMN IF NOT EXISTS bloqueado_ate TIMESTAMPTZ;

-- perfis: admin (gestão de usuários, municípios e cargas) | gestor (opera alertas, exporta, gera links) | leitor
ALTER TABLE usuario DROP CONSTRAINT IF EXISTS usuario_perfil_valido;
ALTER TABLE usuario ADD CONSTRAINT usuario_perfil_valido CHECK (perfil IN ('admin', 'gestor', 'leitor'));

CREATE TABLE IF NOT EXISTS sessao (
    token_hash      TEXT PRIMARY KEY,
    usuario_id      BIGINT NOT NULL REFERENCES usuario(id) ON DELETE CASCADE,
    criado_em       TIMESTAMPTZ NOT NULL DEFAULT now(),
    expira_em       TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS sessao_usuario ON sessao (usuario_id);

-- trilha de auditoria das ações administrativas
CREATE TABLE IF NOT EXISTS auditoria (
    id              BIGSERIAL PRIMARY KEY,
    organizacao_id  BIGINT REFERENCES organizacao(id) ON DELETE CASCADE,
    usuario_id      BIGINT REFERENCES usuario(id) ON DELETE SET NULL,
    acao            TEXT NOT NULL,
    detalhe         JSONB,
    criado_em       TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Agenda de cada fonte: a coleta é verificada todo dia, mas cada fonte declara
-- a periodicidade em que publica e a defasagem esperada (para o painel de cargas).
ALTER TABLE fonte ADD COLUMN IF NOT EXISTS defasagem_esperada TEXT;
ALTER TABLE fonte ADD COLUMN IF NOT EXISTS modo TEXT NOT NULL DEFAULT 'automatico'; -- automatico | arquivo
UPDATE fonte SET defasagem_esperada = CASE codigo
    WHEN 'ibge'    THEN 'estimativa anual publicada em agosto'
    WHEN 'fns'     THEN 'mesmo dia (ordens bancárias)'
    WHEN 'siops'   THEN 'até 30 dias após o fim do bimestre'
    WHEN 'aps_pag' THEN 'parcela do mês, provisória e depois final'
    WHEN 'cnes'    THEN 'cerca de 1 a 2 meses'
    WHEN 'sia'     THEN 'cerca de 2 meses, com republicações'
    WHEN 'sih'     THEN 'cerca de 2 meses, com republicações'
    WHEN 'sigtap'  THEN 'mensal, antes do início da competência'
    WHEN 'sismac'  THEN 'mensal, a cada nova portaria'
    WHEN 'emendas' THEN 'diária'
    ELSE defasagem_esperada END
WHERE defasagem_esperada IS NULL;

INSERT INTO fonte (codigo, nome, periodicidade, url_referencia, defasagem_esperada) VALUES
 ('aps_prod', 'Produção APS por equipe', 'mensal', 'https://sisab.saude.gov.br', 'cerca de 1 a 2 meses')
ON CONFLICT (codigo) DO NOTHING;

-- busca de municípios sem depender da extensão unaccent
CREATE OR REPLACE FUNCTION unaccent_lower(t text) RETURNS text AS $$
  SELECT lower(translate(t, 'ÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇáàâãäéèêëíìîïóòôõöúùûüç',
                            'AAAAAEEEEIIIIOOOOOUUUUCaaaaaeeeeiiiiooooouuuuc'))
$$ LANGUAGE sql IMMUTABLE;

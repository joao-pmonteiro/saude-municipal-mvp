# Saúde Municipal — MVP

Painel de gestão para secretarias municipais de saúde e consultorias que acompanham vários municípios. Cruza dados abertos do SUS, roda uma coleta todos os dias e gera alertas com o valor em reais que o município está perdendo ou arriscando perder.

Projeto clean-room: reproduz capacidades e métricas comuns ao mercado, com código, textos, marca e visual próprios.

## O que o MVP faz

| Módulo | Conteúdo |
| --- | --- |
| Carteira (multi-prefeitura) | Um resumo por município, ordenado pelo valor em risco |
| Painel do município | Índice de gestão (0 a 1000) com a conta de cada dimensão, valor em risco, não recebido na APS, execução do teto MAC, SIOPS, repasses federais, ações recomendadas e competência de cada fonte |
| Atenção Primária | Pagamento por componente e reconciliação CNES × pagamento por equipe (INE) |
| Média e Alta Complexidade | Teto livre × produção SIA/SIH, AIH rejeitadas, glosa por estabelecimento |
| Financeiro | Repasses por ação, SIOPS com projeção anual, emendas parlamentares |
| Central de alertas | 12 verificadores com R$, deduplicados por ciclo e resolvidos sozinhos quando o problema some da fonte |
| Exportação e transparência | Excel e CSV; link público revogável para conselheiros |
| Acesso | Login por e-mail e senha, troca obrigatória no primeiro acesso e após redefinição, bloqueio de 15 min após 5 tentativas, sessões de 12 h |
| Usuários e perfis | Admin (usuários, municípios, cargas), gestor (resolve alertas, exporta, gera links) e leitor (só consulta); trilha de auditoria |
| Municípios | Busca pelo nome ou código IBGE e inclusão na carteira; a coleta do município começa na hora |
| Cargas de dados | Painel do admin com periodicidade, competência carregada, data da última carga, origem e erros de cada fonte, e botão para coletar agora |

## Arquitetura

```
db/            schema PostgreSQL (dados públicos compartilhados + tabelas por organização)
etl/           coletores, orquestrador diário e motor de verificadores (Python)
backend/       API REST (FastAPI)
web/           telas (Next.js)
entrada/       pasta monitorada para arquivos CSV (produção APS/SISAB)
docs/modelos/  modelos de CSV por fonte (valores ilustrativos)
```

Rotina diária (fuso America/Sao_Paulo):

1. **02h, monitor e ingestão:** cada coletor descobre o que a fonte publicou, compara o hash com a última carga e só grava o que mudou (upsert pela chave natural). Tudo fica registrado em `etl_run`, e a competência de cada fonte em `competencia_fonte` (completa, em consolidação, parcial ou preliminar).
2. **05h, alertas:** o motor roda o catálogo `etl/saude_etl/rules/verificadores.yaml`. Cada regra é uma consulta SQL; para criar uma regra nova basta acrescentar um item no YAML.

Coletar todo dia não significa que todas as fontes mudam todo dia. FNS e emendas mudam diariamente; CNES, SIA, SIH, SIGTAP e pagamento APS saem por competência mensal; SIOPS é bimestral. O job diário verifica se saiu competência nova e carrega só o delta.

## Fontes

| Fonte | Como entra | Situação |
| --- | --- | --- |
| IBGE (municípios e população) | API servicodados.ibge.gov.br | Automática |
| CNES (equipes, profissionais, habilitações) | FTP DATASUS, arquivos .dbc por UF | Automática; validar mapeamento de colunas marcado com `VALIDAR` |
| SIA e SIH (produção, AIH, rejeitadas) | FTP DATASUS, arquivos .dbc por UF | Automática; idem |
| SIGTAP | ZIP mensal no FTP DATASUS, lido pelos arquivos de layout | Automática |
| Emendas (função Saúde) | API do Portal da Transparência (chave gratuita) | Automática com `PORTAL_TRANSPARENCIA_CHAVE` |
| FNS (repasses fundo a fundo) | consultafns.saude.gov.br, acumulado do ano por ação; foto diária e valor mensal pela diferença entre fotos | Automática, diária |
| SIOPS (indicador 3.2 e RREO) | siops.datasus.gov.br, consultas públicas por município e bimestre | Automática; checa o último bimestre vencido, o anterior e o 6º do ano passado |
| Relatório de Pagamento APS | relatorioaps-prd.saude.gov.br, totais por componente e validação de cada equipe (INE) | Automática; parcela do mês e as duas anteriores |
| SISMAC (teto MAC) | sismac.saude.gov.br, Quadro 1 do teto detalhado | Automática, diária; grava só quando o teto muda |
| Produção APS (SISAB) | CSV na pasta `entrada/` (`aps_prod_{escopo}_{AAAAMM}.csv`) | Semiautomática: o SISAB só abre em sessão de navegador |

As rotas do FNS, SIOPS, Relatório de Pagamento APS e SISMAC foram validadas em 15/12/2026 com Ubá/MG. O Relatório de Pagamento APS não informa valor por equipe: o componente fixo é rateado entre as equipes pagas (estimativa) e os totais oficiais ficam em `aps_componente`.

CNS de profissionais nunca é guardado em claro (hash com sal em `CNS_SALT`). A tabela `aps_valor_referencia` deve ser preenchida com os valores vigentes da portaria de financiamento da APS; sem ela, os alertas de equipe saem com R$ 0.

## Rodar com Docker

```bash
cp .env.exemplo .env            # ajuste senha, sal e chave do Portal da Transparência
docker compose up -d --build
docker compose exec etl python -m saude_etl coletar ibge
ADMIN_SENHA_INICIAL='senha-provisoria' docker compose exec -e ADMIN_SENHA_INICIAL etl \
  python -m saude_etl admin --email voce@exemplo.org --organizacao "Minha Consultoria"
```

Abra http://localhost:3000 e entre com o e-mail e a senha provisória. O sistema exige uma senha nova no primeiro acesso. A senha provisória nunca é gravada em claro. Depois, em Municípios, adicione os municípios acompanhados.

Para ver as telas sem acesso às fontes, carregue os dados fictícios (municípios com código 99xxxx) e entre com `demo@exemplo.org` / `demo1234` (ou o token de API `demo-token`):

```bash
docker compose exec etl python -m saude_etl demo
```

## Rodar sem Docker

```bash
pip install -r requirements-dev.txt
export DATABASE_URL=postgresql://postgres@localhost:5432/saude
(cd etl && python -m saude_etl demo)
(cd backend && uvicorn app.main:app --port 8000)
(cd web && npm install && npm run dev)
```

Comandos do ETL (`cd etl`): `coletar [fonte]`, `alertas`, `agendar`, `schema`, `demo`, `organizacao`.

## Testes

```bash
export TEST_DATABASE_URL=postgresql://postgres@localhost:5432/saude_test   # banco descartável
(cd etl && pytest -q)
(cd backend && pytest -q)
```

Os testes de integração apagam e recriam o schema do banco de teste.

## Verificadores do MVP

| ID | Gatilho |
| --- | --- |
| ALT-001 | Equipe ativa no CNES sem custeio na parcela APS |
| ALT-002 | Valor não recebido na APS acima de 5% do potencial |
| ALT-003 | Equipe com composição incompleta ou suspensa por composição na parcela APS |
| ALT-004 | Equipe com 3 competências seguidas sem produção |
| ALT-005 | Execução do teto MAC livre abaixo de 70% ou acima de 110% |
| ALT-006 | Glosa SIA acima de 5% no estabelecimento |
| ALT-007 | AIH rejeitadas (valor estimado pela AIH média do estabelecimento) |
| ALT-008 | Procedimento com CBO ou habilitação incompatível com a SIGTAP |
| ALT-009 | Aplicação em saúde abaixo de 15% (LC 141) |
| ALT-010 | Bimestre do SIOPS vencido e não transmitido |
| ALT-011 | Queda de mais de 20% no repasse de uma ação federal |
| ALT-012 | Emenda empenhada sem movimentação há mais de 60 dias |
| ALT-013 | Equipe suspensa por falta de envio de produção |

## Próximos passos (V1)

- Automatizar a produção APS (SISAB) com navegador sem interface.
- e-Gestor (credenciamento e homologação), classificação APS, SI-PNI, SINASC/SIM, InfoDengue, DigiSUS.
- Hospitalar com razão observado/esperado, fluxo intermunicipal, APAC e capacidade instalada.
- Assistente de IA com consultas ao banco, diagnóstico e plano 5W2H.
- Ampliar o catálogo para 50 ou mais verificadores.

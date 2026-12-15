"""FNS — repasses fundo a fundo (consultafns.saude.gov.br), sem autenticação.

Rotas validadas em 15/12/2026 (Ubá/MG):
  GET /recursos/consulta-consolidada/entidades?ano=&coMunicipioIbge=&count=&page=&sgUf=
      -> CNPJ do fundo municipal (cpfCnpj, razaoSocial)
  GET /recursos/consulta-detalhada/detalhe-acao?ano=&count=&cpfCnpjUg=&estado=&municipio=&page=&tipoConsulta=2
      -> acumulado do ano por ação: descricao, blocoPacto, componenteBloco, valorTotal,
         valorDescontoTotal, valorLiquido  (tipoConsulta=2 = fundo a fundo; pode levar ~2 min)

O portal informa o acumulado do ano. Guardamos uma foto diária em ``fns_acumulado`` e
derivamos o valor de cada mês pela diferença entre a última foto do mês e a do mês anterior.
O primeiro mês observado só entra na série se for janeiro (antes disso não há como separar).
"""
from __future__ import annotations

import unicodedata
from datetime import date

from .base import Coletor, Lote
from .http import get_json

BASE = "https://consultafns.saude.gov.br/recursos"
TIMEOUT = 240


def _norm(s: str) -> str:
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().upper()


def _lista(payload) -> list[dict]:
    r = payload.get("resultado", payload) if isinstance(payload, dict) else payload
    if isinstance(r, dict):
        r = r.get("dados") or r.get("content") or []
    return r or []


def escolher_fundo(entidades: list[dict]) -> str | None:
    for e in entidades:
        nome = _norm(e.get("razaoSocial", ""))
        if "FUNDO" in nome and "SAUDE" in nome:
            return e.get("cpfCnpj")
    return entidades[0].get("cpfCnpj") if entidades else None


def parse_acoes(itens: list[dict], ibge6: str, ano: int, hoje: date) -> list[dict]:
    out: dict[tuple, dict] = {}
    for i in itens:
        bloco = (i.get("blocoPacto") or {}).get("nome") or ""
        comp = (i.get("componenteBloco") or {}).get("nome") or ""
        acao = (i.get("descricao") or "").strip()
        k = (bloco, acao, comp)
        r = out.setdefault(k, {"ibge6": ibge6, "ano": ano, "data_ref": hoje, "bloco": bloco, "acao": acao,
                               "componente": comp, "valor_total": 0.0, "valor_desconto": 0.0, "valor_liquido": 0.0})
        r["valor_total"] += float(i.get("valorTotal") or 0)
        r["valor_desconto"] += float(i.get("valorDescontoTotal") or 0)
        r["valor_liquido"] += float(i.get("valorLiquido") or 0)
    return list(out.values())


SQL_LIMPA = "DELETE FROM fns_repasse WHERE ibge6 = %(i)s AND origem = 'fns_api' AND left(competencia, 4) = %(a)s"
SQL_MENSAL = """
WITH fotos AS (
    SELECT DISTINCT ON (bloco, acao, componente, to_char(data_ref, 'YYYYMM'))
           bloco, acao, componente, to_char(data_ref, 'YYYYMM') mes, valor_liquido
    FROM fns_acumulado WHERE ibge6 = %(i)s AND ano = %(n)s
    ORDER BY bloco, acao, componente, to_char(data_ref, 'YYYYMM'), data_ref DESC),
serie AS (
    SELECT *, lag(valor_liquido) OVER (PARTITION BY bloco, acao, componente ORDER BY mes) anterior,
              row_number() OVER (PARTITION BY bloco, acao, componente ORDER BY mes) ordem
    FROM fotos)
INSERT INTO fns_repasse (ibge6, competencia, bloco, acao, componente, valor, origem)
SELECT %(i)s, mes, bloco, acao, componente,
       CASE WHEN ordem = 1 THEN valor_liquido ELSE valor_liquido - anterior END, 'fns_api'
FROM serie
WHERE ordem > 1 OR right(mes, 2) = '01'
ON CONFLICT (ibge6, competencia, bloco, acao, componente) DO UPDATE SET valor = EXCLUDED.valor, origem = 'fns_api';
"""


class ColetorFNS(Coletor):
    fonte = "fns"

    def __init__(self, municipios, fetch=get_json, hoje: date | None = None):
        super().__init__(municipios)
        self._get = fetch
        self._hoje = hoje
        self._uf = {m["ibge6"]: m["uf"] for m in municipios}

    def disponiveis(self, hoje: date) -> list[tuple[str, str]]:
        self._hoje = hoje
        # fonte contínua: consulta o ano corrente todo dia; o hash evita regravar sem mudança
        return [(m["ibge6"], f"{hoje.year}{hoje.month:02d}") for m in self.municipios]

    def baixar(self, escopo: str, competencia: str) -> Lote:
        ano, uf = int(competencia[:4]), self._uf[escopo]
        ent = _lista(self._get(f"{BASE}/consulta-consolidada/entidades",
                               params={"ano": ano, "coMunicipioIbge": escopo, "count": 50, "page": 1, "sgUf": uf},
                               timeout=TIMEOUT))
        cnpj = escolher_fundo(ent)
        itens: list[dict] = []
        if cnpj:
            pagina = 1
            while True:
                lote = _lista(self._get(f"{BASE}/consulta-detalhada/detalhe-acao", params={
                    "ano": ano, "count": 100, "cpfCnpjUg": cnpj, "estado": uf, "municipio": escopo,
                    "page": pagina, "tipoConsulta": 2}, timeout=TIMEOUT))
                itens.extend(lote)
                if len(lote) < 100:
                    break
                pagina += 1
        lote = Lote(ignorar_no_hash={"data_ref"})
        lote.add("fns_acumulado", ["ibge6", "ano", "data_ref", "bloco", "acao", "componente"],
                 parse_acoes(itens, escopo, ano, self._hoje or date.today()))
        return lote

    def pos_carga(self, conn, escopo: str, competencia: str) -> None:
        conn.execute(SQL_LIMPA, {"i": escopo, "a": competencia[:4]})
        conn.execute(SQL_MENSAL, {"i": escopo, "a": competencia[:4], "n": int(competencia[:4])})

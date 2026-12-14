"""IBGE: cadastro dos municípios e estimativa populacional.

Endpoints oficiais (API de serviços de dados do IBGE):
  - Localidades: https://servicodados.ibge.gov.br/api/v1/localidades/municipios
  - Agregados (SIDRA) tabela 6579, variável 9324 = população residente estimada:
    https://servicodados.ibge.gov.br/api/v3/agregados/6579/periodos/-1/variaveis/9324?localidades=N6[all]
"""
from __future__ import annotations

from datetime import date

from .base import Coletor, Lote
from .http import get_json

URL_MUNICIPIOS = "https://servicodados.ibge.gov.br/api/v1/localidades/municipios"
URL_POPULACAO = (
    "https://servicodados.ibge.gov.br/api/v3/agregados/6579/periodos/-1/"
    "variaveis/9324?localidades=N6[all]"
)


def _uf(m: dict) -> str:
    micro = m.get("microrregiao")
    if micro:
        return micro["mesorregiao"]["UF"]["sigla"]
    # alguns municípios novos vêm só com região imediata
    return m["regiao-imediata"]["regiao-intermediaria"]["UF"]["sigla"]


def parse_municipios(payload: list[dict]) -> list[dict]:
    out = []
    for m in payload:
        ibge7 = str(m["id"])
        out.append({"ibge6": ibge7[:6], "ibge7": ibge7, "nome": m["nome"], "uf": _uf(m)})
    return out


def parse_populacao(payload: list[dict]) -> tuple[int, dict[str, int]]:
    serie = payload[0]["resultados"][0]["series"]
    pop: dict[str, int] = {}
    ano = 0
    for s in serie:
        ibge7 = s["localidade"]["id"]
        (ano_str, valor), = s["serie"].items()
        ano = int(ano_str)
        if valor not in ("...", "-", None):
            pop[ibge7] = int(valor)
    return ano, pop


class ColetorIBGE(Coletor):
    """Roda para o Brasil inteiro: são só 5.570 linhas e servem de benchmark."""

    fonte = "ibge"

    def disponiveis(self, hoje: date) -> list[tuple[str, str]]:
        # cadastro anual; checamos todo dia mas o hash evita recarga
        return [("BR", f"{hoje.year}00")]

    def baixar(self, escopo: str, competencia: str) -> Lote:
        municipios = parse_municipios(get_json(URL_MUNICIPIOS))
        ano, pop = parse_populacao(get_json(URL_POPULACAO))
        for m in municipios:
            m["populacao"] = pop.get(m["ibge7"])
            m["populacao_ano"] = ano or None
        lote = Lote()
        lote.add("municipio", ["ibge6"], municipios)
        return lote

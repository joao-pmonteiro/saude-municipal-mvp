"""SIOPS — aplicação em saúde (LC 141), por município, ano e bimestre.

Rotas validadas em 15/12/2026 (POST de formulário, HTML em ISO-8859-15, sem login):
  http://siops.datasus.gov.br/consdetalhereenvio2.php  -> indicadores 1.1 a 3.2 (3.2 = % próprio em ASPS)
  http://siops.datasus.gov.br/rel_LRF.php              -> demonstrativo RREO da saúde
     (Referer: http://siops.datasus.gov.br/consleirespfiscal.php)
Corpo: cmbAno=AAAA&cmbUF=<código IBGE da UF>&cmbPeriodo=<código>&cmbMunicipio[]=<ibge6>&BtConsultar=Consultar
Códigos de período do portal: 1º bim=12, 2º=14, 3º=1, 4º=18, 5º=20, 6º=2.
"""
from __future__ import annotations

from datetime import date

from ..rules.engine import siops_esperado
from . import html_util as H
from .base import Coletor, Lote
from .http import post

BASE = "http://siops.datasus.gov.br"
PERIODO = {1: 12, 2: 14, 3: 1, 4: 18, 5: 20, 6: 2}


def corpo(ano: int, uf_ibge: str, bim: int, ibge6: str) -> dict:
    return {"cmbAno": str(ano), "cmbUF": uf_ibge, "cmbPeriodo": str(PERIODO[bim]),
            "cmbMunicipio[]": ibge6, "BtConsultar": "Consultar"}


def parse_indicadores(html: str) -> dict[str, float]:
    """Linhas 'código | descrição | valor' -> {'3.2': 26.73, ...}."""
    out = {}
    for l in H.linhas(html):
        if l and l[0].replace(".", "").isdigit() and "." in l[0]:
            nums = H.numeros(l[1:])
            if nums:
                out[l[0]] = nums[-1]
    return out


def parse_rreo(html: str) -> dict[str, float | None]:
    ls = H.linhas(html)
    receita = H.achar(ls, "TOTAL DAS RECEITAS RESULTANTES DE IMPOSTOS")
    aplicado = H.achar(ls, "VALOR APLICADO EM ASPS")
    # receita: previsão inicial, atualizada, realizada, % -> realizada é a 3ª
    r = H.numeros(receita[1:]) if receita else []
    # aplicado: empenhado, liquidado, pago -> o indicador 3.2 usa o empenhado
    a = H.numeros(aplicado[1:]) if aplicado else []
    return {"receita_base": r[2] if len(r) >= 3 else None, "despesa_asps": a[0] if a else None}


class ColetorSIOPS(Coletor):
    fonte = "siops"

    def __init__(self, municipios, enviar=post):
        super().__init__(municipios)
        self._post = enviar
        self._uf = {m["ibge6"]: m["ibge7"][:2] for m in municipios}

    def disponiveis(self, hoje: date) -> list[tuple[str, str]]:
        """Último bimestre vencido, o anterior (reenvios) e o 6º do ano passado."""
        ano, bim = siops_esperado(hoje)
        alvos = {(ano, bim)}
        alvos.add((ano, bim - 1) if bim > 1 else (ano - 1, 6))
        alvos.add((hoje.year - 1, 6))
        comps = sorted(f"{a}{b:02d}" for a, b in alvos)
        return [(m["ibge6"], c) for m in self.municipios for c in comps]

    def baixar(self, escopo: str, competencia: str) -> Lote:
        ano, bim = int(competencia[:4]), int(competencia[4:])
        dados = corpo(ano, self._uf[escopo], bim, escopo)
        ind = parse_indicadores(self._post(f"{BASE}/consdetalhereenvio2.php", data=dados).content.decode("iso-8859-15"))
        lote = Lote()
        if "3.2" not in ind:
            # bimestre ainda não transmitido: nada a gravar (o alerta ALT-010 cuida do atraso)
            lote.status = "vazio"
            return lote
        rreo = parse_rreo(self._post(f"{BASE}/rel_LRF.php", data=dados,
                                     headers={"Referer": f"{BASE}/consleirespfiscal.php"}).content.decode("iso-8859-15"))
        lote.add("siops_indicador", ["ibge6", "ano", "bimestre", "indicador"], [{
            "ibge6": escopo, "ano": ano, "bimestre": bim, "indicador": "3.2", "valor": ind["3.2"],
            "receita_base": rreo["receita_base"], "despesa_asps": rreo["despesa_asps"], "transmitido_em": None,
        }])
        if "2.1" in ind:
            lote.add("siops_indicador", ["ibge6", "ano", "bimestre", "indicador"], [{
                "ibge6": escopo, "ano": ano, "bimestre": bim, "indicador": "2.1", "valor": ind["2.1"],
                "receita_base": None, "despesa_asps": None, "transmitido_em": None}])
        return lote

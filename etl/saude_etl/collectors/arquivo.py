"""Importador de arquivos para fontes sem API estável validada.

FNS (repasses), SIOPS, Relatório de Pagamento APS, produção APS e SISMAC publicam
consultas públicas cujas rotas de exportação ainda precisam ser validadas a partir
do servidor de produção. Até lá, o mesmo pipeline aceita o CSV exportado do portal
ou um arquivo colocado numa pasta monitorada (``ENTRADA_DIR``), com as colunas da
tabela de destino (modelos em ``docs/modelos``).

O job diário varre a pasta: arquivo novo ou alterado (hash diferente) é carregado,
com o mesmo upsert idempotente e o mesmo log dos coletores automáticos.
"""
from __future__ import annotations

import csv
import os
import re
from datetime import date
from pathlib import Path

from .base import Coletor, Lote

# fonte -> (tabela, chave natural, colunas numéricas)
DESTINOS: dict[str, tuple[str, list[str], set[str]]] = {
    "fns": ("fns_repasse", ["ibge6", "competencia", "bloco", "acao", "componente"], {"valor"}),
    "siops": ("siops_indicador", ["ibge6", "ano", "bimestre", "indicador"],
              {"ano", "bimestre", "valor", "receita_base", "despesa_asps"}),
    "aps_pag": ("aps_pagamento", ["ibge6", "competencia", "ine", "modalidade", "componente"],
                {"valor_pago", "valor_potencial"}),
    "aps_prod": ("aps_producao", ["ibge6", "competencia", "ine"], {"registros"}),
    "sismac": ("mac_teto", ["ibge6", "competencia"], {"teto_livre", "incentivos"}),
}

# nome do arquivo: {fonte}_{escopo}_{competencia}.csv  ex.: fns_MG_202612.csv
PADRAO = re.compile(r"^(?P<fonte>[a-z_]+?)_(?P<escopo>[A-Z]{2}|BR|\d{6})_(?P<comp>\d{6})\.csv$")


def _converter(v: str, numerico: bool):
    v = (v or "").strip()
    if not numerico:
        return v if v != "" else None
    if v == "":
        return None
    if "," in v:  # formato brasileiro 1.234,56
        v = v.replace(".", "").replace(",", ".")
    f = float(v)
    return int(f) if f.is_integer() and "." not in v else f


def ler_csv(caminho: Path, fonte: str, municipios: set[str]) -> list[dict]:
    tabela, chave, numericas = DESTINOS[fonte]
    with open(caminho, encoding="utf-8-sig", newline="") as fh:
        amostra = fh.read(2048)
        fh.seek(0)
        dialeto = csv.Sniffer().sniff(amostra, delimiters=";,")
        linhas = []
        for r in csv.DictReader(fh, dialect=dialeto):
            row = {k.strip(): _converter(v, k.strip() in numericas) for k, v in r.items() if k}
            ibge = str(row.get("ibge6") or "")[:6]
            if ibge not in municipios:
                continue
            row["ibge6"] = ibge
            for k in chave:  # chave nunca pode ser nula
                if row.get(k) is None:
                    row[k] = ""
            linhas.append(row)
    return linhas


class ColetorArquivo(Coletor):
    def __init__(self, municipios, fonte: str, pasta: str | None = None):
        super().__init__(municipios)
        if fonte not in DESTINOS:
            raise ValueError(f"fonte sem destino de arquivo: {fonte}")
        self.fonte = fonte
        self.pasta = Path(pasta or os.environ.get("ENTRADA_DIR", "entrada"))
        self._mapa: dict[tuple[str, str], Path] = {}

    def disponiveis(self, hoje: date) -> list[tuple[str, str]]:
        self._mapa = {}
        if not self.pasta.exists():
            return []
        for p in sorted(self.pasta.glob(f"{self.fonte}_*.csv")):
            m = PADRAO.match(p.name)
            if m and m["fonte"] == self.fonte:
                self._mapa[(m["escopo"], m["comp"])] = p
        return sorted(self._mapa)

    def baixar(self, escopo: str, competencia: str) -> Lote:
        tabela, chave, _ = DESTINOS[self.fonte]
        lote = Lote()
        lote.add(tabela, chave, ler_csv(self._mapa[(escopo, competencia)], self.fonte, self.ibge6))
        return lote

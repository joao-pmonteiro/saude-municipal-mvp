"""Emendas parlamentares (função Saúde) — API de dados do Portal da Transparência.

Documentação: https://api.portaldatransparencia.gov.br/swagger-ui/index.html
Exige chave gratuita (cadastro com gov.br) no cabeçalho ``chave-api-dados``,
lida da variável de ambiente PORTAL_TRANSPARENCIA_CHAVE.
"""
from __future__ import annotations

import os
import unicodedata
from datetime import date

from .base import Coletor, Lote
from .http import get_json

URL = "https://api.portaldatransparencia.gov.br/api-de-dados/emendas"


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return " ".join(s.upper().split())


def _valor(v) -> float:
    if v in (None, ""):
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    return float(str(v).replace(".", "").replace(",", "."))


def parse_emendas(itens: list[dict], municipios: list[dict], ano: int) -> list[dict]:
    por_nome = {f"{_norm(m['nome'])} - {m['uf']}": m["ibge6"] for m in municipios}
    out = []
    for e in itens:
        if _norm(e.get("funcao", "")) != "SAUDE":
            continue
        ibge6 = por_nome.get(_norm(e.get("localidadeDoGasto", "")))
        if not ibge6:
            continue
        out.append({
            "codigo": str(e["codigoEmenda"]),
            "ibge6": ibge6,
            "ano": ano,
            "autor": e.get("nomeAutor") or e.get("autor"),
            "tipo": e.get("tipoEmenda"),
            "funcao": e.get("funcao"),
            "empenhado": _valor(e.get("valorEmpenhado")),
            "liquidado": _valor(e.get("valorLiquidado")),
            "pago": _valor(e.get("valorPago")),
        })
    return out


class ColetorEmendas(Coletor):
    fonte = "emendas"

    def __init__(self, municipios, fetch=None):
        super().__init__(municipios)
        self._fetch = fetch or self._fetch_api

    @staticmethod
    def _fetch_api(ano: int) -> list[dict]:
        chave = os.environ.get("PORTAL_TRANSPARENCIA_CHAVE")
        if not chave:
            raise RuntimeError("defina PORTAL_TRANSPARENCIA_CHAVE para coletar emendas")
        itens, pagina = [], 1
        while True:
            lote = get_json(URL, params={"ano": ano, "pagina": pagina},
                            headers={"chave-api-dados": chave, "Accept": "application/json"})
            if not lote:
                break
            itens.extend(lote)
            pagina += 1
        return itens

    def disponiveis(self, hoje: date) -> list[tuple[str, str]]:
        # fonte diária: sempre reconsulta o ano corrente (e o anterior em janeiro)
        anos = [hoje.year] + ([hoje.year - 1] if hoje.month == 1 else [])
        return [("BR", f"{a}00") for a in anos]

    def baixar(self, escopo: str, competencia: str) -> Lote:
        ano = int(competencia[:4])
        lote = Lote()
        lote.add("emenda", ["codigo"], parse_emendas(self._fetch(ano), self.municipios, ano))
        return lote

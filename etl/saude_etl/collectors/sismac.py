"""SISMAC — teto financeiro MAC por município (sismac.saude.gov.br), sem autenticação.

A página é JSF/PrimeFaces e exige sessão: GET para obter cookie e ViewState, POST ajax de
``itemSelect`` no autocomplete do município e POST da ação de pesquisa com ``render=@all``.
Validado em 15/12/2026 (Ubá/MG): o Quadro 1 traz os valores anuais "Sem Incentivos",
"Incentivos" e o teto total.

Os ids dos componentes são descobertos no HTML (terminam em ``filtroPesquisaMunicipio`` e
``acaoPesquisarFiltroMunicipio``), para não quebrar se o prefixo do formulário mudar.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date

import httpx

from .base import Coletor, Lote
from .http import HEADERS

URL = "https://sismac.saude.gov.br/teto_financeiro_detalhado"
AJAX = {"Faces-Request": "partial/ajax", "X-Requested-With": "XMLHttpRequest",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"}

RE_VS = re.compile(r'name="javax\.faces\.ViewState"[^>]*value="([^"]+)"|'
                   r'<update id="[^"]*javax\.faces\.ViewState[^"]*"><!\[CDATA\[(.*?)\]\]>', re.S)
RE_CDATA = re.compile(r"<!\[CDATA\[(.*?)\]\]>", re.S)
VALOR = r"(?:R\$)?\s*(-?[\d.]+,\d{2})"


def view_state(txt: str) -> str | None:
    m = RE_VS.search(txt)
    return (m.group(1) or m.group(2)) if m else None


def ids(pagina: str) -> dict:
    """Descobre o id do formulário, do autocomplete do município e do botão de pesquisa."""
    def achar(sufixo: str) -> str | None:
        m = re.search(r'id="([^"]*' + sufixo + r')(?:_input)?"', pagina)
        return m.group(1) if m else None
    auto = achar("filtroPesquisaMunicipio")
    botao = achar("acaoPesquisarFiltroMunicipio")
    # os ids não têm o prefixo do formulário (prependId=false): o formulário é o <form> que
    # contém o autocomplete, isto é, o último aberto antes dele no HTML
    form = None
    alvo = pagina.find(f'id="{auto}') if auto else -1
    for m in re.finditer(r'<form\b[^>]*\bid="([^"]+)"', pagina):
        if alvo < 0 or m.start() > alvo:
            break
        form = m.group(1)
    if form is None and auto and ":" in auto:
        form = auto.split(":")[0]
    return {"form": form, "auto": auto, "botao": botao}


def texto(resposta: str) -> str:
    partes = RE_CDATA.findall(resposta) or [resposta]
    t = re.sub(r"<[^>]+>", " ", " ".join(partes))
    return " ".join(htmllib.unescape(t).split())


def _br(v: str) -> float:
    return float(v.replace(".", "").replace(",", "."))


def parse_quadro1(resposta: str) -> dict[str, float | None]:
    t = texto(resposta)
    sem = re.search(r"Sem Incentivos?\s*:?\s*" + VALOR, t, re.I)
    inc = re.search(r"(?<!Sem )Incentivos?\s*:?\s*" + VALOR, t, re.I)
    teto = re.search(r"Teto(?: Financeiro)?(?: MAC)?(?: Total)?\s*:?\s*" + VALOR, t, re.I)
    out = {"sem_incentivos": _br(sem.group(1)) if sem else None,
           "incentivos": _br(inc.group(1)) if inc else None,
           "teto_total": _br(teto.group(1)) if teto else None}
    if out["teto_total"] is None and None not in (out["sem_incentivos"], out["incentivos"]):
        out["teto_total"] = round(out["sem_incentivos"] + out["incentivos"], 2)
    return out


def consultar(ibge6: str, client: httpx.Client | None = None) -> str:
    """Executa o fluxo JSF e devolve a resposta parcial com o quadro do município."""
    proprio = client is None
    client = client or httpx.Client(headers=HEADERS, timeout=120, follow_redirects=True)
    try:
        pagina = client.get(URL).text
        vs, i = view_state(pagina), ids(pagina)
        if not (vs and i["auto"] and i["botao"]):
            raise RuntimeError("SISMAC: formulário não reconhecido (ViewState ou ids ausentes)")
        base = {i["form"]: i["form"], f"{i['auto']}_input": ibge6, f"{i['auto']}_hinput": ibge6}
        r1 = client.post(URL, headers=AJAX, data={
            **base, "javax.faces.partial.ajax": "true", "javax.faces.source": i["auto"],
            "javax.faces.partial.execute": i["auto"], "javax.faces.behavior.event": "itemSelect",
            "javax.faces.partial.event": "itemSelect", f"{i['auto']}_itemSelect": ibge6,
            "javax.faces.ViewState": vs})
        r1.raise_for_status()
        vs = view_state(r1.text) or vs
        r2 = client.post(URL, headers=AJAX, data={
            **base, "javax.faces.partial.ajax": "true", "javax.faces.source": i["botao"],
            "javax.faces.partial.execute": "@all", "javax.faces.partial.render": "@all",
            i["botao"]: i["botao"], "javax.faces.ViewState": vs})
        r2.raise_for_status()
        return r2.text
    finally:
        if proprio:
            client.close()


class ColetorSISMAC(Coletor):
    fonte = "sismac"

    def __init__(self, municipios, consulta=consultar):
        super().__init__(municipios)
        self._consulta = consulta
        self._hoje: date | None = None

    def disponiveis(self, hoje: date) -> list[tuple[str, str]]:
        # o teto muda por portaria a qualquer momento: consulta diária, grava só se mudar
        self._hoje = hoje
        return [(m["ibge6"], f"{hoje.year}{hoje.month:02d}") for m in self.municipios]

    def baixar(self, escopo: str, competencia: str) -> Lote:
        q = parse_quadro1(self._consulta(escopo))
        lote = Lote(ignorar_no_hash={"data_ref"})
        if q["teto_total"] is None:
            lote.status = "vazio"
            return lote
        lote.add("mac_teto_anual", ["ibge6", "ano", "data_ref"], [{
            "ibge6": escopo, "ano": int(competencia[:4]), "data_ref": self._hoje or date.today(), **q}])
        lote.add("mac_teto", ["ibge6", "competencia"], [{
            "ibge6": escopo, "competencia": competencia,
            "teto_livre": round((q["sem_incentivos"] if q["sem_incentivos"] is not None else q["teto_total"]) / 12, 2),
            "incentivos": round((q["incentivos"] or 0) / 12, 2)}])
        return lote

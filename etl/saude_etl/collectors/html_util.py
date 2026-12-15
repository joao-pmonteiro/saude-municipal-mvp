"""Leitura de tabelas HTML simples (portais PHP/JSF do governo) sem dependências externas."""
from __future__ import annotations

import re
from html.parser import HTMLParser


class _Tabelas(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.linhas: list[list[str]] = []
        self._linha: list[str] | None = None
        self._celula: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._linha = []
        elif tag in ("td", "th") and self._linha is not None:
            self._celula = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._celula is not None and self._linha is not None:
            self._linha.append(" ".join("".join(self._celula).split()))
            self._celula = None
        elif tag == "tr" and self._linha is not None:
            if any(self._linha):
                self.linhas.append(self._linha)
            self._linha = None

    def handle_data(self, data):
        if self._celula is not None:
            self._celula.append(data)


def linhas(html: str) -> list[list[str]]:
    p = _Tabelas()
    p.feed(html)
    return p.linhas


NUM = re.compile(r"^-?[\d.]+(,\d+)?$")


def numero_br(txt: str) -> float | None:
    t = txt.replace("R$", "").replace("%", "").strip()
    if not NUM.match(t):
        return None
    return float(t.replace(".", "").replace(",", "."))


def numeros(celulas: list[str]) -> list[float]:
    return [n for n in (numero_br(c) for c in celulas) if n is not None]


SINAL = re.compile(r"^\(\s*[=+\-]\s*\)\s*")


def achar(linhas_: list[list[str]], comeca: str) -> list[str] | None:
    """Primeira linha cuja 1ª célula começa com ``comeca`` (ignora marcadores "(=)", "(-)", "(+)")."""
    alvo = comeca.upper()
    for l in linhas_:
        if l and SINAL.sub("", l[0]).upper().startswith(alvo):
            return l
    return None

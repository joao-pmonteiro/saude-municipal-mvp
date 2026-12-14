"""Utilitários de competência (AAAAMM)."""
from __future__ import annotations

from datetime import date


def to_comp(d: date) -> str:
    return f"{d.year:04d}{d.month:02d}"


def shift(comp: str, months: int) -> str:
    y, m = int(comp[:4]), int(comp[4:])
    idx = y * 12 + (m - 1) + months
    return f"{idx // 12:04d}{idx % 12 + 1:02d}"


def candidates(today: date, lag_max: int = 4) -> list[str]:
    """Competências que podem ter sido publicadas recentemente, da mais nova para a mais antiga.

    SIA/SIH saem com ~2 meses de defasagem e são republicadas; olhamos uma janela.
    """
    base = to_comp(today)
    return [shift(base, -i) for i in range(0, lag_max + 1)]


def yymm(comp: str) -> str:
    """Formato usado nos nomes de arquivo do DATASUS: AAMM."""
    return comp[2:]


def bimestre_de(comp: str) -> int:
    return (int(comp[4:]) - 1) // 2 + 1

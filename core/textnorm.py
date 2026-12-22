"""Title normalisation used for de-duplication and search."""
from __future__ import annotations

import re
import unicodedata

_MARKS = re.compile(r"[\u2122\u00ae\u00a9]")
_NON_ALNUM = re.compile(r"[^0-9a-z\u0600-\u06ff]+")
_ROMAN = {" ii": " 2", " iii": " 3", " iv": " 4", " v": " 5", " vi": " 6", " vii": " 7", " viii": " 8"}
# Suffixes that do not make a different game for de-duplication purposes.
_EDITION = re.compile(
    r"\b(game of the year|goty|definitive|standard|deluxe|complete|enhanced|remastered|"
    r"ultimate|digital|anniversary|director'?s cut)\s+edition\b|\b(goty)\b"
)


def normalize_title(title: str) -> str:
    """Key used to detect the same game coming from two platforms."""
    t = unicodedata.normalize("NFKC", _MARKS.sub("", title or "")).lower()
    t = t.replace("&", " and ")
    t = _EDITION.sub(" ", t)
    t = " " + _NON_ALNUM.sub(" ", t).strip()
    for k, v in _ROMAN.items():
        if t.endswith(k):
            t = t[: -len(k)] + v
    return _NON_ALNUM.sub("", t)


def search_text(title: str) -> str:
    return unicodedata.normalize("NFKC", _MARKS.sub("", title or "")).lower()

"""Fast in-memory search/filter over the library.

Query syntax (combinable, case-insensitive):
  plain words        -> match title, platform name or category
  platform:steam     -> platform filter (also p:steam)
  cat:fps            -> category / collection filter (also c:fps)
  installed / is:installed, notinstalled, fav / is:fav
"""
from __future__ import annotations

from dataclasses import dataclass, field

from core.textnorm import search_text
from integrations import catalog


@dataclass
class Query:
    words: list = field(default_factory=list)
    platforms: list = field(default_factory=list)
    cats: list = field(default_factory=list)
    installed: bool | None = None
    favorite: bool = False


def parse(text: str) -> Query:
    q = Query()
    for tok in search_text(text).split():
        if ":" in tok:
            k, _, v = tok.partition(":")
            if k in ("platform", "p") and v:
                q.platforms.append(v)
                continue
            if k in ("cat", "c", "collection") and v:
                q.cats.append(v)
                continue
            if k == "is" and v:
                tok = v
        if tok in ("installed", "inst"):
            q.installed = True
        elif tok in ("notinstalled", "uninstalled"):
            q.installed = False
        elif tok in ("fav", "favorite", "favorites", "favourite"):
            q.favorite = True
        else:
            q.words.append(tok)
    return q


class SearchIndex:
    def __init__(self, games: list):
        self.games = games
        self._hay = {}
        for g in games:
            plats = " ".join(f"{s.source} {catalog.display_name(s.source)}" for s in g.sources)
            self._hay[g.id] = (search_text(g.title), search_text(plats), search_text(" ".join(g.categories)))

    def search(self, text: str, limit: int | None = None) -> list:
        q = parse(text)
        out = []
        for g in self.games:
            title, plats, cats = self._hay[g.id]
            if q.installed is not None and g.installed != q.installed:
                continue
            if q.favorite and not g.favorite:
                continue
            if q.platforms and not any(p in plats for p in q.platforms):
                continue
            if q.cats and not any(c in cats for c in q.cats):
                continue
            score = 0
            ok = True
            words = title.split()
            for w in q.words:
                if title.startswith(w):
                    score += 4
                elif w in words:
                    score += 3.5
                elif any(x.startswith(w) for x in words):
                    score += 3
                elif w in title:
                    score += 2
                elif w in plats or w in cats:
                    score += 1
                else:
                    ok = False
                    break
            if ok:
                out.append((score, g))
        out.sort(key=lambda x: (-x[0], x[1].title.lower()))
        res = [g for _, g in out]
        return res[:limit] if limit else res

"""Minimal parser for Valve's text KeyValues (VDF / ACF) format."""
from __future__ import annotations


class CaseDict(dict):
    """dict with case-insensitive lookup helpers (Valve files are inconsistent in casing)."""

    def iget(self, key, default=None):
        if key in self:
            return self[key]
        kl = key.lower()
        for k, v in self.items():
            if k.lower() == kl:
                return v
        return default

    def ipath(self, *keys, default=None):
        node = self
        for k in keys:
            if not isinstance(node, CaseDict):
                return default
            node = node.iget(k)
            if node is None:
                return default
        return node


def _tokens(text: str):
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in " \t\r\n":
            i += 1
        elif c == "/" and i + 1 < n and text[i + 1] == "/":
            while i < n and text[i] != "\n":
                i += 1
        elif c in "{}":
            yield c
            i += 1
        elif c == "[":  # conditional like [$WIN32] - ignored
            while i < n and text[i] != "]":
                i += 1
            i += 1
        elif c == '"':
            i += 1
            buf = []
            while i < n and text[i] != '"':
                if text[i] == "\\" and i + 1 < n:
                    nxt = text[i + 1]
                    buf.append({"n": "\n", "t": "\t", "\\": "\\", '"': '"'}.get(nxt, "\\" + nxt))
                    i += 2
                    continue
                buf.append(text[i])
                i += 1
            i += 1
            yield ("s", "".join(buf))
        else:
            start = i
            while i < n and text[i] not in ' \t\r\n{}"':
                i += 1
            yield ("s", text[start:i])


def loads(text: str) -> CaseDict:
    root = CaseDict()
    stack = [root]
    key = None
    for tok in _tokens(text):
        if tok == "{":
            child = CaseDict()
            stack[-1][key if key is not None else ""] = child
            stack.append(child)
            key = None
        elif tok == "}":
            if len(stack) > 1:
                stack.pop()
            key = None
        else:
            val = tok[1]
            if key is None:
                key = val
            else:
                stack[-1][key] = val
                key = None
    return root


def load_file(path) -> CaseDict:
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return loads(fh.read())

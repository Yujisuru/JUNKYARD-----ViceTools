"""The YAML that mods for Cyberpunk 2077 say their items' names in (TweakXL's .yaml, ArchiveXL's .xl): lists, tables, anchors, tags and text.
Everything comes out as text. A line that isn't understood is passed over: these files are written by hand, and one slip mustn't cost all names.
Nothing in a file can run anything, or grow it: an alias gives the same object again."""
from __future__ import annotations

import re

DEEP, MOST = 40, 200_000  # how far lists go into each other; how many values one file can have
_KEY = re.compile(r"""("(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^\s"'\[\]{}#,&*|>%@`-][^#]*?|-[^\s#][^#]*?)\s*:(?=\s|$)\s*(.*)$""")


class _Reader:
    def __init__(self, text: str):
        self.raw = text.replace("\t", "  ").replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff").split("\n")
        self.at, self.anchors, self.left = 0, {}, MOST

    # --- lines ---------------------------------------------------------------------------------------------------------

    def peek(self):
        """(how far in the next line is, what it says), or None at the end."""
        while self.at < len(self.raw):
            line = _bare(self.raw[self.at])
            if line.strip() and not line.startswith(("---", "%", "...")):
                return len(line) - len(line.lstrip(" ")), line.strip()
            self.at += 1
        return None

    def block(self, least: int, deep: int = 0):
        """The table, list or text that begins at the next line, if that is at least `least` in."""
        p = self.peek()
        if p is None or p[0] < least or deep > DEEP:
            return ""
        far, line = p
        if line == "-" or line.startswith("- "):
            return self.list_(far, deep)
        if _KEY.match(line):
            return self.table(far, deep)
        self.at += 1
        return self.value(line, far, deep)

    def list_(self, far: int, deep: int) -> list:
        out = []
        while (p := self.peek()) and p[0] == far and (p[1] == "-" or p[1].startswith("- ")) and self.left > 0:
            self.left -= 1
            rest = p[1][1:].lstrip()
            if not rest:
                self.at += 1
                out.append(self.block(far + 1, deep + 1))
                continue
            inner = far + len(p[1]) - len(rest)
            if rest == "-" or rest.startswith("- ") or _KEY.match(rest) and rest[0] not in "{[&*!|>":  # a list or a table that begins on the dash's own line
                self.raw[self.at] = " " * inner + rest
                out.append(self.block(inner, deep + 1))
            else:
                self.at += 1
                out.append(self.value(rest, far, deep))
        return out

    def table(self, far: int, deep: int) -> dict:
        out: dict = {}
        while (p := self.peek()) and p[0] >= far and self.left > 0:
            self.left -= 1
            m = _KEY.match(p[1]) if p[0] == far else None
            if m is None:
                if p[0] == far and (p[1] == "-" or p[1].startswith("- ")):
                    break
                self.at += 1  # not understood
                continue
            self.at += 1
            v = self.value(m.group(2), far, deep, True)
            k = _text(m.group(1))
            if k == "<<":
                for d in v if isinstance(v, list) else [v]:
                    if isinstance(d, dict):
                        out = {**d, **out}
            else:
                out[k] = v
        return out

    # --- values --------------------------------------------------------------------------------------------------------

    def value(self, s: str, far: int, deep: int, of_key: bool = False):
        s, name = s.strip(), ""
        while s[:1] in ("&", "!"):  # its name for later, or its kind
            head, _, s = s.partition(" ")
            name, s = head[1:] if head[0] == "&" else name, s.strip()
        if s[:1] == "*" and re.fullmatch(r"\*[\w.-]+", s) and s[1:] in self.anchors:
            return self.anchors[s[1:]]
        if not s:
            p = self.peek()
            v = self.block(p[0], deep + 1) if p and (p[0] > far or of_key and p[0] == far and (p[1] == "-" or p[1].startswith("- "))) else ""
        elif re.fullmatch(r"[|>][+-]?\d?[+-]?", s):
            v = self.folded(s[0] == "|", far)
        elif s[0] in "{[":
            while not _closed(s) and self.at < len(self.raw):
                s, self.at = s + " " + _bare(self.raw[self.at]).strip(), self.at + 1
                if len(s) > 1 << 18:
                    return ""
            v = self.flow(s, 0, deep)[0]
        else:
            if s[0] in "\"'":
                while not _quoted(s) and self.at < len(self.raw) and len(s) < 1 << 14:
                    s, self.at = s + " " + self.raw[self.at].strip(), self.at + 1
            else:
                while (p := self.peek()) and p[0] > far and not _KEY.match(p[1]) and not p[1].startswith("- "):  # goes on in the next line
                    s, self.at = s + " " + p[1], self.at + 1
            v = _text(s)
        if name:
            self.anchors[name] = v
        return v

    def folded(self, keep: bool, far: int) -> str:
        rows = []
        while self.at < len(self.raw) and (not self.raw[self.at].strip() or len(self.raw[self.at]) - len(self.raw[self.at].lstrip(" ")) > far):
            rows.append(self.raw[self.at])
            self.at += 1
        cut = min((len(r) - len(r.lstrip(" ")) for r in rows if r.strip()), default=0)
        return ("\n" if keep else " ").join(r[cut:].rstrip() for r in rows).strip()

    def flow(self, s: str, i: int, deep: int):
        """{a: b, c: [d, e]} from place i -> (value, the place after it)"""
        shut = "}" if s[i] == "{" else "]"
        table, rows, i = {}, [], i + 1
        while i < len(s) and self.left > 0 and deep <= DEEP:
            self.left -= 1
            while i < len(s) and s[i] in " ,":
                i += 1
            if i >= len(s) or s[i] == shut:
                return (table if shut == "}" else rows), i + 1
            v, i = self.bit(s, i, deep, shut == "}")
            while i < len(s) and s[i] == " ":
                i += 1
            if shut == "}" and i < len(s) and s[i] == ":":
                i += 1
                while i < len(s) and s[i] == " ":
                    i += 1
                w, i = self.bit(s, i, deep, False) if i < len(s) and s[i] not in ",}" else ("", i)
                table[str(v)] = w
            elif shut == "}":
                table[str(v)] = ""
            else:
                rows.append(v)
            while i < len(s) and s[i] not in "," + shut:  # not understood
                i += 1
        return (table if shut == "}" else rows), len(s)

    def bit(self, s: str, i: int, deep: int, key: bool):
        if s[i] in "{[":
            return self.flow(s, i, deep + 1)
        if s[i] in "\"'":
            j = i + 1
            while j < len(s) and (s[j] != s[i] or s[i] == "'" and s[j + 1:j + 2] == "'"):
                j += 2 if s[j] == "\\" and s[i] == '"' or s[j] == "'" == s[i] else 1
            return _text(s[i:j + 1]), j + 1
        j = i
        while j < len(s) and s[j] not in ",{}[]" and not (s[j] == ":" and (key and s[j + 1:j + 2] in ("", " ") )):
            j += 2 if s.startswith("$(", j) else 1
        t = s[i:j].strip()
        if t[:1] == "!":
            t = t.partition(" ")[2].strip()
        if t[:1] == "*" and t[1:] in self.anchors:
            return self.anchors[t[1:]], j
        return t, max(j, i + 1) if not t else j


def _bare(line: str) -> str:
    """Without its comment."""
    if "#" not in line:
        return line.rstrip()
    q = ""
    for i, c in enumerate(line):
        if q:
            q = "" if c == q and (q == "'" or line[i - 1] != "\\") else q
        elif c in "\"'" and (not i or line[i - 1] in " ,[{:"):
            q = c
        elif c == "#" and (not i or line[i - 1] == " "):
            return line[:i].rstrip()
    return line.rstrip()


def _closed(s: str) -> bool:
    n, q = 0, ""
    for i, c in enumerate(s):
        if q:
            q = "" if c == q else q
        elif c in "\"'" and s[i - 1] in " ,[{:":
            q = c
        else:
            n += (c in "{[") - (c in "}]")
    return n <= 0


def _quoted(s: str) -> bool:
    return len(s) > 1 and bool(re.fullmatch(r"\"(?:[^\"\\]|\\.)*\"|'(?:[^']|'')*'", s))


def _text(s: str) -> str:
    s = s.strip()
    if _quoted(s):
        if s[0] == "'":
            return s[1:-1].replace("''", "'")
        say = {"n": "\n", "t": " ", '"': '"', "\\": "\\", "/": "/", " ": " ", "0": "", "r": ""}
        return re.sub(r"\\(?:u([0-9a-fA-F]{4})|x([0-9a-fA-F]{2})|(.))", lambda m: chr(int(m.group(1) or m.group(2), 16)) if m.group(1) or m.group(2) else say.get(m.group(3), m.group(3)), s[1:-1])
    return s


def load(text: str):
    """A file's table (or list)."""
    r = _Reader(text)
    out = r.block(0)
    while isinstance(out, dict) and r.peek() and r.left > 0:  # what follows a slip
        at = r.at
        more = r.block(0)
        if isinstance(more, dict):
            out = {**out, **more}
        if r.at == at:
            r.at += 1
    return out

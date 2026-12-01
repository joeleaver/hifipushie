"""The one rule for "does this text name it?", used for every kind of name: stages, scene_cache keys, maps, cloth jobs,
state files, and the models in approved.json.

A known name counts when it occurs in the text, at any start, whatever precedes or follows it. Where a name ends (or
begins) can't be told from a text: a pickle puts a letter straight after it, an array of text its next item, a person
"-based" or "_final.png". So `_g3_tess2` in a text holds `_g3_tess` too, and tess is held by "tess2" in approved.json:
both stay. A name of under SHORT characters would occur in nearly any text, so it has to stand by itself there, with no
letter or digit on either side ("_" and "-" may be): only models and rt/ meshes can be as short (every key, stage,
map and job name is longer). Each question is one search of all the pieces joined (and of the stages' own pieces only
where it occurs there), not one per piece."""

from __future__ import annotations

import bisect
import re

SHORT = 4


def occurs(name: str, text: str) -> bool:
    return next(_at(name, text), None) is not None


def _at(name: str, text: str):
    """Where name occurs in text (a short one: standing by itself)."""
    if len(name) >= SHORT:
        i = text.find(name)
        while i >= 0:
            yield i
            i = text.find(name, i + 1)
    elif name:
        yield from (m.start() for m in re.finditer(rf"(?<![^\W_]){re.escape(name)}(?![^\W_])", text))


class Refs(set):
    """Every piece of text that could hold a name of ours (disk_names), of all files; and a stage's pieces that hold its
    own name in files of its own folder (`mine`), which count for every name but its own."""

    def __init__(self, pieces=()):
        super().__init__(pieces)
        self.own: dict = {}
        self._all = self._mine = None

    def mine(self, stage: str, pieces) -> None:
        self.own.setdefault(stage, set()).update(pieces)
        self._mine = None

    def _text(self) -> str:
        if self._all is None or self._all[0] != len(self):  # (pieces are only ever added)
            self._all = len(self), "\n".join(self)  # (a line: no name holds one, so none is made of two pieces)
        return self._all[1]

    def _owned(self) -> tuple:
        """(all stages' own pieces as one text, where each stage's begin, the stages in that order)."""
        if self._mine is None:
            starts, stages, parts, at = [], [], [], 0
            for k, v in self.own.items():
                t = "\n".join(v) + "\n"
                starts.append(at)
                stages.append(k)
                parts.append(t)
                at += len(t)
            self._mine = "".join(parts), starts, stages
        return self._mine

    def hold(self, name: str) -> bool:
        if occurs(name, self._text()):
            return True
        text, starts, stages = self._owned()
        return any(stages[bisect.bisect_right(starts, i) - 1] != name for i in _at(name, text))


def mentions(refs, name: str) -> bool:
    return (refs if isinstance(refs, Refs) else Refs(refs)).hold(name)


class Words:
    """The text of approved.json files: `name in words`."""

    def __init__(self, text: str = ""):
        self.text = text

    def __contains__(self, name: str) -> bool:
        return occurs(name, self.text)

"""Small spoken-style clean-ups applied to every sentence before it is spoken.

Language models love to call the caller "sir"/"madam" in every sentence and to stack "అండి"/"जी" on each clause.
Real people don't: this keeps at most one sir/madam every few turns and one polite particle per turn.
"""
from __future__ import annotations

import re

_SIR_MADAM = r"sir|madam|ma'?am|mam|सर|मैडम|मैम|సార్|సర్|మేడమ్|మేడం|ಸರ್|ಮೇಡಂ|ಮೇಡಮ್"
_L = r"\w\u0900-\u0963\u0966-\u0dff"  # letters of the Indian scripts, minus the danda (।)
_SIR_RE = re.compile(r"(?:,\s*)?(?<![" + _L + r"])(?:" + _SIR_MADAM + r")(?![" + _L + r"])\s*,?", re.IGNORECASE)
_PARTICLE = r"అండి|జీ|ji|जी|andi"
_PARTICLE_RE = re.compile(r"(?:,\s*)?(?<![" + _L + r"])(?:" + _PARTICLE + r")(?![" + _L + r"])", re.IGNORECASE)
_WRONG_IN_KANNADA = re.compile(r"\s*ಅಂಡಿ,?")  # Telugu "andi" written in Kannada script


def _tidy(s: str) -> str:
    s = re.sub(r"\s+([,.!?।])", r"\1", s)
    s = re.sub(r",\s*([.!?।])", r"\1", s)
    s = re.sub(r"^\s*,\s*", "", s)
    return re.sub(r"\s{2,}", " ", s).strip()


class Naturalizer:
    def __init__(self, sir_every_turns: int = 6):
        self.sir_every = sir_every_turns
        self._turn = 0
        self._last_sir_turn = -99
        self._particle_used = False

    def new_turn(self) -> None:
        self._turn += 1
        self._particle_used = False

    def clean(self, sentence: str) -> str:
        out = _WRONG_IN_KANNADA.sub("", sentence)

        def sir(m: re.Match) -> str:
            if self._turn - self._last_sir_turn >= self.sir_every:
                self._last_sir_turn = self._turn
                return m.group(0)
            g = m.group(0)
            return ", " if g.rstrip().endswith(",") and not g.lstrip().startswith(",") and m.start() > 0 else " "

        out = _SIR_RE.sub(sir, out)

        def particle(m: re.Match) -> str:
            if not self._particle_used:
                self._particle_used = True
                return m.group(0)
            return ""

        out = _PARTICLE_RE.sub(particle, out)
        out = _tidy(out)
        if out and sentence.strip()[:1].isupper() and out[:1].islower():
            out = out[0].upper() + out[1:]
        return out or sentence.strip()

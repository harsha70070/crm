"""Small spoken-style clean-ups applied to every sentence before it is spoken.

Language models love to call the caller "sir"/"madam" in every sentence and to stack "అండి"/"जी" on each clause.
Real people don't: this drops sir/madam and keeps one polite particle per turn.
"""
from __future__ import annotations

import re

_SIR_MADAM = r"sir|madam|சார்|மேடம்|ma'?am|mam|सर|मैडम|मैम|సార్|సర్|మేడమ్|మేడం|ಸರ್|ಮೇಡಂ|ಮೇಡಮ್"
_L = r"\w\u0900-\u0963\u0966-\u0dff"  # letters of the Indian scripts, minus the danda (।)
_SIR_RE = re.compile(r"(?:,\s*)?(?<![" + _L + r"])(?:" + _SIR_MADAM + r")(?![" + _L + r"])\s*,?", re.IGNORECASE)
_PARTICLE = r"అండి|జీ|ji|जी|andi"
_PARTICLE_RE = re.compile(r"(?:,\s*)?(?<![" + _L + r"])(?:" + _PARTICLE + r")(?![" + _L + r"])", re.IGNORECASE)
_WRONG_IN_KANNADA = re.compile(r"\s*ಅಂಡಿ,?")  # Telugu "andi" written in Kannada script


_EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200d]")
_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_SPOKEN = [  # written shorthand -> how people say it
    (re.compile(r"(\d)\s*/\s*(\d)\s*BHK", re.I), r"\1 or \2 BHK"),
    (re.compile(r"(?<=\d)\s*Cr\b", re.I), " crore"), (re.compile(r"(?<=\d)\s*(L|Lac|Lacs|Lakhs?)\b", re.I), " lakh"),
    (re.compile(r"\bsq\.?\s*ft\b", re.I), "square feet"), (re.compile(r"\bsq\.?\s*(yds?|yards?)\b", re.I), "square yards"),
    (re.compile(r"\be\.g\.,?", re.I), "for example"), (re.compile(r"\bapprox\.?", re.I), "about"),
    (re.compile(r"\s&\s"), " and "),
]
_RANGE_WORD = {"te": " నుండి ", "hi": " से ", "kn": " ರಿಂದ ", "ta": " முதல் ", "en": " to "}


def spoken_text(s: str, female: bool = True) -> str:
    """Remove what can't be spoken (markdown, list markers, emojis, links) and expand written shorthand."""
    from app.voice.languages import detect_script_language

    s = re.sub(r"^\s*(great|good|excellent|nice) question[!.,]?\s*", "", s, flags=re.I)
    s = re.sub(r"^\s*(thank you|thanks) for (your patience|asking)[!.,]?\s*", "", s, flags=re.I)
    s = _URL_RE.sub("", s)
    s = _EMOJI_RE.sub("", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)                         # [text](link)
    lines = []
    for line in s.split("\n"):
        line = re.sub(r"^\s*(?:[-*•▪●]|\d{1,2}[.)])\s+", "", line).strip()  # list markers
        if line:
            lines.append(line)
    s = ""
    for line in lines:  # list items become a spoken list: "A, B, C"
        s = line if not s else (s + (" " if s[-1] in ".!?।:" else ", ") + line)
    s = re.sub(r"(?<=[:,;])\s*\d{1,2}[.)]\s+", " ", s)                       # "projects: 1. A, 2. B"
    s = re.sub(r"[*_`#>]+", "", s)                                        # markdown
    for rx, rep in _SPOKEN:
        s = rx.sub(rep, s)
    from app.voice.languages import _word_script

    indic = [c for c in (_word_script(w) for w in s.split()) if c]
    lang = detect_script_language(s) or (max(set(indic), key=indic.count) if indic else "en")
    s = re.sub(r"(?<=\d)\s*[-–]\s*(?=\d)", _RANGE_WORD.get(lang, " to "), s)
    return fix_grammar(s, lang, female)


# Priya is a woman. Hindi marks the speaker's gender on the verb, and AI models often slip into the masculine.
# These endings only ever describe "I" (हूँ is first person singular; -ऊँगा is "I will"), so they are safe to fix.
_HI_FEMININE = [
    (re.compile(r"(\S+)ता(\s+)(हूँ|हूं)"), r"\1ती\2\3"),              # करता हूँ -> करती हूँ
    (re.compile(r"(\S+)ता(\s+)(नहीं\s+)?(हूँ|हूं)"), r"\1ती\2\3\4"),
    (re.compile(r"(?<=\s)रहा(\s+)(हूँ|हूं)"), r"रही\1\2"),         # बता रहा हूँ -> बता रही हूँ
    (re.compile(r"(?<=\s)(गया|आया|हुआ)(\s+)(हूँ|हूं)"), lambda m: {"गया": "गई", "आया": "आई", "हुआ": "हुई"}[m.group(1)] + m.group(2) + m.group(3)),
    (re.compile(r"(ूँ|ूं|ऊँ|ऊं)गा(?=\W|$)"), r"\1गी"),                      # भेजूँगा -> भेजूँगी
    (re.compile(r"(मैं(?:\s+\S+){0,3}?\s+)(समझ|आ|जा|भूल|पहुँच|पहुंच)\s+गया(?=\W|$)"), r"\1\2 गई"),  # मैं समझ गया -> गई
    (re.compile(r"(मैं(?:\s+\S+){0,4}?\s+)रहा(\s+)था(?=\W|$)"), r"\1रही\2थी"),
    (re.compile(r"(मैं(?:\s+\S+){0,4}?\s+)(\S+)(ता|रहा)(\s+)था(?=\W|$)"),
     lambda m: m.group(1) + m.group(2) + ("ती" if m.group(3) == "ता" else "रही") + m.group(4) + "थी"),
]
# English-style honorifics or other languages' particles that slip into the wrong language.
# "మాది" / "ನಮ್ಮದು" mean "ours" (end of a sentence: "ఆ project మాది"). Before a noun or "దగ్గర" it must be "మా"/"ನಮ್ಮ":
# "మాది దగ్గర plots ఉన్నాయి" -> "మా దగ్గర plots ఉన్నాయి".
_OURS_BEFORE_NOUN = {
    "te": [(re.compile(r"మాది(\s+)(?=దగ్గర|దగ్గిర|daggara|project|projects|company|site|plots?|flats?|villas?|team|office|ప్రాజెక్ట్|కంపెనీ|సైట్|ప్లాట్|ఫ్లాట్|టీమ్|ఆఫీస్)"), r"మా\1"),
           (re.compile(r"మాకు(\s+)(?=దగ్గర)"), r"మా\1"),
           (re.compile(r"\b([Mm])aa?di(\s+)(?=d[ae]gg?[ai]ra\b)"), r"\1aa\2")],  # romanised: "Madi daggara"
    "kn": [(re.compile(r"ನಮ್ಮದು(\s+)(?=ಹತ್ತಿರ|ಹತ್ರ|project|projects|company|site|plots?|flats?|villas?|team|office)"), r"ನಮ್ಮ\1")],
    "ta": [(re.compile(r"எங்களோட(\s+)கிட்ட"), r"எங்க\1கிட்ட")],
}
_WRONG_PARTICLE = {
    "kn": [(re.compile(r"\s*(ಅಂಡಿ|అండి)(?=[\s,.!?]|$)"), "")],
    "ta": [(re.compile(r"\s*(అండి|ಅಂಡಿ|ரீ)(?=[\s,.!?]|$)"), "")],
    "hi": [(re.compile(r"\s*(అండి|ಅಂಡಿ|ರೀ)(?=[\s,.!?]|$)"), "")],
}


# ---- how numbers are said ---------------------------------------------------------------------------------------
_EN_DIGIT = {"1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six"}
_OR_WORDS = r"(?:or|లేదా|లేక|ಅಥವಾ|ಇಲ್ಲಾ|அல்லது|या|/|,)"
# "1.45 crore" must be said as people say it: "1 crore 45 lakhs" (in the caller's language), never "one point four five".
_CRORE = {"en": ("1 crore", "crore", "lakh", "lakh"), "te": ("ఒక కోటి", "కోట్లు", "లక్షలు", "లక్ష"),
          "kn": ("ಒಂದು ಕೋಟಿ", "ಕೋಟಿ", "ಲಕ್ಷ", "ಲಕ್ಷ"), "ta": ("ஒரு கோடி", "கோடி", "லட்சம்", "லட்சம்"),
          "hi": ("एक करोड़", "करोड़", "लाख", "लाख")}
_LAKH = {"en": ("lakh", "lakh", "thousand"), "te": ("లక్ష", "లక్షలు", "వేలు"), "kn": ("ಲಕ್ಷ", "ಲಕ್ಷ", "ಸಾವಿರ"),
         "ta": ("லட்சம்", "லட்சம்", "ஆயிரம்"), "hi": ("लाख", "लाख", "हज़ार")}
_RUPEE = r"(₹\s*|Rs\.?\s*|INR\s*)?"
_CRORE_RE = re.compile(_RUPEE + r"(\d+)(?:\.(\d{1,2}))?\s*(?:crores?|cr\b|కోట్లు|కోటి|కోట్ల|ಕೋಟಿ|கோடி|करोड़|करोड)", re.I)
_LAKH_RE = re.compile(_RUPEE + r"(\d+)(?:\.(\d{1,2}))?\s*(?:lakhs?|lacs?|లక్షలు|లక్షల|లక్ష|ಲಕ್ಷ|லட்சம்|லட்சங்கள்|लाख)", re.I)


def _say_crore(m: re.Match, lang: str) -> str:
    one, many, lakhs, lakh = _CRORE.get(lang, _CRORE["en"])
    whole, frac = int(m.group(2)), m.group(3)
    head = (m.group(1) or "" if lang == "en" else "") + (one if whole == 1 else f"{whole} {many}")
    if not frac or int(frac) == 0:
        return head
    l = int(frac.ljust(2, "0"))
    return f"{head} {l} {lakh if l == 1 else lakhs}"


def _say_lakh(m: re.Match, lang: str) -> str:
    one, many, thousand = _LAKH.get(lang, _LAKH["en"])
    whole, frac = int(m.group(2)), m.group(3)
    head = (m.group(1) or "" if lang == "en" else "") + f"{whole} {one if whole == 1 else many}"
    if not frac or int(frac) == 0:
        return head
    return f"{head} {int(frac.ljust(2, '0'))} {thousand}"


def say_numbers(s: str, lang: str) -> str:
    s = _CRORE_RE.sub(lambda m: _say_crore(m, lang), s)
    s = _LAKH_RE.sub(lambda m: _say_lakh(m, lang), s)
    if lang == "te":  # "95 లక్షల నుండి", "2 కోట్ల వరకు": the joining form before నుండి / వరకు / కి / లో
        s = re.sub(r"(లక్ష|కోట్)లు(\s+)(?=నుండి|నుంచి|వరకు|కి|లో|దాకా)", r"\1ల\2", s)
    if lang != "en":
        # "2 BHK" is said in English in every language ("two BHK"), not "రెండు బీహెచ్‌కే".
        s = re.sub(r"\b([1-6])(?=\s*(?:" + _OR_WORDS + r"\s*[1-6]\s*)*BHK)", lambda m: _EN_DIGIT[m.group(1)], s, flags=re.I)
    return s


# "Sarjapur Road ఆ, Whitefield ఆ?": the question/choice ending written as a separate word after an English word gets
# read as a lone "aa". Joined to the word it is said as one: "Sarjapur Roadఆ" -> "Sarjapur Road-aa".
_LONE_PARTICLE = re.compile(r"(?<=[A-Za-z0-9])\s+(ఆ|నా|ఏ|ఓ|ಆ|ನಾ|ಏ|ಓ|ஆ|ஏ|ஓ|வா)(?=\s*[,?.!]|\s+(?:లేదా|లేక|ಅಥವಾ|ಇಲ್ಲಾ|அல்லது)|$)")


def fix_grammar(s: str, lang: str, female: bool = True) -> str:
    """Safe, rule-based corrections for slips the language model makes in Indian languages."""
    s = say_numbers(s, lang)
    if lang in ("te", "kn", "ta"):
        s = _LONE_PARTICLE.sub(r"\1", s)
    if lang == "hi" and female:
        for rx, rep in _HI_FEMININE:
            s = rx.sub(rep, s)
    for rx, rep in _OURS_BEFORE_NOUN.get(lang, []) + _WRONG_PARTICLE.get(lang, []):
        s = rx.sub(rep, s)
    return s


def _tidy(s: str) -> str:
    s = re.sub(r"\s+([,.!?।])", r"\1", s)
    s = re.sub(r",\s*([.!?।])", r"\1", s)
    s = re.sub(r"^\s*,\s*", "", s)
    return re.sub(r"\s{2,}", " ", s).strip()


# Call-centre lines that make an agent sound like a bot. Dropped when they trail another sentence in the same reply.
_ROBOTIC_RE = re.compile(
    r"anything else (i|we) can (help|assist)|is there anything else|thank you for your patience|i understand your concern|"
    r"great question|as per your requirement|as an ai( language model)?|i hope this helps|feel free to|"
    r"how (else )?(may|can) i (help|assist)|"
    r"और\s+(कोई|कुछ)\s+मदद|कुछ\s+और\s+जानना|ఇంకా\s+ఏమైనా\s+సహాయం|ఇంకేమైనా\s+సహాయం|వేరే\s+ఏమైనా\s+సహాయం|"
    r"ಬೇರೆ\s+ಏನಾದರೂ\s+ಸಹಾಯ|ಇನ್ನೇನಾದರೂ\s+ಸಹಾಯ|ಇನ್ನೇನಾದರೂ\s+ಕೇಳ",
    re.IGNORECASE)


# "సరే అండి," / "అవునా అండి." / "Okay," / "Got it." at the start of a reply. Fine now and then; robotic every time.
_ACK_OPENER_RE = re.compile(
    r"^\s*(?:"
    r"(?:సరే|అవునా|ఓకే|అర్థమైంది|బాగుంది|ఆ|అలాగే)\s*(?:అండి)?"
    r"|(?:okay|ok|got it|sure|great|alright|right|perfect|nice|i see|understood)"
    r"|(?:ಸರಿ|ಹೌದಾ|ಓಕೆ|ಗೊತ್ತಾಯ್ತು)\s*(?:ರೀ)?"
    r"|(?:जी|ठीक है|अच्छा|ओके|बढ़िया)(?:\s*जी)?"
    r"|(?:சரிங்க|சரி|ஓகே|அப்படியா|புரிஞ்சது)"
    r")\s*[,.!।]\s*", re.IGNORECASE)


class Naturalizer:
    def __init__(self, sir_every_turns: int = 10 ** 6, caller_name: str = "", female: bool = True):  # sir: never, people found it robotic
        self.caller_name = (caller_name or "").strip()
        self.female = female
        self.sir_every = sir_every_turns
        self._turn = 0
        self._last_sir_turn = -99
        self._particle_used = False

    allow_ack_next = False  # set after a language switch: "సరే అండి, తెలుగులో మాట్లాడుదాం" is natural there

    def new_turn(self) -> None:
        self._turn += 1
        self._ack_ok = self._turn <= 2 or self.allow_ack_next or self._turn - getattr(self, "_last_ack_turn", -99) >= 4
        self.allow_ack_next = False
        self._particle_used = False
        self._said_this_turn = 0
        self._open_sentence = False
        self._dropping = False

    def clean(self, sentence: str) -> str:
        """The sentence as it should be spoken; '' means skip it."""
        # Text arrives in pieces (a long sentence can be cut at a comma). A piece that continues a sentence
        # follows that sentence's keep/drop decision, so we never say half a sentence.
        if not getattr(self, "_said_this_turn", 0) and not getattr(self, "_open_sentence", False):
            m = _ACK_OPENER_RE.match(sentence)
            if m:
                if getattr(self, "_ack_ok", True):
                    self._last_ack_turn = self._turn
                else:
                    rest = sentence[m.end():]
                    while _ACK_OPENER_RE.match(rest):  # "Okay, got it." -> both go
                        rest = rest[_ACK_OPENER_RE.match(rest).end():]
                    tail = rest.strip()
                    if not tail:  # the piece was only "సరే అండి,": skip it, the reply carries on in the next piece
                        self._open_sentence = False
                        return ""
                    sentence = tail[0].upper() + tail[1:] if tail[:1].islower() and sentence.strip()[:1].isupper() else tail
        continuing = getattr(self, "_open_sentence", False)
        tail = _EMOJI_RE.sub("", sentence).rstrip()  # "Sure 😊" ends a sentence too
        self._open_sentence = bool(tail) and not tail.endswith((".", "!", "?", "।", "?")) and tail.endswith((",", ";", ":", "—", "-")) or (
            bool(tail) and tail[-1:].isalnum() and len(tail) < 25)
        if continuing:
            if getattr(self, "_dropping", False):
                return ""
            return self._finish(spoken_text(sentence, getattr(self, "female", True)))
        self._dropping = False
        if getattr(self, "_said_this_turn", 0) and _URL_RE.search(sentence):
            return ""  # "You can also see www..." can't be said on a call: drop the sentence
        sentence = _URL_RE.sub("our website", sentence) if _URL_RE.search(sentence) else sentence
        sentence = spoken_text(sentence, getattr(self, "female", True))
        if not sentence.strip():
            return ""
        if getattr(self, "_said_this_turn", 0) and _ROBOTIC_RE.search(sentence):
            return ""
        if getattr(self, "_said_this_turn", 0) >= 3 and not (self._open_sentence is False and sentence.rstrip().endswith(("?", "?"))):
            self._dropping = True
            return ""  # on a call, 3 sentences is plenty: keep only a closing question after that
        self._said_this_turn = getattr(self, "_said_this_turn", 0) + 1
        return self._finish(sentence)

    def _finish(self, sentence: str) -> str:
        out = _WRONG_IN_KANNADA.sub("", sentence)

        def sir(m: re.Match) -> str:
            if self._turn - self._last_sir_turn >= self.sir_every:
                self._last_sir_turn = self._turn
                return m.group(0)
            g = m.group(0)
            return ", " if g.rstrip().endswith(",") and not g.lstrip().startswith(",") and m.start() > 0 else " "

        out = _SIR_RE.sub(sir, out)
        # "గారు" / "ಅವರೇ" belong after the caller's name ("Ravi గారు"); on their own they are just "sir".
        name = re.escape(self.caller_name.split()[0]) if self.caller_name else None
        def honorific(m: re.Match) -> str:
            before = out[:m.start()].rstrip()
            return m.group(0) if name and re.search(name + r"$", before, re.I) else ""
        out = re.sub(r"(?<=\s)(గారు|ಅವರೇ)(?=[\s,.!?।]|$)", honorific, out)

        def particle(m: re.Match) -> str:
            if not self._particle_used:
                self._particle_used = True
                return m.group(0)
            return ""

        out = _PARTICLE_RE.sub(particle, out)
        out = re.sub(r"(?<=\S)\s+జీ(?=[\s,.!?]|$)", "", out)  # Hindi "ji" doesn't belong in Telugu
        out = _tidy(out)
        if out and sentence.strip()[:1].isupper() and out[:1].islower():
            out = out[0].upper() + out[1:]
        return out or sentence.strip()

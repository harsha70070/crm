"""Language support: English, Hindi, Telugu, Kannada.

This module decides *which language the agent should speak right now*. It combines
three signals, strongest first:

1. An explicit request ("Telugu lo matladandi", "हिंदी में बात करो", "in English please").
2. The script of the transcript (Azure returns Telugu speech in Telugu script, etc.).
3. The language Azure's continuous language-ID reports, with hysteresis so a short
   "ok" / "haan" doesn't flip the conversation back and forth.

Add a language: add an entry to LANGUAGES (Azure locale + voices + phrases). Azure
continuous LID accepts up to 10 candidate languages.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

LANGUAGES: dict[str, dict] = {
    "en": {
        "name": "English",
        "native": "English",
        "azure_locale": "en-IN",
        "voices": {"female": "en-IN-NeerjaNeural", "male": "en-IN-PrabhatNeural"},
        "script": None,
        "fillers": ["Okay.", "Sure, one moment.", "Got it."],
        "reprompt": "Hello, can you hear me?",
        "goodbye": "Thank you for your time. Have a great day!",
        "switch_ack": "Sure, let's continue in English.",
    },
    "hi": {
        "name": "Hindi",
        "native": "हिन्दी",
        "azure_locale": "hi-IN",
        "voices": {"female": "hi-IN-SwaraNeural", "male": "hi-IN-MadhurNeural"},
        "script": (0x0900, 0x097F),  # Devanagari
        "fillers": ["अच्छा।", "जी, एक सेकंड।", "ठीक है।"],
        "reprompt": "हैलो, क्या आप मुझे सुन पा रहे हैं?",
        "goodbye": "आपके समय के लिए धन्यवाद। आपका दिन शुभ हो!",
        "switch_ack": "ज़रूर, हम हिंदी में बात करते हैं।",
    },
    "te": {
        "name": "Telugu",
        "native": "తెలుగు",
        "azure_locale": "te-IN",
        "voices": {"female": "te-IN-ShrutiNeural", "male": "te-IN-MohanNeural"},
        "script": (0x0C00, 0x0C7F),
        "fillers": ["సరే అండి.", "ఒక్క క్షణం అండి.", "అలాగే."],
        "reprompt": "హలో, నా మాట వినిపిస్తుందా?",
        "goodbye": "మీ సమయానికి ధన్యవాదాలు. శుభదినం!",
        "switch_ack": "తప్పకుండా, తెలుగులో మాట్లాడదాం.",
    },
    "kn": {
        "name": "Kannada",
        "native": "ಕನ್ನಡ",
        "azure_locale": "kn-IN",
        "voices": {"female": "kn-IN-SapnaNeural", "male": "kn-IN-GaganNeural"},
        "script": (0x0C80, 0x0CFF),
        "fillers": ["ಸರಿ.", "ಒಂದು ಕ್ಷಣ.", "ಆಯ್ತು."],
        "reprompt": "ಹಲೋ, ನನ್ನ ಮಾತು ಕೇಳಿಸುತ್ತಿದೆಯಾ?",
        "goodbye": "ನಿಮ್ಮ ಸಮಯಕ್ಕೆ ಧನ್ಯವಾದಗಳು. ಶುಭ ದಿನ!",
        "switch_ack": "ಖಂಡಿತ, ಕನ್ನಡದಲ್ಲಿ ಮಾತಾಡೋಣ.",
    },
}

LOCALE_TO_LANG = {v["azure_locale"].lower(): k for k, v in LANGUAGES.items()}

# Phrases that explicitly ask for a language (romanised + native script).
_REQUEST_PATTERNS: dict[str, list[str]] = {
    "te": [r"telugu\s*lo", r"telugulo", r"(know|speak|talk)\s+telugu", r"తెలుగు\s*(వచ్చ|మాట్లాడ)", r"speak\s+(in\s+)?telugu", r"in\s+telugu", r"తెలుగులో", r"తెలుగు\s*లో",
           r"telugu\s+(matlad|maatlad|please|plz)"],
    "kn": [r"kannada\s*(dalli|alli|lli|nalli)", r"(know|speak|talk)\s+kannada", r"ಕನ್ನಡ\s*(ಬರುತ್ತ|ಮಾತಾಡ)", r"kannadadalli", r"speak\s+(in\s+)?kannada", r"in\s+kannada",
           r"ಕನ್ನಡದಲ್ಲಿ", r"ಕನ್ನಡ\s*ದಲ್ಲಿ", r"kannada\s+(mathad|maatad|please|plz)"],
    "hi": [r"hindi\s*(me|mein|main)\b", r"(know|speak|talk)\s+hindi", r"हिंदी\s*(आती|बोल)", r"speak\s+(in\s+)?hindi", r"in\s+hindi", r"हिंदी\s*में", r"हिन्दी\s*में",
           r"hindi\s+(bolo|boliye|please|plz)"],
    "en": [r"speak\s+(in\s+)?english", r"in\s+english", r"english\s*(lo|me|mein|alli|dalli)\b", r"english\s+please",
           r"इंग्लिश\s*में", r"ఇంగ్లీష్\s*లో", r"ಇಂಗ್ಲಿಷ್\s*ನಲ್ಲಿ"],
}
_REQUEST_RE = {lang: re.compile("|".join(p), re.IGNORECASE) for lang, p in _REQUEST_PATTERNS.items()}

OPT_OUT_PATTERNS = re.compile(
    "|".join([
        r"do\s*n[o']?t\s+call", r"stop\s+calling", r"remove\s+my\s+number", r"never\s+call",
        r"call\s+mat\s+kar", r"phone\s+mat\s+kar", r"कॉल\s+मत", r"फ़?फोन\s+मत", r"दोबारा\s+मत",
        r"call\s+cheyya(ka|k)", r"phone\s+cheyya(ka|k)", r"కాల్\s+చేయకండి", r"ఫోన్\s+చేయకండి", r"మళ్ళీ\s+చేయకండి",
        r"call\s+madbed", r"phone\s+madbed", r"ಕಾಲ್\s+ಮಾಡಬೇಡಿ", r"ಫೋನ್\s+ಮಾಡಬೇಡಿ",
    ]),
    re.IGNORECASE,
)

VOICEMAIL_PATTERNS = re.compile(
    "|".join([
        r"leave\s+(a|your)\s+message", r"after\s+the\s+(tone|beep)", r"voice\s*mail", r"is\s+not\s+available",
        r"switched\s+off", r"not\s+reachable", r"out\s+of\s+(network\s+)?coverage", r"currently\s+busy",
        r"संदेश\s+छोड़", r"उपलब्ध\s+नहीं", r"स्विच\s+ऑफ", r"पहुंच\s+से\s+बाहर",
        r"అందుబాటులో\s+లేరు", r"స్విచ్\s+ఆఫ్", r"ಲಭ್ಯವಿಲ್ಲ", r"ಸ್ವಿಚ್\s+ಆಫ್",
    ]),
    re.IGNORECASE,
)

# Words too short/ambiguous to justify switching language on their own.
_NEUTRAL_WORDS = {
    "ok", "okay", "haan", "ha", "han", "hmm", "hm", "yes", "no", "ji", "achha", "acha", "sari", "sare", "avunu",
    "howdu", "illa", "ledu", "nahi", "hello", "hi", "thanks", "thank", "you", "bye", "sure", "right",
}


def detect_script_language(text: str) -> str | None:
    """Return the language whose script makes up most of the letters, if any non-Latin script dominates."""
    counts: dict[str, int] = {}
    letters = 0
    for ch in text:
        if not ch.isalpha():
            continue
        letters += 1
        cp = ord(ch)
        for code, info in LANGUAGES.items():
            rng = info["script"]
            if rng and rng[0] <= cp <= rng[1]:
                counts[code] = counts.get(code, 0) + 1
                break
    if not letters or not counts:
        return None
    code, n = max(counts.items(), key=lambda kv: kv[1])
    return code if n / letters >= 0.4 else None


def detect_language_request(text: str) -> str | None:
    for lang, rx in _REQUEST_RE.items():
        if rx.search(text):
            return lang
    return None


def locale_to_lang(locale: str | None) -> str | None:
    if not locale:
        return None
    return LOCALE_TO_LANG.get(locale.lower()) or (locale[:2].lower() if locale[:2].lower() in LANGUAGES else None)


def voice_for(lang: str, gender: str = "female", overrides: dict | None = None) -> str:
    if overrides and overrides.get(lang):
        return overrides[lang]
    info = LANGUAGES.get(lang) or LANGUAGES["en"]
    return info["voices"].get(gender) or info["voices"]["female"]


def _latin_word_count(text: str) -> int:
    return len([w for w in re.findall(r"[A-Za-z']+", text) if w.lower() not in _NEUTRAL_WORDS])


def _meaningful_word_count(text: str) -> int:
    words = re.findall(r"\w+", text.lower())
    return sum(1 for w in words if w not in _NEUTRAL_WORDS)


def script_lang_is_indic(text: str) -> bool:
    return any("\u0900" <= ch <= "\u0dff" for ch in text)


@dataclass
class LanguageDecision:
    lang: str
    switched: bool
    reason: str = ""


@dataclass
class LanguageTracker:
    """Keeps the conversation in one language until there is clear evidence to switch."""

    current: str = "en"
    allowed: list[str] = field(default_factory=lambda: list(LANGUAGES))
    min_words_to_switch: int = 2
    _pending: str | None = None
    history: list[str] = field(default_factory=list)

    def update(self, text: str, stt_lang: str | None = None) -> LanguageDecision:
        before = self.current

        requested = detect_language_request(text)
        if requested and requested in self.allowed:
            return self._set(requested, before, "explicit request")

        script_lang = detect_script_language(text)
        candidate = script_lang or stt_lang
        if candidate is None and stt_lang is None and _latin_word_count(text) >= 3:
            candidate = "en"  # text channels have no speech language-ID; plain Latin sentences = English
        if not candidate or candidate not in self.allowed or candidate == self.current:
            self._pending = None
            return LanguageDecision(self.current, False)

        # Non-Latin script is strong evidence (e.g. Telugu letters can't be English).
        if script_lang and script_lang != "en":
            if _meaningful_word_count(text) >= 1:
                return self._set(script_lang, before, "script")

        # Indian callers mix English words into Hindi/Telugu/Kannada ("OK, site visit fine"). Leaving an Indian
        # language for English therefore needs a real English sentence (4+ words) or the same evidence twice.
        if candidate == "en" and self.current != "en":
            if _latin_word_count(text) >= 4 and not script_lang_is_indic(text):
                return self._set("en", before, "speech language-id")
            if self._pending == "en":
                return self._set("en", before, "repeated English replies")
            self._pending = "en"
            return LanguageDecision(self.current, False, "waiting for more evidence")

        # Latin text tagged by the speech service as another language (e.g. romanised Hindi).
        if _meaningful_word_count(text) >= self.min_words_to_switch:
            return self._set(candidate, before, "speech language-id")

        # Short utterance: switch only if it happens twice in a row.
        if self._pending == candidate:
            return self._set(candidate, before, "repeated short utterances")
        self._pending = candidate
        return LanguageDecision(self.current, False, "waiting for more evidence")

    def _set(self, lang: str, before: str, reason: str) -> LanguageDecision:
        self._pending = None
        self.current = lang
        if lang not in self.history:
            self.history.append(lang)
        return LanguageDecision(lang, lang != before, reason)

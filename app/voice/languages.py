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
    "ta": {
        "name": "Tamil",
        "native": "தமிழ்",
        "azure_locale": "ta-IN",
        "voices": {"female": "ta-IN-PallaviNeural", "male": "ta-IN-ValluvarNeural"},
        "script": (0x0B80, 0x0BFF),
        "fillers": ["சரி.", "ஒரு நிமிஷம்.", "ஓகே."],
        "reprompt": "ஹலோ, நான் பேசுறது கேக்குதா?",
        "goodbye": "உங்க நேரத்துக்கு நன்றி. நல்ல நாளா இருக்கட்டும்!",
        "switch_ack": "கண்டிப்பா, தமிழ்ல பேசலாம்.",
    },
}

LOCALE_TO_LANG = {v["azure_locale"].lower(): k for k, v in LANGUAGES.items()}

# Phrases that explicitly ask for a language (romanised + native script).
_REQUEST_PATTERNS: dict[str, list[str]] = {
    "te": [r"(switch|change)\s+(it\s+)?(to\s+)?telugu", r"telugu\s+(lo\s+)?(cheppandi|chepu|cheppu|maatladu|matladu)",
           r"telugu\s*lo", r"telugulo", r"(know|speak|talk)\s+telugu", r"తెలుగు\s*(వచ్చ|మాట్లాడ)", r"speak\s+(in\s+)?telugu", r"in\s+telugu", r"తెలుగులో", r"తెలుగు\s*లో",
           r"telugu\s+(matlad|maatlad|please|plz)"],
    "kn": [r"(switch|change)\s+(it\s+)?(to\s+)?kannada", r"kannada\s+(alli\s+)?(heli|helri|maatadi|matadi|maathadi)",
           r"kannada\s*[dn]?a?l?li\b", r"kannadal+i\b", r"(know|speak|talk)\s+kannada", r"ಕನ್ನಡ\s*(ಬರುತ್ತ|ಮಾತಾಡ)", r"kannadadalli", r"speak\s+(in\s+)?kannada", r"in\s+kannada",
           r"ಕನ್ನಡದಲ್ಲಿ", r"ಕನ್ನಡ\s*ದಲ್ಲಿ", r"kannada\s+(mathad|maatad|please|plz)"],
    "ta": [r"(switch|change)\s+(it\s+)?(to\s+)?tamil", r"tamil\s*(la|le|il|lla)\b", r"(know|speak|talk)\s+tamil",
           r"speak\s+(in\s+)?tamil", r"in\s+tamil", r"tamil\s+(pesunga|pesu|pesalama|please|plz)", r"தமிழ்\s*ல",
           r"தமிழில்", r"தமிழ்\s*(தெரியும|பேச)"],
    "hi": [r"(switch|change)\s+(it\s+)?(to\s+)?hindi", r"hindi\s+(bolo|boliye|baat)",
           r"hindi\s*(me|mein|main)\b", r"(know|speak|talk)\s+hindi", r"हिंदी\s*(आती|बोल)", r"speak\s+(in\s+)?hindi", r"in\s+hindi", r"हिंदी\s*में", r"हिन्दी\s*में",
           r"hindi\s+(bolo|boliye|please|plz)"],
    "en": [r"(switch|change)\s+(it\s+)?(to\s+)?english", r"speak\s+(in\s+)?english", r"in\s+english", r"english\s*(lo|me|mein|alli|dalli)\b", r"english\s+please",
           r"इंग्लिश\s*में", r"ఇంగ్లీష్\s*లో", r"ಇಂಗ್ಲಿಷ್\s*ನಲ್ಲಿ"],
}
# Every language's name as it comes back from speech-to-text in any of our scripts: in a Telugu call
# "Kannada" is usually transcribed as "కన్నడ", in a Hindi call as "कन्नड़".
LANG_NAMES: dict[str, str] = {
    "te": r"telugu|telgu|తెలుగు|ತೆಲುಗು|तेलुगु|तेलगू|தெலுங்கு",
    "kn": r"kannada|kannad|kanada|ಕನ್ನಡ|కన్నడ|कन्नड़|कन्नड|கன்னட",
    "ta": r"tamil|thamizh|tamizh|தமிழ்|தமிழ|తమిళ|ತಮಿಳು|ತಮಿಳ|तमिल",
    "hi": r"hindi|हिंदी|हिन्दी|హిందీ|హింది|ಹಿಂದಿ|ஹிந்தி|இந்தி",
    "en": r"english|inglish|ఇంగ్లీష్|ఇంగ్లిష్|ಇಂಗ್ಲಿಷ್|ಇಂಗ್ಲೀಷ್|इंग्लिश|अंग्रेज़ी|अंग्रेजी|இங்கிலீஷ்|ஆங்கில",
}
# "in X" endings: Telugu lo/లో/లోనే, Kannada alli/ದಲ್ಲಿ, Tamil la/ல/ில், Hindi me/में, plus "please".
_IN_SUFFIX = (r"(\s*(lo|lone|loney|alli|dalli|nalli|li|la|le|il|me|mein|main|ji|andi|please|plz|"
              r"లో|లోనే|ంలో|ం|లొ|ದಲ್ಲಿ|ನಲ್ಲಿ|ಲ್ಲಿ|ದಲ್ಲೇ|ல|லே|ில்|யில்|में|मे|मै))")
for _lang, _names in LANG_NAMES.items():
    # The whole reply is just the language's name, maybe said twice: "Hindi.", "Telugu Telugu", "Kannada please".
    _REQUEST_PATTERNS[_lang].append(r"^\W*((" + _names + r")\w*" + _IN_SUFFIX + r"?[\W]*){1,3}$")
    # Name + "in" ending anywhere: "కన్నడలో మాట్లాడండి", "kannada lo cheppandi", "तमिल में बोलो".
    _REQUEST_PATTERNS[_lang].append(r"(" + _names + r")\s*(lo|lone|alli|dalli|nalli|me|mein|లో|లోనే|ంలో|ದಲ್ಲಿ|ನಲ್ಲಿ|ல|ில்|में)(?!\w)")
_REQUEST_RE = {lang: re.compile("|".join(p), re.IGNORECASE) for lang, p in _REQUEST_PATTERNS.items()}

OPT_OUT_PATTERNS = re.compile(
    "|".join([
        r"do\s*n[o']?t\s+call", r"stop\s+calling", r"remove\s+my\s+number", r"never\s+call",
        r"call\s+mat\s+kar", r"phone\s+mat\s+kar", r"कॉल\s+मत", r"फ़?फोन\s+मत", r"दोबारा\s+मत",
        r"call\s+cheyya(ka|k)", r"phone\s+cheyya(ka|k)", r"కాల్\s+చేయకండి", r"ఫోన్\s+చేయకండి", r"మళ్ళీ\s+చేయకండి",
        r"call\s+madbed", r"phone\s+madbed", r"ಕಾಲ್\s+ಮಾಡಬೇಡಿ", r"ಫೋನ್\s+ಮಾಡಬೇಡಿ",
        r"కాల్\s+చేయొద్దు", r"ఫోన్\s+చేయొద్దు", r"కాల్\s+చెయ్యొద్దు", r"ఫోన్\s+చెయ్యొద్దు", r"call\s+cheyyoddu",
        r"ಕಾಲ್\s+ಮಾಡ್ಬೇಡಿ", r"ಫೋನ್\s+ಮಾಡ್ಬೇಡಿ", r"call\s+madbedi", r"फ़?फोन\s+मत\s+करना", r"कॉल\s+मत\s+करना",
        r"(call|phone|kal)[\s-]*che+[\s-]*y+o+d+u", r"(call|phone|kal)[\s-]*che+[\s-]*y+akan?di", r"call\s+mat\s+karo",
        r"phone\s+mat\s+karo", r"(call|phone|kal)\s*madbedi",
        r"கால்\s+பண்ணாத", r"போன்\s+பண்ணாத", r"திரும்ப\s+கால்", r"(call|phone)\s*panna(a)?d", r"(call|phone)\s+panna\s+vendam",
        r"remove\s+me\s+from", r"unsubscribe", r"do\s*n[o']?t\s+disturb", r"take\s+me\s+off",
    ]),
    re.IGNORECASE,
)

VOICEMAIL_PATTERNS = re.compile(
    "|".join([
        r"leave\s+(a|your)\s+message", r"after\s+the\s+(tone|beep)", r"voice\s*mail", r"is\s+not\s+available",
        r"switched\s+off", r"not\s+reachable", r"out\s+of\s+(network\s+)?coverage", r"currently\s+busy",
        r"संदेश\s+छोड़", r"उपलब्ध\s+नहीं", r"स्विच\s+ऑफ", r"पहुंच\s+से\s+बाहर",
        r"అందుబాటులో\s+లే", r"స్విచ్\s+ఆఫ్", r"ಲಭ್ಯವಿಲ್ಲ", r"ಸ್ವಿಚ್\s+ಆಫ್",
        r"number\s+you\s+(have\s+)?dial", r"person\s+you\s+are\s+calling", r"आप\s+जिस\s+नंबर", r"मेलबॉक्स",
        r"మీరు\s+డయల్\s+చేసిన", r"ನೀವು\s+ಕರೆ\s+ಮಾಡಿದ", r"ನೀವು\s+ಡಯಲ್\s+ಮಾಡಿದ",
        r"நீங்கள்\s+அழைக்கும்", r"தொடர்பு\s+கொள்ள\s+முடியவில்லை", r"ஸ்விட்ச்\s+ஆஃப்", r"குரல்\s+அஞ்சல்",
    ]),
    re.IGNORECASE,
)

# Words too short/ambiguous to justify switching language on their own.
_NEUTRAL_WORDS = {
    "ok", "okay", "haan", "ha", "han", "hmm", "hm", "yes", "no", "ji", "achha", "acha", "sari", "sare", "avunu",
    "howdu", "illa", "ledu", "nahi", "hello", "hi", "thanks", "thank", "you", "bye", "sure", "right",
}


def _word_script(word: str) -> str | None:
    for ch in word:
        cp = ord(ch)
        for code, info in LANGUAGES.items():
            rng = info["script"]
            if rng and rng[0] <= cp <= rng[1]:
                return code
    return None


def detect_script_language(text: str) -> str | None:
    """The Indian language whose script the sentence is mostly written in, counted by words, so English words mixed
    in ("నాకు Gachibowli దగ్గర flat కావాలి") don't hide it. None for Latin-only text."""
    counts: dict[str, int] = {}
    words = [w for w in text.split() if any(ch.isalpha() for ch in w)]
    for w in words:
        code = _word_script(w)
        if code:
            counts[code] = counts.get(code, 0) + 1
    if not words or not counts:
        return None
    code, n = max(counts.items(), key=lambda kv: kv[1])
    return code if n / len(words) >= 0.4 else None


_ENGLISH_WORDS = set("""a an the i im i'm me my we our you your yes no not ok okay is are am was be it its this that there
here what which when where who why how can could would will shall should do does did have has had want need looking
look for in on at to from with about of and or but so just only also please tell talk speak know think fine good great
sure thanks thank right now later today tomorrow time call busy price cost budget flat flats plot plots villa home
house apartment bhk crore lakh lakhs city area side near metro project projects possession visit site sunday saturday
monday morning evening one two three four five ten hundred thousand around approx about much many more less english
actually really well then if like let me us some any all""".split())


# Little words that only exist in romanised Telugu / Kannada / Tamil / Hindi: one of them makes a sentence Tenglish,
# Kanglish or Hinglish, however many English nouns it has ("Sarjapur road lo site visit Saturday ok na?").
_ROMANISED_INDIC = {
    "lo", "lone", "na", "naa", "ga", "kavali", "kaavali", "kavala", "undi", "untundi", "unnayi", "unnai", "ledu", "levu",
    "andi", "garu", "cheppandi", "chepta", "chestanu", "chesta", "enti", "ekkada", "eppudu", "entha", "bagundi",
    "sare", "avunu", "kada", "kani", "inka", "nenu", "meeru", "meeku", "maa", "mee", "aa", "ee", "ante",
    "beku", "illa", "ide", "alli", "nalli", "heli", "swalpa", "maadi", "ree", "houdu", "aytu", "ella", "yaake", "ondu",
    "venum", "irukku", "sollunga", "enna", "inga", "anga", "seri", "illai", "romba", "konjam",
    "hai", "hain", "kya", "nahi", "nahin", "mujhe", "chahiye", "aap", "aapka", "kab", "kahan", "kitna", "thik",
    "theek", "accha", "acha", "haan", "ka", "ke", "ki", "ko", "se", "bhi", "toh", "matlab", "yaar", "ji",
}


# Which language a romanised sentence is in, from its little words. Speech-to-text often writes Telugu speech in
# English letters ("Nenu Hyderabad lo mudu bedroom flat chustunnanu") and calls it English.
_ROMAN_MARKERS = {
    "te": {"lo", "nenu", "meeru", "naaku", "naku", "meeku", "maaku", "kavali", "kaavali", "kavala", "undi", "untundi",
           "unnayi", "unnai", "unnaayi", "ledu", "levu", "cheyandi", "cheppandi", "chustunnanu", "chustunna",
           "chustunnam", "chesta", "chestanu", "vastanu", "vasta", "entha", "enti", "ekkada", "eppudu", "bagundi",
           "sare", "avunu", "andi", "garu", "inka", "kani", "tarvata", "tharvatha", "ippudu", "ante", "kada", "emi",
           "alochistunnanu", "anukuntunna", "anukuntunnanu", "konali", "kondam", "matladandi", "unnanu", "unnadu"},
    "kn": {"naanu", "nanu", "neevu", "nanage", "nimage", "namage", "beku", "beda", "illa", "ide", "ive", "alli", "nalli",
           "heli", "maadi", "madi", "swalpa", "houdu", "hodu", "aytu", "ree", "yaake", "enu", "eshtu", "yavaga", "banni",
           "nodona", "thagolona", "tagolona", "ankondidivi", "maathadi", "gottilla", "gotthu"},
    "ta": {"naan", "neenga", "enakku", "ungalukku", "venum", "vendam", "irukku", "illai", "sollunga", "enna", "enga",
           "eppo", "evvalavu", "seri", "romba", "konjam", "vaanga", "paakalam", "pesunga", "theriyum", "theriyathu"},
    "hi": {"mujhe", "aap", "aapko", "aapka", "hai", "hain", "chahiye", "kya", "nahi", "nahin", "kab", "kahan", "kitna",
           "kitne", "theek", "thik", "accha", "acha", "haan", "mein", "hum", "humein", "hamein", "dekhna", "baat", "karna",
           "karenge", "boliye", "bataiye", "matlab", "abhi", "lekin", "toh"},
}


def romanised_language(text: str) -> str | None:
    """"te"/"kn"/"ta"/"hi" for an Indian language written in English letters, None for English (or unclear)."""
    words = [w.strip(".,!?'\"").lower() for w in text.split()]
    hits = {l: sum(w in m for w in words) for l, m in _ROMAN_MARKERS.items()}
    # Telugu "-lo" (in) and "-lu" (plural) stuck to words: "Bangalorelo", "lakshalu", "flatlu".
    hits["te"] += sum(1 for w in words if len(w) >= 5 and (w.endswith("lo") or w.endswith("alu"))
                      and w not in ("hello", "hallo", "solo", "polo", "buffalo", "value", "values"))
    best = max(hits, key=hits.get)
    if not hits[best] or list(hits.values()).count(hits[best]) > 1:
        return None
    return best


def looks_english(text: str) -> bool:
    """A real English sentence, not Hindi/Telugu/Kannada written in English letters ("mujhe ghar chahiye")."""
    words = [w.strip(".,!?'\"").lower() for w in text.split()]
    words = [w for w in words if w and not w.isdigit()]
    if any(w in _ROMANISED_INDIC for w in words):
        return False
    return bool(words) and sum(w in _ENGLISH_WORDS for w in words) / len(words) >= 0.5


_NOT_LANG_RE = re.compile(
    r"\b(don'?t|do not|can'?t|cannot|not|no)\s+(know|speak|understand|want)\b|\b(raadu|radu|ravu|raadhu|baralla|baradu|"
    r"bartilla|nahi\s+aati|nahin\s+aati|theriyathu|teriyadu|venda|vaddu|beda)\b|రాదు|తెలియదు|వద్దు|ಬರಲ್ಲ|ಬರೋದಿಲ್ಲ|ಬೇಡ|"
    r"नहीं\s+आती|नहीं\s+चाहिए|தெரியாது|வேண்டாம்", re.IGNORECASE)


def detect_language_request(text: str) -> str | None:
    """The language the caller asks for. If several are named ("not Hindi, in Telugu please"), the last one wins."""
    if _NOT_LANG_RE.search(text):
        return None  # "I don't know Kannada", "Telugu raadu"
    best, best_pos = None, -1
    for lang, rx in _REQUEST_RE.items():
        for m in rx.finditer(text):
            if m.start() > best_pos:
                best, best_pos = lang, m.start()
    return best


# "Change the language" without saying which one.
_CHANGE_ANY_RE = re.compile(
    r"(change|switch)\s+(the\s+)?(language|bhasha|bhaasha)|another\s+language|other\s+language|"
    r"bhasha\s+(badlo|badal|maarchu|marchu|badlisi)|भाषा\s+बदल|భాష\s+మార్చ|ಭಾಷೆ\s+ಬದಲ",
    re.IGNORECASE)


def asks_language_change(text: str) -> bool:
    return bool(_CHANGE_ANY_RE.search(text))


_YES_RE = re.compile(
    r"^\W*(yes|yeah|yep|ya|haan?|ha|han|haa|ji\s*haan?|ok(ay)?|sure|please|continue|avunu|aa|sare|sari|howdu|houdu|"
    r"ఆ|హా|అవును|సరే|ఓకే|ಹೌದು|ಹಾ|ಸರಿ|ಓಕೆ|हाँ|हां|हा|जी|ठीक|ओके|ஆமா|ஆமாம்|சரி|ஓகே|ஹா|aama|aamam|seri)(\W+(ji|andi|please|sure|ok(ay)?|"
    r"అండి|జీ|ರೀ|जी|है|హ|ಹ|ங்க))*\W*$",
    re.IGNORECASE)
_NO_RE = re.compile(r"\b(no|nahi|nahin|ledu|vaddu|illa|beda|beḍa|vendam|venam)\b|వద్దు|లేదు|ಬೇಡ|ಇಲ್ಲ|नहीं|नही|இல்ல|வேண்டாம்|வேணாம்", re.IGNORECASE)


# What background noise usually comes back as from speech-to-text: one filler word and nothing else.
_NOISE_WORDS = {"ok", "okay", "okey", "hmm", "hm", "mm", "mmm", "ha", "haa", "aa", "ah", "aah", "oh", "uh", "um", "huh",
                "ఆ", "హా", "హ", "ఓకే", "హ్మ్", "ಹಾ", "ಆ", "ಓಕೆ", "ಹ್ಮ್", "हा", "आ", "ओके", "हम्म", "हं", "ओह",
                "ஆ", "ம்ம்", "ஹ்ம்", "ஓகே"}


def is_noise_word(text: str) -> bool:
    words = [w.strip(".,!?।…-'\"") for w in text.lower().split()]
    words = [w for w in words if w]
    return (len(words) == 1 and words[0] in _NOISE_WORDS) or (not words and len(text.strip()) <= 3)


_CONTINUERS = {"hmm", "hm", "hmmm", "mm", "mmm", "mhm", "mmhmm", "mm-hmm", "uh-huh", "uhhuh", "uh huh", "ok", "okay",
               "okey", "k", "yeah", "ya", "yes", "yep", "right", "sure", "haan", "han", "ha", "haa", "hā", "achha", "acha",
               "accha", "theek", "theek hai", "ji", "aa", "avunu", "sare", "sari", "houdu", "howdu", "hoon", "hu",
               "ఆ", "హా", "హ", "హ్మ్", "హూ", "ఊ", "సరే", "అవును", "ఓకే", "ఓ", "ಹಾ", "ಹ್ಮ್", "ಹೂಂ", "ಹೂ", "ಸರಿ", "ಹೌದು",
               "ಓಕೆ", "ஆமா", "ஆமாம்", "சரி", "ம்ம்", "ஹ்ம்", "ஓகே", "ஆ", "aama", "seri", "हाँ", "हां", "हा", "हम्म", "हं", "हूँ", "अच्छा", "ठीक", "ठीक है", "ओके", "जी", "हम"}
_HESITATIONS = {"um", "umm", "ummm", "uh", "uhh", "uhm", "er", "erm", "ah", "aah", "ahh", "eh", "matlab", "woh", "wo",
                "ante", "adhi", "ade", "andre", "उम्म", "उम", "अं", "ऊं", "अ", "आ", "मतलब", "वो", "అంటే", "అదీ", "అది", "ఉమ్",
                "ఉం", "అం", "ఏ", "ఆం", "ಅಂದ್ರೆ", "ಅದು", "ಅ", "ಉಮ್", "ಅಂ", "ಏ",
                "அது", "அதாவது", "உம்", "அ", "ஏ"}
_HOLD_RE = re.compile(r"^\W*((no|oh|arey|are|aa|haan|ha|ok|okay)[\s,]+)?(wait|hold on|one (sec|second|minute|min)|just a (sec|second|minute)|give me a (sec|second|minute)|"
                      r"ek (minute|second|min)|ruko|rukiye|ruk jao|ఒక్క నిమిషం|ఆగండి|ఆగు|ಒಂದ್? ?ನಿಮಿಷ|ಒಂದು ನಿಮಿಷ|ಇರಿ|"
                      r"एक मिनट|रुको|रुकिए|ஒரு நிமிஷம்|ஒரு நிமிடம்|இருங்க|oru nimisham)(?=[\s,.!?।]|$).{0,20}$", re.IGNORECASE)
_PARTICLES = {"andi", "ji", "please", "sir", "madam", "ree", "అండి", "జీ", "ರೀ", "जी", "సార్", "ಸರ್", "ங்க", "சார்"}
_NEGATIVES = {"no", "nope", "nah", "nahi", "nahin", "ledu", "vaddu", "illa", "beda", "mm-mm", "uh-uh", "nuh-uh",
              "లేదు", "వద్దు", "ಇಲ್ಲ", "ಬೇಡ", "नहीं", "नही", "ना", "இல்ல", "வேண்டாம்", "வேணாம்", "vendam"}


_LINE_CHECK_RE = re.compile(
    r"^\W*((hello|hallo|helo|halo|హలో|ಹಲೋ|हैलो|हेलो|ஹலோ)\W*){1,4}$|can\s+you\s+hear\s+me|are\s+you\s+there|"
    r"(sun|sunai)\s*(rahe|rahi|de)|सुनाई\s+दे|सुन\s+रह|వినిపిస్తుందా|వినిపిస్తోందా|ఉన్నారా|கேக்குதா|கேட்குதா|இருக்கீங்களா|ಕೇಳಿಸ್ತಿದ|ಕೇಳಿಸುತ್ತ|ಇದ್ದೀರಾ",
    re.IGNORECASE)


def is_line_check(text: str) -> bool:
    """'Hello? Hello?' / 'can you hear me?' in the middle of a call."""
    return bool(_LINE_CHECK_RE.search(text.strip())) and len(text.split()) <= 6


# What a sneeze, cough, laugh or a word from someone nearby turns into in speech-to-text: one exclamation with no
# meaning as an answer. Not "yes"/"no"/"hello" (those mean something), and never a name, place or number.
_EXCLAMATIONS = {"hey", "hay", "hei", "hush", "shh", "shhh", "sh", "achoo", "atchoo", "aachoo", "achu", "ashoo", "choo",
                 "chu", "tchoo", "huh", "hah", "heh", "hmph", "ahem", "ugh", "ouch", "oops", "whoa", "wow", "tsk",
                 "psst", "ha-ha", "haha", "hahaha", "hehe", "lol", "bless you", "cough", "sneeze", "hic", "hoo", "hoh",
                 "hee", "hii", "eh", "ehh", "oi", "hu", "ho", "pff", "pfft", "ah-choo", "a-choo",
                 "హే", "హూ", "హా హా", "హ హ", "ಹೇ", "ಹ ಹ", "हे", "हाहा", "छी", "ஹே", "ஹா ஹா"}


def is_exclamation(text: str) -> bool:
    """A lone sound-word ("Hey!", "Hush!", "Achoo") that is almost always a sneeze, cough, laugh or someone nearby."""
    t = re.sub(r"[.,!?।…\"'()\[\]]", " ", text.lower()).strip()
    t = re.sub(r"\s+", " ", t)
    if not t or len(t.split()) > 2:
        return False
    return t in _EXCLAMATIONS or all(w in _EXCLAMATIONS for w in t.split())


def classify_short(text: str) -> str | None:
    """What a very short utterance is doing in the conversation:
    continuer ("hmm", "okay", "haan": I'm listening / yes), hesitation ("um", "uh": I'm thinking),
    hold ("wait", "one minute"), negative ("no", "mm-mm"). None for anything longer or contentful."""
    t = text.strip().lower()
    if _HOLD_RE.match(t):
        return "hold"
    words = [w.strip(".,!?।…-'\"") for w in t.split()]
    words = [w for w in words if w]
    if not words or len(words) > 3:
        return None if words else "hesitation"
    core = [w for w in words if w not in _PARTICLES] or words
    words = core
    joined = " ".join(words)
    if joined in _NEGATIVES or all(w in _NEGATIVES for w in words):
        return "negative"
    if all(w in _HESITATIONS for w in words):
        return "hesitation"
    if joined in _CONTINUERS or all(w in _CONTINUERS or w in _HESITATIONS for w in words):
        return "continuer"
    return None


def is_yes(text: str) -> bool:
    return bool(_YES_RE.match(text.strip()))


def is_no(text: str) -> bool:
    return bool(_NO_RE.search(text))


def locale_to_lang(locale: str | None) -> str | None:
    if not locale:
        return None
    return LOCALE_TO_LANG.get(locale.lower()) or (locale[:2].lower() if locale[:2].lower() in LANGUAGES else None)


def voice_mode() -> str:
    import os

    style = os.getenv("SARVAM_VOICE_STYLE", "one").strip().lower()
    return "native" if style in ("native", "per_language", "per-language") else "one"


def voice_for(lang: str, gender: str = "female", overrides: dict | None = None) -> str:
    """The voice for this language. In one-voice mode (default) the agent's single voice (overrides["all"]) is used
    for every language and per-language picks are ignored, so the voice never changes when the language does."""
    if overrides and overrides.get("all") and (voice_mode() == "one" or str(overrides["all"]).startswith(("clone:", "cartesia:"))):
        return overrides["all"]  # one voice for every language (a stock voice, or "clone:<id>" = a cloned voice)
    if overrides and overrides.get(lang):
        v = overrides[lang]
        azure_style = "neural" in v.lower() or "-" in v  # an Azure voice name: always per language
        if azure_style or voice_mode() == "native":
            return v
    info = LANGUAGES.get(lang) or LANGUAGES["en"]
    return info["voices"].get(gender) or info["voices"]["female"]


def _latin_word_count(text: str) -> int:
    return len([w for w in re.findall(r"[A-Za-z']+", text) if w.lower() not in _NEUTRAL_WORDS])


def _meaningful_word_count(text: str) -> int:
    words = [w.strip(".,!?।…-'\"") for w in text.lower().split()]
    return sum(1 for w in words if w not in _NEUTRAL_WORDS)


def script_lang_is_indic(text: str) -> bool:
    return any("\u0900" <= ch <= "\u0dff" for ch in text)


@dataclass
class LanguageDecision:
    lang: str
    switched: bool
    reason: str = ""
    offer: str | None = None  # on_request mode: ask the caller whether to switch to this language


@dataclass
class LanguageTracker:
    """Keeps the conversation in one language until there is clear evidence to switch."""

    current: str = "en"
    allowed: list[str] = field(default_factory=lambda: list(LANGUAGES))
    min_words_to_switch: int = 2
    # "follow" (default): answer in the language the caller is speaking, as soon as they say a clear sentence in it
    # (3+ real words; a word or two of English or another language inside a sentence is normal mixing and changes
    # nothing). "on_request": only switch when the caller asks (or says yes when offered). "auto": the old eager mode.
    mode: str = "follow"
    _pending: str | None = None
    offered: str | None = None
    _declined: set = field(default_factory=set)
    history: list[str] = field(default_factory=list)

    def update(self, text: str, stt_lang: str | None = None) -> LanguageDecision:
        before = self.current

        requested = detect_language_request(text)
        if requested and requested in self.allowed:
            self.offered = None
            self._chosen = True  # the caller picked a language themselves: never offer another one by ourselves
            return self._set(requested, before, "explicit request")
        if self.mode == "follow":
            return self._update_follow(text, stt_lang, before)
        if self.mode != "auto":
            return self._update_on_request(text, stt_lang, before)
        return self._update_auto(text, stt_lang, before)

    def _update_follow(self, text: str, stt_lang: str | None, before: str) -> LanguageDecision:
        """Mirror the caller like a good telecaller: Telugu -> Kannada -> Hindi mid-call, same voice.
        Noise, background voices and sneezes never get here (the call session drops them first)."""
        script_lang = detect_script_language(text)
        words = _meaningful_word_count(text)
        roman = None if script_lang else romanised_language(text)
        candidate = None
        if script_lang and script_lang != self.current:
            candidate = script_lang  # Kannada letters can't be Telugu
        elif roman and roman != self.current:
            candidate = roman  # "Nenu Hyderabad lo flat chustunnanu" = Telugu in English letters
        elif not script_lang and not roman and self.current != "en":
            # A real English sentence in a Telugu call ("Can you tell me the price of the 3 BHK?"), not Tenglish
            # ("Sarjapur road lo site visit Saturday ok na?").
            if _latin_word_count(text) >= 4 and looks_english(text) and not script_lang_is_indic(text):
                candidate = "en"
        elif not script_lang and not roman and self.current == "en" and stt_lang and stt_lang != "en" and not looks_english(text):
            candidate = stt_lang  # romanised Hindi/Telugu the speech service recognised ("aap ka project kahan hai")
        if not candidate or candidate not in self.allowed:
            self._pending = None
            return LanguageDecision(self.current, False)
        strong = words >= 3 or (candidate == "en" and _latin_word_count(text) >= 5)
        if strong or self._pending == candidate:
            return self._set(candidate, before, "caller switched")
        self._pending = candidate  # "ಹೌದು ಸರಿ": two words; switch if the next sentence is Kannada too
        return LanguageDecision(self.current, False, "waiting for more evidence")

    def _update_on_request(self, text: str, stt_lang: str | None, before: str) -> LanguageDecision:
        """Never switch by itself. If the caller clearly speaks another language, the agent asks once whether to switch;
        a yes (or carrying on in that language) switches, a no keeps the current language for the rest of the call."""
        script_lang = detect_script_language(text)
        if self.offered:
            offered, self.offered = self.offered, None
            if is_no(text):
                self._declined.add(offered)
                return LanguageDecision(self.current, False, "declined")
            carried_on = (script_lang == offered and _meaningful_word_count(text) >= 2) or (
                offered == "en" and not script_lang and _latin_word_count(text) >= 3 and looks_english(text))
            if is_yes(text) or carried_on:
                return self._set(offered, before, "accepted the offer")
            self._declined.add(offered)  # they answered something else: don't keep asking
            return LanguageDecision(self.current, False)

        if getattr(self, "_chosen", False):
            return LanguageDecision(self.current, False)
        candidate = None
        if script_lang and script_lang != self.current and _meaningful_word_count(text) >= 2:
            candidate = script_lang
        elif (not script_lang and self.current != "en" and stt_lang in (None, "en")
              and _latin_word_count(text) >= 4 and not script_lang_is_indic(text) and looks_english(text)):
            # A full English sentence in a Hindi/Telugu/Kannada call (a word or two of English is normal code-mixing).
            candidate = "en"
        if candidate and candidate in self.allowed and candidate not in self._declined:
            self._pending = None
            self.offered = candidate
            return LanguageDecision(self.current, False, "offer", offer=candidate)
        return LanguageDecision(self.current, False)

    def _update_auto(self, text: str, stt_lang: str | None, before: str) -> LanguageDecision:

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


# ---------------------------------------------------------------------------------------------------------------
# Speech-to-text sometimes hears Telugu (or Kannada) but writes it in Hindi letters: "मा दग्गर प्लॉट्स उन्नाई".
# Indian scripts line up letter for letter, so when the call is in Telugu/Kannada and the Devanagari text has no
# real Hindi words in it, we rewrite it in the call's own script ("మా దగ్గర ప్లాట్స్ ఉన్నాయి").
_HINDI_WORDS = re.compile(
    r"(?:^|\s)(है|हैं|हूँ|हूं|था|थी|थे|में|का|की|के|को|से|पर|नहीं|नही|क्या|मैं|मुझे|आप|आपका|आपको|हम|हाँ|हां|जी|"
    r"कर|करना|करो|करें|चाहिए|बोलिए|बताइए|और|लेकिन|भी|तो|यह|वह|ये|वो|कब|कहाँ|कितना|कितने|कौन|अभी|बहुत|ठीक|अच्छा)(?=[\s,.?!।]|$)")
_SCRIPT_OFFSET = {"te": 0x0C00 - 0x0900, "kn": 0x0C80 - 0x0900}
_SPECIAL = {  # Devanagari letters with no twin at the same place ("ै" is the "a" of flat/plan in Hindi spelling)
    "te": {"ॉ": "ా", "ै": "ా", "ऑ": "ఆ", "ऍ": "ఎ", "ॅ": "ె", "ऩ": "న", "ऴ": "ళ", "़": "", "।": ".", "॥": "."},
    "kn": {"ॉ": "ಾ", "ै": "ಾ", "ऑ": "ಆ", "ऍ": "ಎ", "ॅ": "ೆ", "ऩ": "ನ", "़": "", "।": ".", "॥": "."},
}


def _to_script(text: str, lang: str) -> str:
    import unicodedata

    off, special, out = _SCRIPT_OFFSET[lang], _SPECIAL[lang], []
    for ch in text:
        if ch in special:
            out.append(special[ch])
            continue
        cp = ord(ch)
        if 0x0900 <= cp <= 0x097F:
            twin = chr(cp + off)
            out.append(twin if unicodedata.name(twin, "") else "")
        else:
            out.append(ch)
    return "".join(out)


_VIRAMA = {"te": "\u0C4D", "kn": "\u0CCD"}


def _word_fix(word: str, lang: str) -> str:
    """Hindi drops the vowel at the end of a word ("प्लॉट" = plot) and writes "-ाई" where Telugu writes "-ాయి"."""
    base = 0x0C00 if lang == "te" else 0x0C80
    is_cons = lambda c: base + 0x15 <= ord(c) <= base + 0x39  # noqa: E731
    is_sign = lambda c: base + 0x3E <= ord(c) <= base + 0x4C  # noqa: E731
    ii = {"te": ("ఇ", "ఈ"), "kn": ("ಇ", "ಈ")}[lang]
    ya = {"te": "య", "kn": "ಯ"}[lang]
    vi = {"te": ("ి", "ీ"), "kn": ("ಿ", "ೀ")}[lang]
    out = ""
    for i, c in enumerate(word):
        if c in ii and out and (is_sign(out[-1]) or is_cons(out[-1])):
            out += ya + vi[0]  # "-ाई" is "-ాయి" (short i) in Telugu/Kannada
        else:
            out += c
    # English words end in a consonant ("प्लॉट" = plot, "साइट" = site): only after a long vowel or in "-ts",
    # since Telugu/Kannada words themselves end in a vowel ("దగ్గర", "ఒక").
    core = out.rstrip(".,?!")
    long_signs = {chr(base + o) for o in (0x3E, 0x40, 0x47, 0x48, 0x4B, 0x4C)}
    if len(core) > 2 and is_cons(core[-1]) and (core[-2] in long_signs or (core[-2] == _VIRAMA[lang] and core[-1] in "సಸ")):
        out = core + _VIRAMA[lang] + out[len(core):]
    return out


# Everyday words that give the language away once the text is in the right script.
_TE_MARKERS = re.compile(r"(లో|ఉన్నాయి|ఉంది|కావాలి|నేను|మీరు|చెప్పండి|లేదు|అవును|అండి|ఏంటి|ఎంత|ఏంత|మా|మీ|నాకు|మాకు|వస్తా|చేస్తా|ఆలోచిస్త|దగ్గర|ఇక్కడ|అక్కడ)(?=[\s.,?!]|$)")
_KN_MARKERS = re.compile(r"(ಬೇಕು|ಅಲ್ಲಿ|ಇಲ್ಲ|ನಾನು|ನೀವು|ಹೇಳಿ|ಇದೆ|ಇವೆ|ಹೌದು|ನಮಗೆ|ನನಗೆ|ನನ್ಗೆ|ಎಷ್ಟು|ಏನು|ಮಾಡಿ|ಬನ್ನಿ|ಹತ್ರ|ರೀ)(?=[\s.,?!]|$)")


def fix_wrong_script(text: str, call_lang: str) -> str:
    """Telugu/Kannada speech that came back in Hindi letters, rewritten in the right script. Real Hindi is left alone.
    In a Telugu or Kannada call the call's language is used; otherwise everyday words decide (or nothing changes)."""
    if detect_script_language(text) != "hi" or _HINDI_WORDS.search(text):
        return text
    convert = lambda lang: " ".join(_word_fix(w, lang) for w in _to_script(text, lang).split(" "))  # noqa: E731
    if call_lang in _SCRIPT_OFFSET:
        return convert(call_lang)
    te, kn = convert("te"), convert("kn")
    te_hits, kn_hits = len(_TE_MARKERS.findall(te)), len(_KN_MARKERS.findall(kn))
    if te_hits > kn_hits:
        return te
    if kn_hits > te_hits:
        return kn
    return text


# The caller is done: goodbye, thanks-and-no, not interested, call me later, wrong number. Priya may only hang up
# after one of these (or after a booking / do-not-call / transfer), never because she didn't understand a sentence.
CLOSING_PATTERNS = re.compile("|".join([
    r"\bbye\b", r"good\s*bye", r"\bthank(s| you)\b", r"that'?s\s+all", r"not\s+interested", r"no\s+thanks?", r"\blater\b",
    r"wrong\s+number", r"don'?t\s+want", r"\bbusy\b", r"call\s+(me\s+)?(back|later|tomorrow)",
    r"interest\s+ledu", r"vaddu", r"\bvadhu\b", r"untanu", r"\bbeda\b", r"\bbeku\s*illa", r"nahi\s+chahiye", r"nahin\s+chahiye",
    r"\bvenda(m)?\b", r"dhanyavad", r"\bnandri\b", r"tarvata", r"tharvatha", r"baad\s+mein", r"\bnanri\b",
    r"థాంక్", r"ధన్యవాదాలు", r"వద్దు", r"ఇంట్రెస్ట్\s+లేదు", r"ఆసక్తి\s+లేదు", r"ఉంటాను", r"తర్వాత", r"బై", r"బిజీ", r"రాంగ్\s+నంబర్",
    r"ಥ್ಯಾಂಕ್", r"ಧನ್ಯವಾದ", r"ಬೇಡ", r"ಆಮೇಲೆ", r"ಬೈ", r"ಬ್ಯುಸಿ", r"interest\s+ಇಲ್ಲ",
    r"धन्यवाद", r"शुक्रिया", r"नहीं\s+चाहिए", r"बाद\s+में", r"बाय", r"बिज़ी|बिजी", r"इंटरेस्ट\s+नहीं", r"रखता\s+हूँ|रखती\s+हूँ", r"गलत\s+नंबर",
    r"நன்றி", r"வேண்டாம்", r"அப்புறம்", r"பை\b", r"பிஸி",
]), re.IGNORECASE)

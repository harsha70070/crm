from datetime import datetime

from app.voice.audio import pcm16_to_ulaw, resample_pcm16, tone, ulaw_to_pcm16
from app.voice.languages import (OPT_OUT_PATTERNS, VOICEMAIL_PATTERNS, LanguageTracker, detect_language_request,
                                 detect_script_language, voice_for)
from app.voice.tools import parse_when


def test_script_detection():
    assert detect_script_language("నాకు బట్టల షాప్ ఉంది") == "te"
    assert detect_script_language("ನನ್ನದು ಬೇಕರಿ ಇದೆ") == "kn"
    assert detect_script_language("मुझे ज़्यादा ग्राहक चाहिए") == "hi"
    assert detect_script_language("I run a pharmacy") is None


def test_explicit_requests():
    assert detect_language_request("Telugu lo matladandi please") == "te"
    assert detect_language_request("Kannadadalli maathadi") == "kn"
    assert detect_language_request("Hindi mein baat karein?") == "hi"
    assert detect_language_request("can you speak in English") == "en"
    assert detect_language_request("I am fine") is None


def test_tracker_switches_and_hysteresis():
    t = LanguageTracker(current="en", allowed=["en", "hi", "te", "kn"], mode="auto")
    assert t.update("ok", stt_lang="hi").switched is False          # short neutral word: no flip
    d = t.update("నాకు బట్టల షాప్ ఉంది")
    assert d.switched and d.lang == "te" and d.reason == "script"
    assert t.update("ok").switched is False                          # stays in Telugu
    d = t.update("Hindi mein baat karo")
    assert d.lang == "hi" and d.reason == "explicit request"
    d = t.update("Sorry, I'm not interested at all")                 # text channel, plain English
    assert d.lang == "en"
    assert t.history == ["en", "te", "hi"] or "te" in t.history


def test_tracker_respects_allowed_languages():
    t = LanguageTracker(current="en", allowed=["en", "hi"])
    assert t.update("నాకు బట్టల షాప్ ఉంది").switched is False


def test_opt_out_and_voicemail_in_all_languages():
    for s in ["Please don't call me again", "मुझे कॉल मत करो", "నాకు కాల్ చేయకండి", "ದಯವಿಟ್ಟು ಕಾಲ್ ಮಾಡಬೇಡಿ", "call mat karo"]:
        assert OPT_OUT_PATTERNS.search(s), s
    assert VOICEMAIL_PATTERNS.search("The number you are calling is switched off")
    assert not OPT_OUT_PATTERNS.search("Yes please call me tomorrow")


def test_voices():
    assert voice_for("te", "female") == "te-IN-ShrutiNeural"
    assert voice_for("kn", "male") == "kn-IN-GaganNeural"
    assert voice_for("hi", "female", {"hi": "hi-IN-CustomNeural"}) == "hi-IN-CustomNeural"


def test_parse_when_multilingual():
    base = datetime(2026, 12, 7, 18, 0)
    assert parse_when("tomorrow 11 am", base=base) == datetime(2026, 12, 8, 11, 0)
    assert parse_when("kal 4 baje", base=base) == datetime(2026, 12, 8, 16, 0)
    assert parse_when("కల్ కాదు, రేపు సాయంత్రం 5 గంటలకు", base=base) == datetime(2026, 12, 8, 17, 0)
    assert parse_when("ನಾಳೆ ಬೆಳಿಗ್ಗೆ 10 ಗಂಟೆಗೆ", base=base) == datetime(2026, 12, 8, 10, 0)
    assert parse_when("परसों दोपहर 2 बजे", base=base) == datetime(2026, 12, 9, 14, 0)
    assert parse_when("", iso="2026-12-10T15:30", base=base) == datetime(2026, 12, 10, 15, 30)
    assert parse_when("whenever", base=base) is None


def test_ulaw_roundtrip_and_resample():
    pcm = tone(200, 8000, 440, 0.5)
    back = ulaw_to_pcm16(pcm16_to_ulaw(pcm))
    import numpy as np

    a = np.frombuffer(pcm, "<i2").astype(float)
    b = np.frombuffer(back, "<i2").astype(float)
    assert len(a) == len(b)
    assert np.max(np.abs(a - b)) < 0.04 * 32768  # mu-law is lossy but close
    assert len(resample_pcm16(pcm, 8000, 16000)) == len(pcm) * 2


def test_real_estate_agent_tools_and_opening():
    from types import SimpleNamespace

    from app.compliance import opening_discloses_ai
    from app.seed import REAL_ESTATE_AGENT
    from app.voice.tools import tools_for

    agent = SimpleNamespace(**REAL_ESTATE_AGENT)
    upd = next(t for t in tools_for(agent) if t["name"] == "update_lead")["parameters"]["properties"]
    for f in ("configuration", "home_loan", "preferred_location", "site_visit", "purpose"):
        assert f in upd
    assert "2 BHK" in upd["configuration"]["description"]
    sched = next(t for t in tools_for(agent) if t["name"] == "schedule_callback")
    assert "site_visit" in sched["parameters"]["properties"]["type"]["enum"]
    for lang, line in REAL_ESTATE_AGENT["opening_lines"].items():
        assert "AI" not in line, lang  # introduces herself like a person (honest if asked)


def test_short_english_does_not_pull_out_of_indian_language():
    from app.voice.languages import LanguageTracker
    t = LanguageTracker(current="kn", allowed=["en", "hi", "te", "kn"])
    assert t.update("OK fine", "en").lang == "kn"            # code-mixed filler words
    assert t.update("ಹೌದು, site visit ಬೇಕು", "kn").lang == "kn"
    assert t.update("Can we please talk in English now", "en").lang == "en"  # explicit / full sentence


def test_low_confidence_language_ignored():
    import json

    from app.voice.stt.sarvam_stt import parse_message
    assert parse_message(json.dumps({"type": "transcript.final", "text": "ok", "language": "en-IN", "language_confidence": 0.4}))[2] is None
    assert parse_message(json.dumps({"type": "transcript.final", "text": "ಹೌದು", "language": "kn-IN", "language_confidence": 0.95}))[2] == "kn-IN"


def test_switch_only_on_request_with_one_polite_offer():
    from app.voice.languages import asks_language_change, is_noise_word
    t = LanguageTracker(current="en", allowed=["en", "hi", "te", "kn"], mode="on_request")
    d = t.update("నేను ఇన్వెస్ట్మెంట్ కోసం చూస్తున్నాను")
    assert not d.switched and d.offer == "te"                          # spoke Telugu: agent asks, doesn't switch
    assert t.update("no, English is fine").lang == "en"                # declined
    assert t.update("నాకు ప్లాట్ కావాలి అండి").offer is None             # not asked again
    assert t.update("Hindi mein baat karte hai").lang == "hi"          # explicit request always works
    assert t.update("not Hindi, can we talk in Telugu?").lang == "te"  # last language named wins
    t2 = LanguageTracker(current="en", allowed=["en", "te", "kn"], mode="on_request")
    assert t2.update("ನನಗೆ 3 BHK ಬೇಕು ರೀ").offer == "kn"
    assert t2.update("ಹೌದು").switched                                  # yes to the offer
    assert asks_language_change("can you change the language?")
    assert is_noise_word("Okay.") and is_noise_word("హ్మ్") and not is_noise_word("haan, 2 BHK")


def test_sir_madam_not_in_every_sentence():
    from app.voice.naturalness import Naturalizer
    n = Naturalizer()
    out = []
    for t in ["Okay sir, got it.", "Sure madam, 2 BHK from 95 lakh, madam.", "సరే అండి సార్, అర్థమైంది అండి.", "ಸರಿ ಸರ್ ಅಂಡಿ, ಗೊತ್ತಾಯ್ತು."]:
        n.new_turn(); out.append(n.clean(t))
    assert out[0] == "Okay, got it."                         # never sir/madam
    assert "madam" not in out[1].lower() and out[1].startswith("Sure, 2 BHK")
    assert "సార్" not in out[2] and out[2].count("అండి") == 1
    assert "ಸರ್" not in out[3] and "ಅಂಡಿ" not in out[3]


def test_lone_okay_is_not_an_answer_to_an_open_question():
    from app.voice.session import _OPEN_QUESTION_RE
    assert _OPEN_QUESTION_RE.search("Which city are you looking at?")
    assert _OPEN_QUESTION_RE.search("మీకు budget ఎంత?")
    assert not _OPEN_QUESTION_RE.search("Shall I book Sunday 4 PM?")
    assert not _OPEN_QUESTION_RE.search("తెలుగులో మాట్లాడదామా?")


def test_short_sounds_are_understood():
    from app.voice.languages import classify_short as c
    assert c("hmm") == "continuer" and c("అవును అండి") == "continuer" and c("haan ji") == "continuer"
    assert c("umm") == "hesitation" and c("uh") == "hesitation"
    assert c("one minute please") == "hold" and c("ఒక్క నిమిషం") == "hold" and c("ಒಂದ್ ನಿಮಿಷ") == "hold"
    assert c("no sir") == "negative" and c("లేదు") == "negative"
    assert c("I want 3 BHK in Whitefield") is None


def test_stt_url_uses_real_sarvam_vad_settings():
    from urllib.parse import parse_qs, urlparse
    from app.voice.stt.sarvam_stt import realtime_url
    q = parse_qs(urlparse(realtime_url(16000, noise_filter=True, keyterms=["Nest Greens", "Tellapur"])).query)
    assert q["threshold"] == ["0.5"] and q["min_speech_duration_ms"] == ["150"] and q["mode"] == ["verbatim"]
    assert "Tellapur" in q["keyterms"][0] and "positive_speech_threshold" not in q


def test_spoken_text_cleanup():
    from app.voice.naturalness import Naturalizer
    n = Naturalizer(); n.new_turn()
    assert n.clean("**Nest Greens**: 2/3 BHK, 1,250-1,350 sq ft from ₹88 L 😊") == \
        "Nest Greens: 2 or 3 BHK, 1,250 to 1,350 square feet from ₹88 lakh"
    assert n.clean("Is there anything else I can help you with?") == ""          # trailing bot line dropped
    n.new_turn()
    assert "Nest Meadows, Sarjapur Road, Nest Habitat" in n.clean("तीन प्रोजेक्ट हैं:\n1. Nest Meadows, Sarjapur Road\n2. Nest Habitat")
    assert "से" in n.clean("2 BHK 1,180-1,300 sq ft है")
    n.new_turn()
    assert n.clean("Is there anything else I can help you with?")                  # alone it's still said


def test_guard_rails_in_all_languages():
    from app.voice.languages import OPT_OUT_PATTERNS as O, VOICEMAIL_PATTERNS as V, is_line_check
    assert all(O.search(x) for x in ["మళ్ళీ కాల్ చేయొద్దు", "ಮತ್ತೆ ಕಾಲ್ ಮಾಡ್ಬೇಡಿ", "mujhe dobara call mat karna", "remove me from your list"])
    assert all(V.search(x) for x in ["మీరు డయల్ చేసిన నంబర్ ప్రస్తుతం అందుబాటులో లేదు", "The number you have dialled is switched off"])
    assert is_line_check("Hello? Hello?") and is_line_check("వినిపిస్తుందా?") and not is_line_check("hello I want a 3 BHK in Whitefield please")


def test_live_call_findings():
    from app.voice.languages import OPT_OUT_PATTERNS as O, LanguageTracker, detect_language_request
    assert O.search("Marikalcheyodu.") and not O.search("tension cheyoddu")      # romanised Telugu opt-out
    assert detect_language_request("Kannadali matadi.") == "kn"
    t = LanguageTracker(current="te", allowed=["en", "te"], mode="on_request")
    assert t.update("Tell me about all your projects").offer == "en"          # one English sentence -> offer
    assert t.update("My budget is thirty lakhs").lang == "en"                  # kept talking English = yes
    t2 = LanguageTracker(current="en", allowed=["en", "te"], mode="on_request")
    t2.update("Can we talk in Telugu?")
    assert t2.update("But yet be a mile accurate today").offer is None         # chosen language is final


def test_never_half_a_sentence():
    from app.voice.naturalness import Naturalizer
    n = Naturalizer(); n.new_turn()
    out = [n.clean(x) for x in ["Thirty lakhs, okay.", "Which city?", "In Hyderabad, we have plots.", "In Bengaluru,",
                                "Nest Grove has plots.", "So, which city works for you?"]]
    assert out[3] == "" and out[4] == "" and out[5] == "So, which city works for you?"


def test_romanised_and_short_yes():
    from app.voice.languages import OPT_OUT_PATTERNS as O, looks_english
    assert O.search("Marie-Callche Yoddu")
    assert looks_english("Yes it is a good time") and not looks_english("Mujhe mein garcha ke")


def test_background_voices_are_ignored():
    import asyncio
    from app.models import Agent
    from app.seed import REAL_ESTATE_AGENT
    from app.voice.session import CallSession

    class T:
        mode = "text"; sample_rate = 16000
        async def send_event(self, e): pass
        async def clear_audio(self): pass

    s = CallSession(call_id=0, agent=Agent(**REAL_ESTATE_AGENT), lead=None, transport=T(), campaign_vars={})
    s.stt = object(); s.tracker.current = "kn"
    def utter(level, text):
        s._utt_levels = [level] * 30
        return s._is_background(text, None)
    assert not utter(4000, "ನನಗೆ ಎರಡು BHK ಬೇಕು") and not utter(3600, "ಬಜೆಟ್ ಎರಡು ಕೋಟಿ")   # caller learned
    assert utter(900, "ಅವರು ಬರ್ತಾರೆ ನಾಳೆ")                                            # far quieter: someone else
    assert utter(1800, "कोण रचित ना आता पडली")                                        # quieter + other language
    assert not utter(3800, "Hindi mein baat karte hain")                             # a request always counts
    assert not utter(3900, "ಸರಿ, Sunday ಬರ್ತೀನಿ")


def test_tamil():
    from app.voice.languages import (LanguageTracker, OPT_OUT_PATTERNS as O, classify_short, detect_language_request,
                                     detect_script_language, is_line_check)
    from app.voice.phrases import phrase
    assert detect_language_request("Tamil la pesunga") == "ta" and detect_language_request("தமிழ்ல பேசுங்க") == "ta"
    assert detect_script_language("எனக்கு சென்னையில 2 BHK வேணும்") == "ta"
    t = LanguageTracker(current="en", allowed=["en", "hi", "te", "kn", "ta"], mode="on_request")
    assert t.update("எனக்கு சென்னையில வீடு வேணும்").offer == "ta" and t.update("ஆமா").lang == "ta"
    assert classify_short("ஆமா") == "continuer" and classify_short("ஒரு நிமிஷம்") == "hold" and classify_short("வேண்டாம்") == "negative"
    assert O.search("இனிமே கால் பண்ணாதீங்க") and is_line_check("ஹலோ ஹலோ")
    assert phrase("offer_switch", "ta") == "தமிழ்ல பேசலாமா?"


def test_no_acknowledgement_at_the_start_of_every_reply():
    from app.voice.naturalness import Naturalizer
    n = Naturalizer()
    out = []
    for t in [["అవునా అండి. మీకు 2 BHK కావాలా?"], ["సరే అండి,", "3 BHK అంటే మంచి space."], ["సరే అండి, 90 lakhs budget."],
              ["Okay, got it.", "Which day works?"]]:
        n.new_turn(); out.append([n.clean(x) for x in t])
    assert out[0][0].startswith("అవునా అండి")          # early in the call: fine
    assert out[2][0] == "90 lakh budget." and out[3][0] == ""
    n.allow_ack_next = True; n.new_turn()
    assert n.clean("సరే అండి, తెలుగులోనే మాట్లాడుదాం.").startswith("సరే అండి")  # right after a language switch


def test_greeting_sounds_like_a_person():
    from app.seed import REAL_ESTATE_AGENT
    assert all("AI" not in v for v in REAL_ESTATE_AGENT["opening_lines"].values())


def test_sneeze_and_cough_words_are_not_answers():
    from app.voice.languages import is_exclamation as e
    assert e("Hey!") and e("Hush!") and e("Achoo.") and e("hey hey")
    assert not e("Hey, I want a 3 BHK") and not e("Chennai") and not e("yes") and not e("haan") and not e("hello")


def test_level_gate_turns_down_far_voices_but_keeps_the_caller():
    import numpy as np
    from app.voice.isolation import LevelGate

    def frame(amp):
        t = np.arange(320) / 16000
        return (amp * np.sin(2 * np.pi * 220 * t)).astype(np.int16).tobytes()

    def rms(b):
        a = np.frombuffer(b, dtype=np.int16).astype(np.float32)
        return float(np.sqrt(np.mean(a * a)))

    g = LevelGate(16000)
    far = frame(500)
    assert g.process(far, rms(far)) == far                      # caller level unknown yet: untouched
    g.set_caller_level(4000.0)
    for _ in range(30):                                          # 0.6 s of TV-level sound: turned down
        out = g.process(far, rms(far))
    assert rms(out) < 0.2 * rms(far)
    near = frame(5000)
    assert g.process(near, rms(near)) == near                    # the caller: untouched
    soft = frame(400)                                            # the caller's soft word ending right after
    assert g.process(soft, rms(soft)) == soft                    # inside the 400 ms hold: untouched


def test_voice_isolation_off_without_license_and_safe_without_model(monkeypatch):
    import asyncio
    from app.voice import isolation

    monkeypatch.delenv("AIC_SDK_LICENSE", raising=False)
    assert not isolation.isolation_enabled() and isolation.status()["on"] is False
    monkeypatch.setenv("AIC_SDK_LICENSE", "test-key")
    monkeypatch.setattr(isolation, "_MODEL", None)
    monkeypatch.setattr(isolation, "start_background_load", lambda: None)
    got = []
    iso = isolation.VoiceIsolator(16000, got.append, asyncio.new_event_loop())
    assert not iso.active
    iso.push(b"\x01\x00" * 320)
    assert got == [b"\x01\x00" * 320]                            # no model yet: audio passes straight through


def test_native_voice_per_language(monkeypatch):
    monkeypatch.setenv("SARVAM_VOICE_STYLE", "native")  # per-language voices
    from app.voice.tts import sarvam_tts as st
    monkeypatch.delenv("SARVAM_VOICES", raising=False)
    st._BAD_SPEAKERS.clear()
    r = st.build_request("నమస్తే", "te", "", 16000)
    assert r["speaker"] == "kavitha_te_narration" and r["model"] == "bulbul:v4-flash" and r["enable_preprocessing"]
    assert st.build_request("ನಮಸ್ಕಾರ", "kn", "", 16000)["model"] == "bulbul:v3"
    monkeypatch.setenv("SARVAM_VOICES", '{"te": "kavitha_te_narration"}')
    assert st.build_request("x", "te", "", 16000)["speaker"] == "kavitha_te_narration"
    monkeypatch.setenv("SARVAM_VOICE_STYLE", "single")
    assert st.build_request("x", "te", "", 16000)["speaker"] == "priya"


def test_refused_native_voice_falls_back(monkeypatch):
    monkeypatch.setenv("SARVAM_VOICE_STYLE", "native")  # per-language voices
    import asyncio
    from app.voice.tts import sarvam_tts as st
    monkeypatch.delenv("SARVAM_VOICES", raising=False)
    st._BAD_SPEAKERS.clear()
    import base64, io, wave
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b"\x00\x01" * 1600)
    wav = base64.b64encode(buf.getvalue()).decode()
    seen = []

    class R:
        def __init__(self, code, body): self.status_code, self._b, self.text = code, body, str(body)
        def json(self): return self._b

    async def post(url, json=None, headers=None):
        seen.append(json["speaker"])
        return R(400, {"error": "invalid speaker"}) if json["speaker"] == "kavitha_te_narration" else R(200, {"audios": [wav]})

    t = st.SarvamTTS(16000); t._client.post = post
    async def run(): return b"".join([p async for p in t.stream("నమస్తే", "te", "")])
    assert asyncio.run(run()) and seen == ["kavitha_te_narration", "priya"]
    assert st.pick_speaker("te", "") == "priya"                      # remembered for the rest of the run
    st._BAD_SPEAKERS.clear()


def test_cartesia_falls_back_to_sarvam(monkeypatch):
    import asyncio
    from app.voice.tts import cartesia_tts as ct
    monkeypatch.setenv("CARTESIA_API_KEY", "sk_car_test")
    monkeypatch.setenv("CARTESIA_VOICES", '{"te": "voice-te"}')
    t = ct.CartesiaTTS(16000)

    class R:
        status_code = 402; content = b""
        def raise_for_status(self): raise RuntimeError("402 out of credit")

    async def post(*a, **k): return R()
    t._client.post = post
    async def sarvam(text, lang, voice, rate="+0%"):
        yield b"\x01\x00" * 160
    t._fallback.stream = sarvam
    async def run(v): return b"".join([p async for p in t.stream("నమస్తే", "te", v)])
    assert asyncio.run(run("cartesia:voice-te")) == b"\x01\x00" * 160 and t._off  # Sarvam spoke; Cartesia off for the call
    calls = []
    async def post2(*a, **k): calls.append(1); return R()
    t2 = ct.CartesiaTTS(16000); t2._client.post = post2; t2._fallback.stream = sarvam
    async def run2(): return b"".join([p async for p in t2.stream("నమస్తే", "te", "priya")])
    assert asyncio.run(run2()) == b"\x01\x00" * 160 and not calls  # a Sarvam voice never goes to Cartesia


def test_language_name_in_any_script_and_repeated():
    from app.voice.languages import LanguageTracker, detect_language_request as d
    assert d("Telugu Telugu.") == "te"
    assert d("కన్నడ") == "kn" and d("కన్నడలో మాట్లాడండి") == "kn" and d("कन्नड़") == "kn"
    assert d("இங்கிலீஷ்ல பேசுங்க") == "en" and d("तमिल में बोलो") == "ta"
    assert d("I don't know Kannada") is None and d("Telugu raadu") is None
    assert d("Tamil Nadu lo flat kavali") is None and d("I live near Telugu Talli flyover") is None
    t = LanguageTracker(current="te", allowed=["en", "hi", "te", "kn", "ta"], mode="on_request")
    assert t.update("కన్నడ").switched and t.current == "kn"



def test_one_voice_per_reply_for_mixed_telugu_english():
    import asyncio
    import types
    from app.voice.session import CallSession

    q = asyncio.Queue()
    fake = types.SimpleNamespace(transport=types.SimpleNamespace(mode="text"), tts=None, _speak_q=q, _voice_lang="en",
                                 tracker=types.SimpleNamespace(current="en"))
    fake.lang = "en"

    async def run():
        for part in ["Hmm, okay.", "Sarjapur Road లో plots లేవండి.", "Nest Grove is BIAAPA approved.", "మీ budget ఎంత?"]:
            await CallSession._enqueue(fake, part)
        await CallSession._enqueue(fake, "ಕನ್ನಡದಲ್ಲಿ ಮಾತಾಡೋಣವಾ?", sticky=False)
        await CallSession._enqueue(fake, "Okay.")
        return [q.get_nowait()[1] for _ in range(q.qsize())]

    # the opening "Hmm, okay." comes before any Telugu, so it keeps the voice already in use
    assert asyncio.run(run()) == ["en", "te", "te", "te", "kn", "te"]


def test_english_opening_waits_for_the_telugu_sentence():
    import asyncio
    import types
    from app.voice.session import CallSession

    q = asyncio.Queue()
    fake = types.SimpleNamespace(transport=types.SimpleNamespace(mode="text"), tts=None, _speak_q=q, _voice_lang="en",
                                 messages=[{"role": "user", "content": "Nenu oka plot alochistunnanu."}])
    fake.lang = "en"
    fake._enqueue = lambda *a, **k: CallSession._enqueue(fake, *a, **k)
    fake._may_reply_in_other_script = lambda: CallSession._may_reply_in_other_script(fake)

    async def run():
        held = [] if fake._may_reply_in_other_script() else None
        for part in ["Hmm,", "Sarjapur Road లో plots లేవండి.", "Nest Grove is BIAAPA approved."]:
            await CallSession._enqueue_reply(fake, part, held)
        return [q.get_nowait()[:2] for _ in range(q.qsize())]

    assert asyncio.run(run()) == [("Hmm,", "te"), ("Sarjapur Road లో plots లేవండి.", "te"), ("Nest Grove is BIAAPA approved.", "te")]


def test_hindi_female_verbs_and_wrong_particles():
    from app.voice.naturalness import fix_grammar
    assert fix_grammar("मैं आपको details भेज देता हूँ।", "hi") == "मैं आपको details भेज देती हूँ।"
    assert fix_grammar("ठीक है, मैं समझ गया।", "hi") == "ठीक है, मैं समझ गई।"
    assert fix_grammar("मैं कॉल करूंगा।", "hi") == "मैं कॉल करूंगी।"
    assert fix_grammar("लोग आते हैं, वह आता है।", "hi") == "लोग आते हैं, वह आता है।"
    assert fix_grammar("मैं कॉल करूंगा।", "hi", female=False) == "मैं कॉल करूंगा।"
    assert fix_grammar("ಸರಿ ಅಂಡಿ, ನಾಳೆ ಬನ್ನಿ.", "kn") == "ಸರಿ, ನಾಳೆ ಬನ್ನಿ."


def test_maa_daggara_and_telugu_in_hindi_letters():
    from app.voice.languages import fix_wrong_script
    from app.voice.naturalness import fix_grammar
    assert fix_grammar("మాది దగ్గర అన్ని plots available ఉన్నాయి.", "te") == "మా దగ్గర అన్ని plots available ఉన్నాయి."
    assert fix_grammar("ఆ project మాది.", "te") == "ఆ project మాది."
    assert fix_grammar("Madi daggara plots unnai.", "te") == "Maa daggara plots unnai."
    assert fix_wrong_script("मा दग्गर प्लॉट्स उन्नाई", "te") == "మా దగ్గర ప్లాట్స్ ఉన్నాయి"
    assert fix_wrong_script("गचीबौली लो फ्लैट कावालि", "te") == "గచీబౌలీ లో ఫ్లాట్ కావాలి"
    assert fix_wrong_script("मुझे हिंदी में बात करनी है", "te") == "मुझे हिंदी में बात करनी है"  # real Hindi stays
    assert fix_wrong_script("मा दग्गर प्लॉट्स उन्नाई", "en") == "మా దగ్గర ప్లాట్స్ ఉన్నాయి"
    assert fix_wrong_script("नन्गे बेंगलूरल्लि फ्लॅट बेकु", "en").endswith("ಬೇಕು")
    assert fix_wrong_script("नमस्ते", "en") == "नमस्ते"


def test_prices_bhk_and_lone_particles_are_said_naturally():
    from app.voice.naturalness import fix_grammar
    assert fix_grammar("3 BHK 1.45 crore నుండి మొదలవుతుంది.", "te") == "three BHK ఒక కోటి 45 లక్షల నుండి మొదలవుతుంది."
    assert fix_grammar("3 BHK starts at Rs 1.45 Cr.", "en") == "3 BHK starts at Rs 1 crore 45 lakh."
    assert fix_grammar("2 BHK 62.5 ಲಕ್ಷ", "kn") == "two BHK 62 ಲಕ್ಷ 50 ಸಾವಿರ"
    assert fix_grammar("2 లేదా 3 BHK కావాలా?", "te") == "two లేదా three BHK కావాలా?"
    assert fix_grammar("Sarjapur Road ఆ, Whitefield ఆ?", "te") == "Sarjapur Roadఆ, Whitefieldఆ?"
    assert fix_grammar("ఆ project బాగుంది.", "te") == "ఆ project బాగుంది."  # "that project": untouched


def test_one_voice_for_every_language(monkeypatch):
    monkeypatch.delenv("SARVAM_VOICE_STYLE", raising=False)
    from app.voice.languages import voice_for
    from app.voice.tts.sarvam_tts import build_request, pick_speaker
    old_picks = {"te": "kavitha_te_narration", "kn": "ishita"}  # per-language picks from before are ignored
    assert {pick_speaker(l, voice_for(l, "female", old_picks)) for l in ("te", "kn", "ta", "hi", "en")} == {"priya"}
    chosen = {**old_picks, "all": "neha"}
    assert {pick_speaker(l, voice_for(l, "female", chosen)) for l in ("te", "kn", "ta", "hi", "en")} == {"neha"}
    body = build_request("ಸರಿ", "kn", voice_for("kn", "female", chosen), 16000)
    assert body["speaker"] == "neha" and body["model"] == "bulbul:v3" and body["language_code"] == "kn-IN"


def test_follow_the_caller_mid_call():
    from app.voice.languages import LanguageTracker
    t = LanguageTracker(current="te", allowed=["en", "hi", "te", "kn", "ta"])
    assert not t.update("Sarjapur road lo site visit Saturday ok na?", "en").switched  # Tenglish stays Telugu
    assert t.update("ನಾನು ಬೇರೆದ್ರಲ್ಲೇ ತಗೊಳ್ಳೋಣ ಅಂತ ಅನ್ಕೊತಿದ್ದೀವಿ", "kn").switched and t.current == "kn"
    assert t.update("हाँ नहीं वो नहीं, इसका तो हमने यहाँ पे देखने के लिए सोच रहे", "hi").switched and t.current == "hi"
    assert not t.update("ok", "en").switched
    assert not t.update("ಹೌದು ಸರಿ", "kn").switched  # two words: wait for the next sentence
    assert t.update("ಆಯ್ತು ಬನ್ನಿ ನೋಡೋಣ", "kn").switched and t.current == "kn"
    assert t.update("Can you tell me the price of the three BHK flat?", "en").switched and t.current == "en"


def test_romanised_indian_languages_switch_too():
    from app.voice.languages import LanguageTracker, romanised_language
    assert romanised_language("Nenu Hyderabad lo mudu bedroom flat chustunnanu.") == "te"
    assert romanised_language("Nanage Whitefield alli flat beku") == "kn"
    assert romanised_language("Mujhe Chennai mein flat chahiye") == "hi"
    assert romanised_language("I want a two bedroom flat in Whitefield, Bangalore.") is None
    assert romanised_language("Hello, yes tell me.") is None
    t = LanguageTracker(current="en", allowed=["en", "hi", "te", "kn", "ta"])
    assert t.update("Nenu Hyderabad lo mudu bedroom flat chustunnanu.", "en").switched and t.current == "te"
    assert not t.update("Sarjapur road lo site visit Saturday ok na?", "en").switched  # Tenglish in a Telugu call


def test_priya_may_only_hang_up_when_the_caller_is_done():
    import types
    from app.voice.session import CallSession

    def may(last, hint=None):
        fake = types.SimpleNamespace(outcome_hint=hint, stt=object(), messages=[{"role": "user", "content": last}])
        return CallSession._may_hang_up(fake)
    assert not may("Nenoka plato nuktundana nuktunda.")      # garbled: ask again, don't hang up
    assert not may("Sare, con Pallilo Plata.")
    assert may("Okay, no problem. Thank you.")
    assert may("సరే, ఉంటాను అండి")
    assert may("Naaku interest ledu")
    assert may("अभी नहीं, बाद में बात करते हैं")
    assert may("anything", hint="qualified")

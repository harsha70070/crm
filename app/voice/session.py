"""The real-time conversation engine.

One CallSession per live call. It is transport-agnostic: the same code drives a phone
call (Exotel/Twilio audio), a browser voice call, a text simulator, or a demo call.

Latency design (target: first audio < 1 s after the caller stops talking):
- Azure STT streams partials; end-of-turn is set by STT_SEGMENTATION_SILENCE_MS.
- The LLM response is streamed and cut into sentences; each sentence goes to TTS as
  soon as it is complete, while the LLM keeps generating (pipelining).
- TTS audio is streamed to the caller chunk-by-chunk.
- If the LLM is slow to start, a short filler ("సరే అండి...") is spoken.
- Barge-in: when the caller starts talking over the agent, playback is cleared at the
  telco and generation is cancelled.
"""
from __future__ import annotations

import asyncio
from collections import OrderedDict
import logging
import random
import re
import time
from dataclasses import dataclass, field
from typing import Any

from app.compliance import add_to_dnd, opening_discloses_ai, redact
from app.config import settings
from app.db import db_session
from app.events import bus
from app.models import Agent, Call, Lead, utcnow
from app.voice.languages import (LANGUAGES, OPT_OUT_PATTERNS, VOICEMAIL_PATTERNS, LanguageTracker, asks_language_change,
                                 classify_short, detect_language_request, detect_script_language, CLOSING_PATTERNS, fix_wrong_script, looks_english, romanised_language, is_exclamation, is_line_check, is_noise_word, voice_for)
from app.voice.llm.base import create_llm
from app.voice.phrases import default_opening, phrase
from app.voice.naturalness import Naturalizer
from app.voice.prompts import build_system_prompt
from app.voice.tools import parse_when, tools_for

log = logging.getLogger("nestweb.session")

ACTIVE_SESSIONS: dict[int, "CallSession"] = {}

_SENTENCE_END = re.compile(r"([.!?।॥]+)(\s+|$)")


class Transport:
    """Base class for anything that carries a call."""

    mode: str = "audio"  # "audio" or "text"
    sample_rate: int = 8000
    supports_transfer: bool = False

    async def send_audio(self, pcm16: bytes) -> None: ...

    async def clear_audio(self) -> None: ...

    async def send_event(self, event: dict) -> None: ...

    async def hangup(self) -> None: ...

    async def transfer(self, number: str) -> bool:
        return False


@dataclass
class TurnTiming:
    user_end: float = 0.0
    first_text: float | None = None
    first_audio: float | None = None


_TTS_CACHE: "OrderedDict[tuple, bytes]" = OrderedDict()


_RELEASED = object()  # marker: this reply's voice is decided, stop holding sentences back


def held_released(held: list) -> bool:
    return bool(held) and held[-1] is _RELEASED


def speech_chunks(text: str) -> list[str]:
    """Split a long fixed line (like the greeting) into sentences, and cut a long first sentence at its first
    comma, so the first audio is short and ready quickly."""
    parts = [p for p in re.split(r"(?<=[.!?।?])\s+", text.strip()) if p]
    if parts and len(parts[0]) > 45:
        m = re.search(r"[,،]\s+", parts[0][12:])
        if m:
            cut = 12 + m.end()
            parts[0:1] = [parts[0][:cut].strip(), parts[0][cut:].strip()]
    return parts or [text]


def keyterms_for(agent) -> list[str]:
    """Names the speech-to-text should spell right: company, persona, projects and areas in the business facts."""
    text = agent.business_context or ""
    terms = [agent.company_name or "", agent.persona_name or "", "BHK"]
    terms += re.findall(r"\b(?:Nest|%s) [A-Z][a-z]+\b" % re.escape((agent.company_name or "Nest").split()[0]), text)
    terms += re.findall(r"^\s*\d+\.\s+[^,]+,\s*([A-Z][A-Za-z ]{2,30}?)\s*[(:]", text, re.M)
    terms += [c.title() for c in re.findall(r"^([A-Z]{4,})\s*$", text, re.M)]  # city headings, e.g. BENGALURU
    out: list[str] = []
    for t in terms:
        t = t.strip()
        if t and t not in out:
            out.append(t)
    return out[:50]


_OPEN_QUESTION_RE = re.compile(
    r"\b(which|what|where|when|how|who|why)\b|ఏ\s|ఏది|ఎంత|ఎప్పుడు|ఎక్కడ|ఎలా|ఎవరు|ఏమి|ఏం|ಯಾವ|ಎಷ್ಟು|ಯಾವಾಗ|ಎಲ್ಲಿ|ಹೇಗೆ|ಯಾರು|ಏನು|"
    r"कौन|कितना|कितने|कितनी|कब|कहाँ|कहां|कैसे|क्यों", re.IGNORECASE)


def _rms(pcm16: bytes) -> float:
    import numpy as np

    a = np.frombuffer(pcm16[: len(pcm16) // 2 * 2], dtype=np.int16).astype(np.float32)
    return float(np.sqrt(np.mean(a * a))) if a.size else 0.0


def _loud(pcm16: bytes, threshold: float = 600.0) -> bool:
    """Rough voice-activity check on 16-bit PCM (RMS above background noise)."""
    import numpy as np

    a = np.frombuffer(pcm16[: len(pcm16) // 2 * 2], dtype=np.int16).astype(np.float32)
    return bool(a.size) and float(np.sqrt(np.mean(a * a))) > threshold


@dataclass
class CallSession:
    call_id: int
    agent: Agent
    lead: Lead | None
    transport: Transport
    campaign_vars: dict = field(default_factory=dict)

    # runtime state
    transcript: list[dict] = field(default_factory=list)
    messages: list[dict] = field(default_factory=list)
    collected: dict = field(default_factory=dict)
    scheduled: list[dict] = field(default_factory=list)
    latencies: list[int] = field(default_factory=list)
    outcome_hint: str = ""
    ended: bool = False
    end_reason: str = ""

    def __post_init__(self) -> None:
        self.finished = asyncio.Event()  # set once the goodbye has played and call_ended was sent
        start_lang = (self.lead.preferred_language if self.lead and self.lead.preferred_language
                      in (self.agent.languages or []) else self.agent.default_language) or "en"
        self.tracker = LanguageTracker(current=start_lang, allowed=list(self.agent.languages or ["en"]),
                                       mode=settings.language_switch if settings.language_switch in ("auto", "follow") else "on_request")
        self.tracker.history.append(start_lang)
        self._voice_lang = start_lang  # the language whose voice is speaking (one voice per reply, see _enqueue)
        self.llm = create_llm()
        self.natural = Naturalizer(caller_name=(self.lead.name if self.lead else "") or "",
                                   female=(self.agent.voice_gender or "female") != "male")
        self._hold_until = 0.0
        self._offer_lang: str | None = None
        self._held_text = ""
        self._held_lang: str | None = None
        self._held_task: asyncio.Task | None = None
        self._utt_levels: list[float] = []      # loudness of the current utterance's frames
        self._gate = None                        # LevelGate (audio calls)
        self._iso = None                         # VoiceIsolator when AIC_SDK_LICENSE is set
        self._caller_levels: list[float] = []   # loudness of the caller's own accepted utterances
        self._tts_slots = asyncio.Semaphore(3)
        self._nudge_task: asyncio.Task | None = None
        self.llm_context: dict[str, Any] = {"persona": self.agent.persona_name, "company": self.agent.company_name}
        self.stt = None
        self.tts = None
        self._speak_q: asyncio.Queue = asyncio.Queue()
        self._speaker_task: asyncio.Task | None = None
        self._response_task: asyncio.Task | None = None
        self._watchdog_task: asyncio.Task | None = None
        self._speaking_until = 0.0
        self._speaker_busy = False
        self._last_activity = time.monotonic()
        self._started_at = time.monotonic()
        self._reprompts = 0
        self._timing = TurnTiming()
        self._pending_end = False
        self._pending_transfer = False
        self._user_turns = 0
        self._current_agent_turn: dict | None = None
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------------ lifecycle
    @property
    def lang(self) -> str:
        return self.tracker.current

    @property
    def is_speaking(self) -> bool:
        return time.monotonic() < self._speaking_until or not self._speak_q.empty() or self._speaker_busy

    async def start(self) -> None:
        ACTIVE_SESSIONS[self.call_id] = self
        stt_ready = None
        if self.transport.mode == "audio":
            from app.voice.stt.base import create_stt
            from app.voice.tts.base import create_tts

            self.tts = create_tts(self.transport.sample_rate)
            await self.tts.warmup()
            self.stt = create_stt(self.transport.sample_rate, list(self.agent.languages or ["en"]),
                                  self._on_partial, self._on_final)
            # Key terms (project names) are NOT sent: live tests showed they pull unclear speech towards them
            # ("Chennai" heard as "Nest Homes"). keyterms_for() is kept for when that improves.
            # Hear only the caller: voice isolation (if licensed) or the adaptive level gate, before speech-to-text.
            from app.voice.isolation import LevelGate, VoiceIsolator, isolation_enabled

            self._gate = LevelGate(self.transport.sample_rate)
            if isolation_enabled():
                self._iso = VoiceIsolator(self.transport.sample_rate, self._to_stt, asyncio.get_running_loop())
            # Connect the listener while the greeting is being voiced: the caller hears Priya ~1.5 s sooner.
            # Audio that arrives meanwhile is queued and sent as soon as the connection is up.
            stt_ready = asyncio.create_task(self.stt.start())
        self._speaker_task = asyncio.create_task(self._speaker())
        await self._emit({"type": "call_started", "language": self.lang})
        await self._say(self._opening_line(), record=True)
        with db_session() as db:
            call = db.get(Call, self.call_id)
            call.status = "in_progress"
            call.answered_at = utcnow()
        self._watchdog_task = asyncio.create_task(self._watchdog())
        if stt_ready:
            await stt_ready

    def _opening_line(self) -> str:
        custom = (self.agent.opening_lines or {}).get(self.lang)
        name = self.lead.name if self.lead else ""
        if custom:
            if not name:  # "Hello {name} garu," -> "Hello,"
                custom = re.sub(r"\s*\{name\}\s*(గారు|जी|ಅವರೇ|ji|garu)?", "", custom)
                custom = re.sub(r"^(Hi|Hello),\s+(\{persona\} here)", r"\1, \2", custom)
            text = custom.replace("{name}", name.split()[0] if name else "").replace("{persona}", self.agent.persona_name) \
                .replace("{company}", self.agent.company_name)
        else:
            text = default_opening(self.lang, self.agent.persona_name, self.agent.company_name, name)
        if settings.disclose_ai_in_greeting and not opening_discloses_ai(text):  # optional up-front AI disclosure
            text = default_opening(self.lang, self.agent.persona_name, self.agent.company_name, name)
        return re.sub(r"\s+([,!?.।])", r"\1", re.sub(r"\s+", " ", text)).strip()

    async def end(self, reason: str = "completed") -> None:
        if self.ended:
            return
        self.ended = True
        self.end_reason = reason
        log.info("call %s ended: %s (after %.0fs, %d caller turns)", self.call_id, reason,
                 time.monotonic() - self._started_at, self._user_turns)
        ACTIVE_SESSIONS.pop(self.call_id, None)
        if self._iso is not None:
            self._iso.close()
        current = asyncio.current_task()
        for t in (self._response_task, self._watchdog_task):
            if t and not t.done() and t is not current:
                t.cancel()
        # let the last sentence finish playing on the phone line
        try:
            await asyncio.wait_for(self._drain_speech(), timeout=12)
        except asyncio.TimeoutError:
            pass
        if self._speaker_task:
            self._speaker_task.cancel()
        if self.stt:
            await self.stt.stop()
        if self.tts:
            await self.tts.close()
        try:
            await self.transport.hangup()
        except Exception:
            pass
        if not self.outcome_hint:
            self.outcome_hint = "no_answer" if self._user_turns == 0 else "interested" if self.collected else "not_interested"
        try:
            await self._emit({"type": "call_ended", "reason": reason, "outcome": self.outcome_hint})
        finally:
            self.finished.set()
        from app.analysis import finalize_call

        transcript = self.transcript
        if settings.redact_pii:
            transcript = [{**t, "text": redact(t["text"])} for t in transcript]
        await finalize_call(self.call_id, transcript, self.collected, self.outcome_hint, reason, self.latencies,
                            list(self.tracker.history), self.scheduled)

    async def _drain_speech(self) -> None:
        while not self._speak_q.empty() or self._speaker_busy:
            await asyncio.sleep(0.05)
        remaining = self._speaking_until - time.monotonic()
        if remaining > 0 and self.transport.mode == "audio":
            await asyncio.sleep(remaining)

    # ------------------------------------------------------------------ input
    def _to_stt(self, pcm16: bytes) -> None:
        if self.stt and not self.ended:
            self.stt.push(pcm16)

    def on_audio(self, pcm16: bytes) -> None:
        if self.stt and not self.ended:
            level = _rms(pcm16)
            if self._iso is not None and self._iso.active:
                self._iso.push(pcm16)                       # model keeps only the caller's voice
            else:
                self._to_stt(self._gate.process(pcm16, level) if self._gate else pcm16)
            if level > 250:  # speech-ish frames since the last finished utterance, for the near/far voice check
                self._utt_levels.append(level)
                if len(self._utt_levels) > 1500:
                    del self._utt_levels[:500]
            # The caller is talking even if the speech service hasn't sent words yet: don't ask "are you there?"
            if len(pcm16) >= 320 and not self.is_speaking and _loud(pcm16):
                self._last_activity = time.monotonic()

    async def _on_partial(self, text: str, lang: str | None) -> None:
        self._last_activity = time.monotonic()
        # Barge-in: caller is talking over the agent. A horn or a lone "okay"/"hmm" heard over the agent's voice is
        # not an interruption: wait for real words.
        kind = classify_short(text)
        if self.is_speaking and (kind in ("negative", "hold") or (len(text.strip()) >= 8 and kind is None)) \
                and not self._sounds_far():
            await self.barge_in()
        await self._emit({"type": "partial", "text": text, "lang": lang})

    async def _on_final(self, text: str, lang: str | None) -> None:
        text = (text or "").strip()
        if not text or self.ended:
            return
        # Glue a short start ("Hey...", "So...", "Chennai...") to what the caller says next, instead of answering
        # the first word on its own. Clear answers (yes / no / wait / a language request) go through at once.
        if self._held_text:
            text = f"{self._held_text} {text}"
            self._held_text = ""
            if self._held_task and not self._held_task.done():
                self._held_task.cancel()
        if (len(text.split()) <= 2 and not is_exclamation(text) and classify_short(text) is None
                and not is_line_check(text) and not detect_language_request(text)):
            self._held_text, self._held_lang = text, lang
            self._held_task = asyncio.create_task(self._release_held())
            return
        await self.user_said(text, lang)

    async def _release_held(self) -> None:
        start = time.monotonic()
        await asyncio.sleep(0.7)
        # still talking (partials arriving)? give them up to 2.5 s in total
        while time.monotonic() - self._last_activity < 0.5 and time.monotonic() - start < 2.5:
            await asyncio.sleep(0.15)
        text, self._held_text = self._held_text, ""
        if text and not self.ended:
            await self.user_said(text, self._held_lang)

    async def user_said(self, text: str, stt_lang: str | None = None) -> None:
        """Entry point for a completed user utterance (from STT or the text simulator)."""
        text = (text or "").strip()
        if not text or self.ended:
            return
        fixed = fix_wrong_script(text, self.lang)
        if fixed != text:  # Telugu heard but written in Hindi letters
            text, stt_lang = fixed, detect_script_language(fixed) or self.lang
        if self.stt and is_exclamation(text):
            # "Hey!" / "Hush!" from a sneeze, cough or laugh: not an answer. Keep waiting for real words.
            self._utt_levels = []
            await self._emit({"type": "user_signal", "kind": "noise", "text": text})
            return
        if self.stt and self._is_background(text, stt_lang):
            await self._emit({"type": "user_signal", "kind": "background", "text": text})
            return
        if self.stt and self._user_turns >= 1 and is_line_check(text) and not self.is_speaking:
            # "Hello? Hello?" mid-call: answer at once instead of waiting for the AI, then repeat the last question.
            self._last_activity = time.monotonic()
            await self._emit({"type": "user_signal", "kind": "line_check", "text": text})
            again = self._last_question_text()
            await self._say(phrase("i_hear_you", self.lang) + (" " + again if again else ""), record=True)
            return
        short = classify_short(text) if self.stt else None
        ack_note = ""
        if short:
            handled, ack_note = await self._handle_short(text, short)
            if handled:
                return
        self._timing = TurnTiming(user_end=time.monotonic())
        self._last_activity = time.monotonic()
        self._reprompts = 0
        self._user_turns += 1
        if self.is_speaking:
            await self.barge_in()

        decision = self.tracker.update(text, stt_lang)
        from app.voice.languages import detect_script_language

        utter_lang = decision.lang if decision.switched else (detect_script_language(text) or stt_lang or self.lang)
        self.transcript.append({"role": "user", "text": text, "lang": utter_lang,
                                "t": round(time.monotonic() - self._started_at, 2)})
        await self._emit({"type": "transcript", "role": "user", "text": text, "lang": utter_lang})
        log.info("call %s caller [%s, heard as %s]: %s", self.call_id, utter_lang, stt_lang or "-", text)
        if decision.switched:
            self._voice_lang = decision.lang
            self.transcript.append({"role": "system", "text": f"Language switched to {LANGUAGES[decision.lang]['name']} "
                                                              f"({decision.reason})", "lang": decision.lang,
                                    "t": round(time.monotonic() - self._started_at, 2)})
            await self._emit({"type": "language_switch", "lang": decision.lang, "reason": decision.reason})

        # Deterministic guard-rails (never left to the LLM)
        if self._user_turns == 1 and VOICEMAIL_PATTERNS.search(text):
            self.outcome_hint = "voicemail"
            await self._say(phrase("voicemail", self.lang, persona=self.agent.persona_name,
                                   company=self.agent.company_name), record=True)
            asyncio.create_task(self.end("voicemail"))
            return
        if OPT_OUT_PATTERNS.search(text):
            self.outcome_hint = "dnd_request"
            if self.lead:
                with db_session() as db:
                    add_to_dnd(db, self.lead.phone, "asked not to be called (detected on call)")
            await self._say(phrase("opt_out", self.lang), record=True)
            asyncio.create_task(self.end("opt_out"))
            return

        note = ""
        cur = LANGUAGES[self.lang]["name"]
        if decision.switched:
            self.natural.allow_ack_next = True
            if decision.reason == "caller switched":
                note = (f"\n[The customer is now speaking {cur}. Answer what they said in {cur}, naturally, as if you had "
                        f"been speaking {cur} all along. Don't comment on the language change.]")
            else:
                note = f"\n[The customer asked for {cur}. Say a short yes in {cur} and reply in {cur} from now on.]"
        elif decision.offer:
            other = LANGUAGES[decision.offer]["name"]
            self._offer_lang = decision.offer  # the question is added after the reply (see _respond)
            note = (f"\n[The customer spoke in {other}. Reply to what they said in {cur} in one short sentence. Don't ask "
                    f"about language: the system asks whether to continue in {other} right after your reply.]")
        elif asks_language_change(text):
            names = ", ".join(LANGUAGES[l]["name"] for l in self.tracker.allowed if l in LANGUAGES)
            note = f"\n[The customer wants to change the language but didn't say which. Ask briefly: {names}?]"
        if not note and self.stt:
            # A one-line reminder keeps the AI in the call's language (it sometimes drifts into another one).
            note = f"\n[Reply in {cur}.]"
        if decision.switched:
            note = f"\n[LANGUAGE IS NOW {cur.upper()}: reply only in {cur}, whatever language earlier replies were in.]" + note
        self.messages.append({"role": "user", "content": text + note + ack_note})
        if self._response_task and not self._response_task.done():
            self._response_task.cancel()
        self._response_task = asyncio.create_task(self._respond())

    def _sounds_far(self) -> bool:
        """Is the speech we're hearing right now much quieter than the caller (a TV, someone nearby)?"""
        if len(self._caller_levels) < 2 or len(self._utt_levels) < 5:
            return False
        import numpy as np

        return float(np.percentile(self._utt_levels, 75)) < 0.3 * float(np.median(self._caller_levels))

    def _is_background(self, text: str, stt_lang: str | None) -> bool:
        """Someone near the caller (a TV, people talking behind them), not the caller.

        The caller holds the phone at their mouth, so their voice is much louder than voices a few metres away.
        We learn the caller's level from their first answers and ignore speech that is far quieter, and speech in
        another language that is also quieter (a caller who switches language speaks at their normal level)."""
        levels, self._utt_levels = self._utt_levels, []
        if not levels:
            return False
        import numpy as np

        level = float(np.percentile(levels, 75))
        if detect_language_request(text) or is_line_check(text):
            return False
        base = float(np.median(self._caller_levels)) if len(self._caller_levels) >= 2 else None
        other_lang = detect_script_language(text)
        foreign = bool(other_lang) and other_lang != self.lang
        if base:
            if level < 0.3 * base:
                log.info("call %s: ignored quiet background speech (%.0f vs caller %.0f): %s", self.call_id, level, base, text)
                return True
            if foreign and level < 0.6 * base:
                log.info("call %s: ignored quieter speech in another language: %s", self.call_id, text)
                return True
        if not foreign and len(text.split()) >= 2:
            self._caller_levels = (self._caller_levels + [level])[-12:]
            if self._gate is not None and len(self._caller_levels) >= 2:
                self._gate.set_caller_level(float(np.median(self._caller_levels)))  # np imported above
        return False

    async def _handle_short(self, text: str, kind: str) -> tuple[bool, str]:
        """React to "hmm", "um", "wait", "no" the way a person on the phone would.
        Returns (handled, note): handled means no AI reply is needed; note goes to the AI with the caller's words."""
        now = time.monotonic()
        self._last_activity = now
        agent_busy = self.is_speaking or now - self._speaking_until < 0.8
        if kind == "hold":  # "wait", "one minute", "ఒక్క నిమిషం": stop and wait for them
            if self.is_speaking:
                await self.barge_in()
            self._hold_until = now + 25
            await self._emit({"type": "user_signal", "kind": kind, "text": text})
            await self._say(phrase("sure_wait", self.lang), record=True)
            return True, ""
        if kind == "negative":
            return False, ""  # "no" / "mm-mm" is a real answer or correction: stop and listen (normal turn)
        if agent_busy and kind == "continuer" and self._speaking_until - now < 2.5 \
                and self._speak_q.empty() and self._last_question_kind() == "yesno":
            # "Yes"/"haan" over the last words of a yes/no question is the answer: take it once she stops talking.
            asyncio.create_task(self._answer_after_speech(text))
            return True, ""
        if agent_busy:
            # "hmm", "okay", "haan" while the agent talks means "I'm listening": keep talking, like people do.
            await self._emit({"type": "user_signal", "kind": "backchannel", "text": text})
            return True, ""
        question = self._last_question_kind()
        if kind == "hesitation" and question == "yesno" and text.strip(" .,!?").lower() in ("aa", "ah", "aah", "ఆ", "ಆ", "आ"):
            kind = "continuer"  # "ఆ" / "aa" after "is this a good time?" means yes in Telugu, Kannada and Hindi
        if kind == "hesitation" or (kind == "continuer" and question == "open"):
            # "um...", or "hmm" after "which city?": they're thinking. Wait; say "take your time" if it goes on.
            await self._emit({"type": "user_signal", "kind": "thinking", "text": text})
            if self._nudge_task and not self._nudge_task.done():
                self._nudge_task.cancel()
            self._nudge_task = asyncio.create_task(self._thinking_nudge(now))
            return True, ""
        if question == "none":
            return False, (f"\n[The caller just said '{text}' as an acknowledgement. Don't thank them or repeat yourself: "
                           f"carry on naturally to the next step in one or two short sentences.]")
        return False, ""  # "haan"/"okay" to a yes/no question is the answer

    async def _answer_after_speech(self, text: str) -> None:
        while self.is_speaking and not self.ended:
            await asyncio.sleep(0.05)
        if not self.ended:
            self._speaking_until = time.monotonic() - 1  # past the echo tail: treat it as a normal answer
            await self.user_said(text)

    async def _thinking_nudge(self, since: float) -> None:
        await asyncio.sleep(4.5)
        if self.ended or self.is_speaking or self._last_activity > since + 0.1:
            return
        if self._response_task and not self._response_task.done():
            return
        self._last_activity = time.monotonic()
        await self._say(phrase("take_your_time", self.lang), record=True)

    def _last_question_text(self) -> str:
        last = next((m.get("content") or "" for m in reversed(self.messages) if m.get("role") == "assistant"), "")
        if not last.rstrip().endswith(("?", "?")):
            return ""
        return re.split(r"(?<=[.!।])\s+", last.strip())[-1]

    def _last_question_kind(self) -> str:
        """'yesno', 'open' or 'none' for the agent's last turn."""
        last = next((m.get("content") or "" for m in reversed(self.messages) if m.get("role") == "assistant"), "")
        if not last.rstrip().endswith(("?", "?")):
            return "none"
        question = re.split(r"(?<=[.!।])\s+", last.strip())[-1]
        return "open" if _OPEN_QUESTION_RE.search(question) else "yesno"

    def _expects_answer(self) -> bool:
        """True when the agent has finished speaking and its last turn asked the caller something."""
        if self.is_speaking or time.monotonic() - self._speaking_until < 0.8:  # still talking, or its echo tail
            return False
        last = next((m.get("content") or "" for m in reversed(self.messages) if m.get("role") == "assistant"), "")
        if not last.rstrip().endswith(("?", "?")):
            return False
        # "Which city?" / "ఎంత budget?" can't be answered with "okay": only a yes/no question can.
        question = re.split(r"(?<=[.!।])\s+", last.strip())[-1]
        return not _OPEN_QUESTION_RE.search(question)

    async def barge_in(self) -> None:
        if self._response_task and not self._response_task.done():
            self._response_task.cancel()
        while not self._speak_q.empty():
            try:
                item = self._speak_q.get_nowait()
                if item[3] is not None:
                    item[3].cancel()
            except asyncio.QueueEmpty:
                break
        if self.tts:
            await self.tts.cancel()
        # restart the speaker so the sentence being streamed stops immediately
        if self._speaker_task and not self._speaker_task.done():
            self._speaker_task.cancel()
        self._speaker_busy = False
        if not self.ended:
            self._speaker_task = asyncio.create_task(self._speaker())
        await self.transport.clear_audio()
        self._speaking_until = 0.0
        if self._current_agent_turn:
            self._current_agent_turn["interrupted"] = True
        await self._emit({"type": "barge_in"})

    # ------------------------------------------------------------------ thinking
    async def _respond(self) -> None:
        self.llm_context["language"] = self.lang
        turn_text_parts: list[str] = []
        self._current_agent_turn = {"role": "agent", "text": "", "lang": self.lang,
                                    "t": round(time.monotonic() - self._started_at, 2)}
        self.transcript.append(self._current_agent_turn)
        filler_task = asyncio.create_task(self._filler_after(settings.filler_after_ms / 1000))
        self.natural.new_turn()
        round_text = ""
        try:
            for _round in range(3):
                system = build_system_prompt(self.agent, self.lead, self.lang, self.campaign_vars, self.collected)
                buf = ""
                round_text = ""
                spoken: list[str] = []  # sentences as actually said (after the sir/madam clean-up)
                # The caller spoke Telugu/Kannada/... (letters or romanised) but the call is still marked English: a
                # reply's English-only opening ("Hmm, okay,") waits for its first Telugu sentence so both share one voice.
                held: list[str] | None = [] if self._may_reply_in_other_script() else None
                tool_calls: list[dict] = []
                async for ev in self.llm.stream(system, self.messages, tools_for(self.agent), self.llm_context):
                    if ev["type"] == "text":
                        if self._timing.first_text is None:
                            self._timing.first_text = time.monotonic()
                        if not filler_task.done():
                            filler_task.cancel()
                        buf += ev["text"]
                        round_text += ev["text"]
                        sentences, buf = self._split_sentences(buf, first=not spoken)
                        for s in sentences:
                            s = self.natural.clean(s)
                            if s:
                                spoken.append(s)
                                await self._enqueue_reply(s, held)
                    elif ev["type"] == "tool_call":
                        tool_calls.append(ev)
                if buf.strip():
                    s = self.natural.clean(buf.strip())
                    if s:
                        spoken.append(s)
                        await self._enqueue_reply(s, held)
                if held is not None:  # the reply was English after all
                    for s in [h for h in held if isinstance(h, str)]:
                        await self._enqueue(s)
                    held.clear()
                if spoken:
                    round_text = " ".join(spoken)
                    said_in = detect_script_language(round_text)
                    last_user = next((m.get("content") or "" for m in reversed(self.messages) if m.get("role") == "user"), "")
                    last_user = re.sub(r"\[.*?\]|\(.*?\)", "", str(last_user))
                    caller_in = detect_script_language(last_user) or romanised_language(last_user)
                    if (said_in and said_in != self.lang and said_in == caller_in and said_in in (self.tracker.allowed or [])
                            and self._offer_lang is None):
                        # Priya answered in the language the caller is speaking (e.g. romanised Telugu) while the call
                        # was still marked otherwise: the call is now in that language. Never when the caller just
                        # switched away from it (Priya answering in the old language is a slip, not a switch).
                        self.tracker.current = said_in
                        if said_in not in self.tracker.history:
                            self.tracker.history.append(said_in)
                        self._current_agent_turn["lang"] = said_in
                if round_text.strip():
                    turn_text_parts.append(round_text.strip())
                    self._current_agent_turn["text"] = " ".join(turn_text_parts)
                    await self._emit({"type": "transcript", "role": "agent", "text": round_text.strip(), "lang": self.lang})
                assistant_msg: dict = {"role": "assistant", "content": round_text.strip()}
                if tool_calls:
                    assistant_msg["tool_calls"] = [{"id": t["id"], "name": t["name"], "arguments": t["arguments"]}
                                                   for t in tool_calls]
                self.messages.append(assistant_msg)
                for tc in tool_calls:
                    result = await self._run_tool(tc["name"], tc["arguments"])
                    self.messages.append({"role": "tool", "tool_call_id": tc["id"], "name": tc["name"],
                                          "content": result})
                if self._pending_end or self._pending_transfer:
                    break
                if tool_calls and not round_text.strip():
                    continue  # model used a tool silently; let it speak now
                if round_text.strip() and self._offer_lang and not tool_calls:
                    # Ask the language question ourselves, in that language, so it is always asked and asked once.
                    ask = phrase("offer_switch", self._offer_lang)
                    self._offer_lang = None
                    await self._enqueue(ask, sticky=False)
                    turn_text_parts.append(ask)
                    self._current_agent_turn["text"] = " ".join(turn_text_parts)
                    await self._emit({"type": "transcript", "role": "agent", "text": ask, "lang": self.lang})
                    self.messages.append({"role": "assistant", "content": ask})
                if not round_text.strip() and not tool_calls:
                    log.warning("LLM returned no text on call %s", self.call_id)
                    await self._emit({"type": "error", "message": "The AI brain returned an empty reply"})
                    await self._enqueue(phrase("didnt_catch", self.lang))
                break
        except asyncio.CancelledError:
            if round_text.strip() and self._current_agent_turn is not None:
                self._current_agent_turn["text"] = " ".join(turn_text_parts + [round_text.strip() + " …"])
                self._current_agent_turn["interrupted"] = True
            raise
        except Exception as e:
            log.exception("LLM failure on call %s", self.call_id)
            msg = str(e)
            if any(k in msg for k in ("402", "insufficient_quota", "No credits", "401", "403")):
                # Out of credit / bad key: every turn would fail. Apologise once and end the call cleanly.
                await self._emit({"type": "error", "fatal": True, "message": "voice_service_unavailable", "detail": msg[:300]})
                await self._say(phrase("tech_problem", self.lang), record=True)
                asyncio.create_task(self.end("service_unavailable"))
                return
            await self._emit({"type": "error", "message": f"LLM error: {e}"})
            await self._enqueue(phrase("didnt_catch", self.lang))
        finally:
            if not filler_task.done():
                filler_task.cancel()
            if self._current_agent_turn and self._current_agent_turn["text"]:
                log.info("call %s priya [%s]: %s", self.call_id, self._current_agent_turn.get("lang"), self._current_agent_turn["text"])
            if self._current_agent_turn and not self._current_agent_turn["text"]:
                if self._current_agent_turn in self.transcript:
                    self.transcript.remove(self._current_agent_turn)

        if self._pending_transfer:
            # Never go silent: say what happens next (connecting now, or a person calls back) before the line drops.
            spoke = any(p.strip() for p in turn_text_parts)
            if not spoke:
                await self._say(phrase("transfer_now" if self.agent.transfer_number else "person_callback", self.lang),
                                record=True)
            await self._drain_speech()
            ok = await self.transport.transfer(self.agent.transfer_number) if self.agent.transfer_number else False
            self.outcome_hint = "transferred"
            await self.end("transferred" if ok else "transfer_requested")
        elif self._pending_end:
            if not any(p.strip() for p in turn_text_parts):  # never hang up without a goodbye
                await self._say(LANGUAGES[self.lang]["goodbye"], record=True)
            await self.end("agent_ended")

    async def _filler_after(self, delay: float) -> None:
        await asyncio.sleep(delay)
        if self.transport.mode == "audio" and not self.ended and not self._may_reply_in_other_script():
            # (no English "Okay." filler when the reply is likely in Telugu: that would be a second voice)
            await self._enqueue(random.choice(LANGUAGES[self.lang]["fillers"]), filler=True)

    @staticmethod
    def _split_sentences(buf: str, first: bool = False) -> tuple[list[str], str]:
        out: list[str] = []
        while True:
            m = _SENTENCE_END.search(buf)
            if not m:
                break
            end = m.end(1)
            sent = buf[:end].strip()
            buf = buf[m.end():]
            if sent:
                out.append(sent)
        # The very first words of a reply: cut at the first comma after a few words, so the voice starts
        # while the rest is still being written ("Got it, so you want a 3 BHK in Whitefield..." -> "Got it,").
        if first and not out and len(buf) > 30:
            m = re.search(r"[,،]\s", buf[8:])
            if m:
                cut = 8 + m.start() + 1
                out.append(buf[:cut].strip())
                buf = buf[cut:].lstrip()
                return out, buf
        # long clause without a full stop: cut at a comma so the voice can start sooner
        if len(buf) > 70 and ", " in buf:
            idx = buf.rfind(", ")
            out.append(buf[: idx + 1].strip())
            buf = buf[idx + 2:]
        return out, buf

    # ------------------------------------------------------------------ tools
    async def _run_tool(self, name: str, args: dict) -> str:
        args = {k: v for k, v in (args or {}).items() if v not in (None, "")}
        await self._emit({"type": "tool", "name": name, "arguments": args})
        if name == "update_lead":
            self.collected.update(args)
            await self._emit({"type": "lead_update", "collected": self.collected})
            return "saved"
        if name == "schedule_callback":
            when = parse_when(args.get("when_text", ""), args.get("when_iso"))
            self.scheduled.append({"type": args.get("type", "callback"), "when": when,
                                   "when_text": args.get("when_text", ""), "notes": args.get("notes", "")})
            if args.get("type") in ("demo", "site_visit"):
                self.collected["interest_level"] = "high"
                if args.get("type") == "site_visit":
                    self.collected["site_visit"] = args.get("when_text") or (when.strftime("%a %d %b, %I:%M %p") if when else "booked")
            self.outcome_hint = "qualified" if args.get("type") in ("demo", "site_visit") else "callback"
            return f"booked for {when.strftime('%A %d %b %I:%M %p') if when else args.get('when_text')}"
        if name == "transfer_call":
            self._pending_transfer = True
            return ("transferring now: say one short line that you're connecting them" if self.agent.transfer_number else
                    "no one can take the call right now: apologise in one line and say a person from the team will "
                    "call them back shortly; the call then ends")
        if name == "mark_do_not_call":
            self.outcome_hint = "dnd_request"
            if self.lead:
                with db_session() as db:
                    add_to_dnd(db, self.lead.phone, args.get("reason", "asked on call"))
            return "added to do-not-call list"
        if name == "end_call":
            if not self._may_hang_up():
                # The AI wanted to hang up after a sentence it didn't follow (bad line, mixed language). A person
                # wouldn't: keep the call going.
                log.info("call %s: refused end_call, the caller hasn't said goodbye or no", self.call_id)
                return ("NOT ended: the caller hasn't said goodbye, no or later. Don't say goodbye. If you didn't "
                        "understand them, say so in one short line and ask again, or ask your question a simpler way.")
            if args.get("outcome") and self.outcome_hint not in ("qualified", "dnd_request", "transferred"):
                self.outcome_hint = args["outcome"]
            self._pending_end = True
            return "ending call"
        return "unknown tool"

    def _may_hang_up(self) -> bool:
        if self.outcome_hint in ("qualified", "callback", "dnd_request", "transferred", "voicemail", "wrong_number"):
            return True
        if self.stt is None:  # typed tests: no line problems to guard against
            return True
        recent = [m.get("content") or "" for m in self.messages if m.get("role") == "user"][-2:]
        recent = [re.sub(r"\[.*?\]", "", str(t)) for t in recent]
        return any(CLOSING_PATTERNS.search(t) for t in recent)

    # ------------------------------------------------------------------ speaking
    async def _say(self, text: str, record: bool = False) -> None:
        if record:
            self.transcript.append({"role": "agent", "text": text, "lang": self.lang,
                                    "t": round(time.monotonic() - self._started_at, 2)})
            self.messages.append({"role": "assistant", "content": text})
            await self._emit({"type": "transcript", "role": "agent", "text": text, "lang": self.lang})
            log.info("call %s priya [%s, fixed line]: %s", self.call_id, self.lang, text)
        for part in (speech_chunks(text) if self.transport.mode == "audio" else [text]):
            await self._enqueue(part)

    def _may_reply_in_other_script(self) -> bool:
        if self._voice_lang != "en":
            return False
        last = next((m.get("content") or "" for m in reversed(self.messages) if m.get("role") == "user"), "")
        last = re.sub(r"\[.*?\]", "", str(last))
        return bool(detect_script_language(last)) or (bool(last.strip()) and not looks_english(last))

    async def _enqueue_reply(self, text: str, held: list[str] | None) -> None:
        if held is None:
            await self._enqueue(text)
            return
        script = detect_script_language(text)
        if not script and not held_released(held):
            held.append(text)
            return
        if script:
            self._voice_lang = script
        for h in [h for h in held if isinstance(h, str)]:
            await self._enqueue(h)
        held.clear()
        held.append(_RELEASED)
        await self._enqueue(text)

    async def _enqueue(self, text: str, filler: bool = False, sticky: bool = True) -> None:
        # One voice per reply: a Telugu reply's English-only bits ("Hmm, okay.", "BIAAPA approved.") are read by the
        # Telugu voice too, never a second English voice mid-reply. A sentence in Telugu/Kannada/... letters sets the
        # voice; Latin-only sentences keep the voice already in use. (sticky=False: a one-off line such as the
        # "తెలుగులో మాట్లాడదామా?" offer is voiced in its own language without changing the call's voice.)
        script = detect_script_language(text)
        if script:
            lang = script
            if sticky:
                self._voice_lang = script
        else:
            lang = getattr(self, "_voice_lang", None) or self.lang
        audio = None
        if self.transport.mode == "audio" and self.tts is not None:
            # Start making the audio now, while earlier sentences are still playing (prefetch).
            audio = asyncio.create_task(self._synth(text, lang))
        await self._speak_q.put((text, lang, filler, audio))

    async def _synth(self, text: str, lang: str) -> bytes:
        voice = voice_for(lang, self.agent.voice_gender, self.agent.voices)
        rate = self.agent.speaking_rate or "+0%"
        key = (text, lang, voice, rate, self.transport.sample_rate)
        hit = _TTS_CACHE.get(key)
        if hit is not None:
            _TTS_CACHE.move_to_end(key)
            return hit
        async with self._tts_slots:
            parts = [pcm async for pcm in self.tts.stream(text, lang, voice, rate)]
        pcm = b"".join(parts)
        if len(text) <= 160:  # greetings, fillers and stock phrases repeat across calls
            _TTS_CACHE[key] = pcm
            while len(_TTS_CACHE) > 400:
                _TTS_CACHE.popitem(last=False)
        return pcm

    async def _speaker(self) -> None:
        while True:
            text, lang, filler, audio = await self._speak_q.get()
            self._speaker_busy = True
            try:
                if self.transport.mode == "text" or audio is None:
                    await self.transport.send_event({"type": "agent_say", "text": text, "lang": lang, "filler": filler})
                    self._record_first_audio()
                    continue
                pcm_all = await audio
                bytes_per_sec = self.transport.sample_rate * 2
                step = bytes_per_sec // 10  # 100 ms frames
                for i in range(0, len(pcm_all), step):
                    pcm = pcm_all[i:i + step]
                    self._record_first_audio()
                    await self.transport.send_audio(pcm)
                    now = time.monotonic()
                    self._speaking_until = max(self._speaking_until, now) + len(pcm) / bytes_per_sec
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.exception("TTS failure")
                msg = str(e)
                if any(k in msg for k in ("402", "insufficient_quota", "No credits", "401", "403")):
                    # Out of credit / key problem: every further sentence would fail too. End the call cleanly.
                    while not self._speak_q.empty():
                        item = self._speak_q.get_nowait()
                        if item[3] is not None:
                            item[3].cancel()
                    if not self.ended:
                        await self._emit({"type": "error", "fatal": True, "message": "voice_service_unavailable",
                                          "detail": msg[:300]})
                        asyncio.create_task(self.end("service_unavailable"))
                    return
                await self._emit({"type": "error", "message": f"TTS error: {e}"})
            finally:
                self._speaker_busy = False

    def _record_first_audio(self) -> None:
        if self._timing.user_end and self._timing.first_audio is None:
            self._timing.first_audio = time.monotonic()
            ms = int((self._timing.first_audio - self._timing.user_end) * 1000)
            self.latencies.append(ms)
            brain_ms = int((self._timing.first_text - self._timing.user_end) * 1000) if self._timing.first_text else None
            for t in reversed(self.transcript):
                if t["role"] == "agent":
                    t["latency_ms"] = ms
                    if brain_ms is not None:
                        t["brain_ms"] = brain_ms  # caller stopped -> first words from the AI brain
                    break
            bus.publish({"type": "latency", "call_id": self.call_id, "ms": ms})

    # ------------------------------------------------------------------ watchdog
    async def _watchdog(self) -> None:
        max_s = min(self.agent.max_call_seconds or settings.max_call_seconds, settings.max_call_seconds)
        while not self.ended:
            await asyncio.sleep(1)
            elapsed = time.monotonic() - self._started_at
            if elapsed > max_s:
                await self._say(LANGUAGES[self.lang]["goodbye"], record=True)
                asyncio.create_task(self.end("max_duration"))
                return
            if self.transport.mode != "audio":
                continue
            busy = self.is_speaking or (self._response_task and not self._response_task.done())
            if busy:
                self._last_activity = time.monotonic()
                continue
            if time.monotonic() < self._hold_until:
                self._last_activity = time.monotonic()
                continue
            if time.monotonic() - self._last_activity > settings.silence_reprompt_seconds:
                if self._reprompts >= 2:
                    await self._say(LANGUAGES[self.lang]["goodbye"], record=True)
                    asyncio.create_task(self.end("silence"))
                    return
                self._reprompts += 1
                self._last_activity = time.monotonic()
                await self._say(LANGUAGES[self.lang]["reprompt"], record=True)

    # ------------------------------------------------------------------ events
    async def _emit(self, event: dict) -> None:
        event = {**event, "call_id": self.call_id}
        bus.publish(event)
        try:
            await self.transport.send_event(event)
        except Exception:
            pass

    def snapshot(self) -> dict:
        return {"call_id": self.call_id, "language": self.lang, "transcript": self.transcript[-30:],
                "collected": self.collected, "lead_name": self.lead.name if self.lead else "",
                "agent": self.agent.name, "elapsed_s": int(time.monotonic() - self._started_at),
                "channel": self.transport.__class__.__name__}

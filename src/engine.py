"""Conversation engine: one method per Conversation Relay event."""
import json
import re
import time
from pathlib import Path

import bank
import commands
import relay
import tools
from llm import Done, LLMError, Text, pump
from settings import env_num
from state import (CONSENT, ENDED, ENDING, INTERVIEW, LEVEL, PERMISSION, ROLE, TOTAL_QUESTIONS, CallState)
from store import Cut, Session
from texts import GREETING, T

PROMPTS = {p.stem: p.read_text(encoding="utf-8") for p in (Path(__file__).parent / "prompts").glob("*.md")}
CHARS_PER_SECOND = 13       # speech estimate, used only until Twilio reports agentSpeaking=off
MAX_TURNS_ON_QUESTION = 4
MAX_UTTERANCE = 4000
# Ends of sentence followed by the start of the next one. The last sentence always stays in
# the buffer, so it goes out with last=true.
SENTENCE = re.compile(r"(.+?[.!?…:;]['\"»)]*\s+)(?=\S)", re.S)


def log(event: str, **fields) -> None:
    """Structured log. Never pass caller text or phone numbers."""
    print(json.dumps({"event": event, **fields}))


def speech_seconds(text: str) -> float:
    return len(text) / CHARS_PER_SECOND


class Engine:
    """Handles one event for one call. `send(connection_id, message)` posts to Twilio."""

    def __init__(self, store, send, schedule, llm_factory, clock=time.time):
        self.store, self._post, self.schedule = store, send, schedule
        self._llm_factory, self.clock = llm_factory, clock
        self.s: CallState | None = None
        self.epoch = -1
        self.turn_started = time.monotonic()
        self.first_text_ms = None

    # Turn control ----------------------------------------------------------
    def _open(self, session: Session) -> None:
        self.s, self.epoch = session.state, session.epoch

    def check_cut(self) -> None:
        if self.store.epoch(self.s.call_sid) != self.epoch:
            raise Cut()

    def send(self, message: dict) -> None:
        self.check_cut()
        self._post(self.s.connection_id, message)
        if message["type"] == "text" and self.first_text_ms is None:
            self.first_text_ms = round((time.monotonic() - self.turn_started) * 1000)
            log("first_text", call=self.s.call_sid, ms=self.first_text_ms, stage=self.s.stage)

    def save(self) -> None:
        self.store.save(self.s, self.epoch)

    def _t(self, key: str) -> str:
        return T[self.s.lang][key]

    def _spoken(self, text: str) -> None:
        """Save the state and start the silence timer for the end of this speech."""
        self.save()
        ends = self.clock() + speech_seconds(text)
        self.store.touch(self.s.call_sid, ends, client_speaking=False)
        self._silence_timer(ends)

    def _silence_timer(self, speech_ends: float) -> None:
        delay = speech_ends + env_num("SILENCE_SECONDS", 8) - self.clock()
        self.schedule(delay, {"kind": "silence", "call_sid": self.s.call_sid, "epoch": self.epoch})

    def say(self, *parts: str, remember: bool = True) -> None:
        """Speak a fixed phrase as one complete reply."""
        text = " ".join(parts)
        self.send(relay.text(text, last=True))
        self.s.add("assistant", text)
        if remember:
            self.s.last_spoken = text
        self._spoken(text)

    def goodbye(self, key: str, reason: str) -> None:
        text = self._t(key)
        seconds = speech_seconds(text)
        self.s.stage, self.s.end_reason = ENDING, reason
        self.s.ending_at = self.clock() + seconds / 2
        self.save()
        self.send(relay.text(text, last=True, interruptible=False))
        # `end` returns the call at once, so wait until the goodbye was played.
        self.schedule(seconds + 2, {"kind": "hangup", "call_sid": self.s.call_sid})

    def _hang_up(self, session: Session) -> None:
        self._open(session)
        self.s.stage = ENDED
        self.save()
        self.send(relay.end(self.s.end_reason))

    # Events ----------------------------------------------------------------
    def on_setup(self, call_sid: str, connection_id: str) -> None:
        self.store.link_connection(connection_id, call_sid)
        self._open(self.store.bump(call_sid))
        self.s.connection_id, self.s.last_spoken = connection_id, GREETING
        self.s.started_at = self.clock()
        self.s.add("assistant", GREETING)
        self._spoken(GREETING)
        self.schedule(env_num("MAX_CALL_SECONDS", 600) - 15, {"kind": "deadline", "call_sid": call_sid})
        self._llm_factory()  # load the SDK and the key while the greeting plays

    def on_partial(self, call_sid: str) -> None:
        self.store.touch(call_sid, self.clock())

    def on_speaker(self, call_sid: str, who: str, value: str) -> None:
        now, speaking = self.clock(), value == "on"
        if who == "clientSpeaking":
            self.store.touch(call_sid, now, client_speaking=speaking)
        if speaking:
            return
        session = self.store.load(call_sid)
        if not session or session.state.stage == ENDED:
            return
        if session.state.stage == ENDING:
            # An "off" for the previous phrase can arrive late; ignore it.
            if who == "agentSpeaking" and now >= session.state.ending_at:
                self._hang_up(session)
            return
        self.store.touch(call_sid, now)
        self._open(session)
        self._silence_timer(now)

    def on_interrupt(self, call_sid: str, heard: str) -> None:
        """Barge-in. The epoch change stops the turn that is streaming in another Lambda."""
        session = self.store.load(call_sid)
        if not session or session.state.stage in (ENDING, ENDED):
            return
        self._open(self.store.bump(call_sid))
        if self.s.transcript and self.s.transcript[-1]["role"] == "assistant":
            self.s.transcript.pop()
        self.s.add("assistant", heard)
        self.save()
        self.store.touch(call_sid, self.clock())
        self._silence_timer(self.clock())
        log("interrupt", call=call_sid)

    def _start_turn(self, call_sid: str) -> bool:
        session = self.store.load(call_sid)
        if not session or session.state.stage in (ENDING, ENDED):
            return False
        self._open(self.store.bump(call_sid))
        self.store.touch(call_sid, self.clock(), client_speaking=False)
        self.s.silences = 0
        return True

    def on_dtmf(self, call_sid: str, digit: str) -> None:
        if digit not in ("0", "9") or not self._start_turn(call_sid):
            return
        if digit == "0":
            self.say(self.s.last_spoken)
        else:
            self.goodbye("bye", "dtmf_9")

    def on_prompt(self, call_sid: str, text: str) -> None:
        if not self._start_turn(call_sid):
            return
        text = text.strip()[:MAX_UTTERANCE]
        if not text:
            self.s.empty_prompts += 1
            if self.s.empty_prompts >= 2:
                self.s.empty_prompts = 0
                self.say(self._t("bad_audio"), remember=False)
            else:
                self._spoken("")
            return
        self.s.empty_prompts = 0
        self.s.add("user", text)
        self.save()
        try:
            if not self._command(text):
                getattr(self, f"_on_{self.s.stage}")(text)
        except Cut:
            raise
        except Exception as err:  # never leave the caller in silence
            log("turn_error", call=call_sid, error=repr(err)[:300])
            self.fallback()

    def on_timer(self, message: dict) -> None:
        call_sid, kind = message["call_sid"], message["kind"]
        session = self.store.load(call_sid)
        if not session or session.state.stage == ENDED:
            return
        if kind == "hangup":
            self._hang_up(session)
        elif session.state.stage == ENDING:
            return
        elif kind == "deadline":
            self._open(self.store.bump(call_sid))
            self.goodbye("deadline", "time_limit")
        elif kind == "silence" and session.epoch == message["epoch"]:
            self._on_silence(session)

    def _on_silence(self, session: Session) -> None:
        limit, now = env_num("SILENCE_SECONDS", 8), self.clock()
        quiet = now - session.activity_at
        # Long answers arrive only at the end, so do not talk over a caller who is speaking.
        if session.client_speaking and quiet < 60:
            quiet = 0
        if quiet < limit - 0.5:
            self.schedule(limit - quiet, {"kind": "silence", "call_sid": session.state.call_sid,
                                          "epoch": session.epoch})
            return
        session = self.store.bump_if(session.state.call_sid, session.epoch)
        if not session:
            return
        self._open(session)
        self.s.silences += 1
        if self.s.silences >= 2:
            self.goodbye("silence_bye", "silence")
        else:
            self.say(self._t("still_there"), remember=False)

    # Voice commands --------------------------------------------------------
    def _command(self, text: str) -> bool:
        lang = commands.language_switch(text)
        if lang and self.s.stage != ROLE:  # the ROLE stage asks for the language itself
            self._switch(lang)
            if self.s.stage == CONSENT:
                if commands.yes_no(text):
                    self._on_consent(text)
                else:
                    self.say(self._t("consent"))
            else:
                self.say(self._t("switched"), self._current_prompt())
            return True
        name = commands.command(text)
        if name == "repeat":
            self.say(self.s.last_spoken)
        elif name == "slower":
            self.s.slow = True
            self.send(relay.slower())
            self.say(self._t("slower"), self.s.last_spoken, remember=False)
        elif name == "hint":
            if self.s.stage == INTERVIEW and self.s.current_q:
                self.s.hints_on_q += 1
                self.say(self._t("hint"), bank.BY_ID[self.s.current_q]["hint"][self.s.lang], remember=False)
            else:
                self.say(self._t("no_hint"), self._current_prompt(), remember=False)
        elif name == "end":
            self._finish("caller")
        return bool(name)

    def _switch(self, lang: str) -> None:
        self.s.lang, self.s.lang_chosen = lang, True
        self.save()
        self.send(relay.language(lang))

    def _current_prompt(self) -> str:
        """What the caller must answer now, in the current language."""
        if self.s.stage == INTERVIEW and self.s.current_q:
            return bank.BY_ID[self.s.current_q]["text"][self.s.lang]
        return self._t({CONSENT: "consent", ROLE: "ask_role", LEVEL: "ask_level",
                        PERMISSION: "permission"}.get(self.s.stage, "still_there"))

    # Stages ----------------------------------------------------------------
    def _on_consent(self, text: str) -> None:
        answer = commands.yes_no(text)
        if answer:
            self.s.stage, self.s.reasks = ROLE, 0
            self.say(self._t("ask_role" if self.s.lang_chosen else "ask_lang_role"))
        elif answer is None and self.s.reasks == 0:
            self.s.reasks = 1
            self.say(self._t("consent_again"))
        else:
            self.goodbye("no_consent", "no_consent")

    def _on_role(self, text: str) -> None:
        lang = commands.language_mentioned(text)
        if lang and lang != self.s.lang:
            self._switch(lang)
        self.s.lang_chosen = True
        self.s.role = commands.role(text)
        if not self.s.role and self.s.reasks == 0:
            self.s.reasks = 1
            self.say(self._t("ask_role"))
            return
        intro = [] if self.s.role else [self._t("default_role")]
        self.s.role = self.s.role or "backend"
        self.s.stage, self.s.reasks = LEVEL, 0
        self.s.level = commands.level(text)  # "senior backend" answers both questions
        if self.s.level:
            self._first_question(intro)
        else:
            self.say(*intro, self._t("ask_level"))

    def _on_level(self, text: str) -> None:
        self.s.level = commands.level(text)
        if not self.s.level and self.s.reasks == 0:
            self.s.reasks = 1
            self.say(self._t("ask_level"))
            return
        intro = [] if self.s.level else [self._t("default_level")]
        self.s.level = self.s.level or "mid"
        self._first_question(intro)

    def _first_question(self, intro: list) -> None:
        self.s.stage = INTERVIEW
        self._ask_next(*intro, self._t("intro"))

    def _ask_next(self, *before: str) -> None:
        question = tools.next_question(self.s)
        self.s.q_spoken = True
        self.say(*before, question["text"][self.s.lang])

    def _on_interview(self, text: str) -> None:
        if self.s.q_spoken:
            self.s.turns_on_q += 1
        soft_cap = env_num("MAX_CALL_SECONDS", 600) - 120
        if self.clock() - self.s.started_at > soft_cap:
            if self.s.current_q:
                tools.record(self.s, text)
            self._finish("time")
        elif self.s.turns_on_q >= MAX_TURNS_ON_QUESTION:
            self.fallback()
        else:
            self._llm_turn()

    def _on_permission(self, text: str) -> None:
        answer = commands.yes_no(text)
        if answer is None and self.s.reasks == 0:
            self.s.reasks = 1
            self.say(self._t("permission_again"))
            return
        self.s.sms_ok = bool(answer)
        self.goodbye("bye_sms" if answer else "bye", self.s.end_reason or "completed")

    def _finish(self, reason: str) -> None:
        """Spoken summary, then the permission question. Without answers, only a goodbye."""
        self.s.end_reason = reason
        if self.s.stage == PERMISSION or not self.s.answers:
            self.goodbye("bye", reason)
            return
        self.s.stage, self.s.reasks = PERMISSION, 0
        self.save()  # before streaming: an interrupted summary still ends in the permission step
        try:
            system = [{"type": "text", "text": PROMPTS[f"closing.{self.s.lang}"]},
                      {"type": "text", "text": "Answers:\n" + "\n".join(a["summary"] for a in self.s.answers)}]
            summary, _ = self._stream(system, self._messages(), [], tail=self._t("permission"))
        except LLMError as err:
            log("llm_fallback", call=self.s.call_sid, stage="closing", error=str(err))
            self.say(self._t("summary"), self._t("permission"))
            return
        self.s.add("assistant", summary)
        self.s.last_spoken = summary
        self._spoken(summary)

    def fallback(self) -> None:
        """Move the interview forward with the local bank, without the LLM."""
        if self.s.stage != INTERVIEW:
            self.say(self._current_prompt())
            return
        if self.s.current_q and not self.s.q_spoken:
            self.s.q_spoken = True
            self.say(self._t("next"), self._current_prompt())
            return
        if self.s.current_q:
            answer = next((e["text"] for e in reversed(self.s.transcript) if e["role"] == "user"), "")
            tools.record(self.s, answer)
        if len(self.s.asked) >= TOTAL_QUESTIONS:
            self._finish("completed")
        else:
            self._ask_next(self._t("next"))

    # LLM -------------------------------------------------------------------
    def _messages(self) -> list:
        """The transcript as alternating turns that start and end with the caller."""
        turns = [{"role": "user", "content": "(call connected)"}]
        for entry in self.s.transcript:
            if entry["role"] == turns[-1]["role"]:
                turns[-1]["content"] += "\n" + entry["text"]
            else:
                turns.append({"role": entry["role"], "content": entry["text"]})
        if turns[-1]["role"] == "assistant":
            turns.append({"role": "user", "content": "(no answer)"})
        return turns

    def _system(self) -> list:
        s = self.s
        lines = ["# Estado de la llamada" if s.lang == "es" else "# Call state",
                 f"role: {s.role}", f"level: {s.level}", f"lang: {s.lang}",
                 f"answers_recorded: {len(s.answers)} of {TOTAL_QUESTIONS}",
                 f"used_question_ids: {', '.join(s.asked)}",
                 f"current_question_id: {s.current_q or 'none'}"]
        if s.current_q:
            question = bank.BY_ID[s.current_q]
            lines += [f"current_question: {question['text'][s.lang]}",
                      f"already_asked: {'yes' if s.q_spoken else 'no'}",
                      f"follow_up_used: {'yes' if s.follow_up_used else 'no'}",
                      f"suggested_follow_ups: {' | '.join(question['follow_ups'][s.lang])}"]
        return [{"type": "text", "text": PROMPTS[f"system.{s.lang}"], "cache_control": {"type": "ephemeral"}},
                {"type": "text", "text": "\n".join(lines)}]

    def _llm_turn(self) -> None:
        try:
            self._run_llm()
        except (LLMError, tools.ToolInputError) as err:
            log("llm_fallback", call=self.s.call_sid, stage=self.s.stage, error=str(err))
            self.fallback()

    def _run_llm(self) -> None:
        messages, spoken = self._messages(), ""
        for _ in range(4):
            text, done = self._stream(self._system(), messages, tools.TOOLS)
            spoken = f"{spoken} {text}".strip()
            if not done.tool_calls:
                if not text.strip():
                    raise LLMError("empty reply")
                if self.s.q_spoken and self.s.current_q:
                    self.s.follow_up_used = True
                self.s.q_spoken = True
                self.s.add("assistant", spoken)
                self.s.last_spoken = spoken
                self._spoken(spoken)
                return
            results = self._run_tools(done.tool_calls)
            if self.s.end_reason:
                self._finish(self.s.end_reason)
                return
            if len(self.s.answers) >= TOTAL_QUESTIONS:
                self._finish("completed")
                return
            messages += [{"role": "assistant", "content": done.content}, {"role": "user", "content": results}]
        raise LLMError("too many tool rounds")

    def _run_tools(self, calls: list) -> list:
        results, lang = {}, self.s.lang
        # record_answer goes first when the model sends both calls together.
        for call in sorted(calls, key=lambda c: c.name != "record_answer"):
            result = {"type": "tool_result", "tool_use_id": call.id}
            try:
                result["content"] = tools.run(self.s, call.name, call.input)
            except tools.ToolInputError as err:
                result |= {"content": str(err), "is_error": True}
            results[call.id] = result
        self.save()  # tool effects survive a barge-in in the next round
        if self.s.lang != lang:
            self.send(relay.language(self.s.lang))
        return [results[call.id] for call in calls]

    def _stream(self, system: list, messages: list, tool_list: list, tail: str = "") -> tuple[str, Done]:
        """One LLM call, spoken sentence by sentence. Filler and one retry if it is late."""
        for attempt in (1, 2):
            buffer, said = "", ""
            last_check = time.monotonic()
            try:
                events = pump(self._llm_factory().stream(system, messages, tool_list),
                              env_num("FIRST_TOKEN_SECONDS", 2.5), 5.0, self.check_cut)
                for event in events:
                    if isinstance(event, Text):
                        buffer += event.text
                        while match := SENTENCE.match(buffer):
                            self.send(relay.text(match.group(1), last=False))
                            said, buffer = said + match.group(1), buffer[match.end():]
                            last_check = time.monotonic()
                        if time.monotonic() - last_check > 0.25:
                            self.check_cut()
                            last_check = time.monotonic()
                    elif isinstance(event, Done):
                        if event.tool_calls:
                            if buffer.strip():
                                self.send(relay.text(buffer.rstrip() + " ", last=False))
                        elif buffer.strip():
                            buffer = f"{buffer.rstrip()} {tail}".strip()
                            self.send(relay.text(buffer, last=True))
                        elif tail:
                            raise LLMError("empty reply")
                        return (said + buffer).strip(), event
                raise LLMError("stream ended early")
            except LLMError as err:
                log("llm_error", call=self.s.call_sid, attempt=attempt, error=str(err))
                if attempt == 2 or said:
                    raise
                self.send(relay.text(self._t("filler") + " ", last=False))
        raise LLMError("unreachable")

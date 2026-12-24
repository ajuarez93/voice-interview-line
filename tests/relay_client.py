"""A fake Conversation Relay: sends the events Twilio sends and records what the app answers."""
import json
from urllib.parse import urlencode

from twilio.request_validator import RequestValidator

import runtime
from handlers import timer, voice, ws
from llm import FakeLLM
from store import Store

TOKEN, WS_URL, CALL = "test-token", "wss://ws.example.com/prod", "CA00000000000000000000000000000001"
CALLER = "+525500000001"


class Clock:
    now = 1_800_000_000.0

    def __call__(self):
        return self.now


class RelayClient:
    def __init__(self, table, llm=None):
        self.clock, self.llm = Clock(), llm or FakeLLM()
        self.sent, self.timers, self.postcalls = [], [], []
        self.on_text = None                      # hook: runs when the app sends a text message
        self.connection = "conn-1"
        self.deps = runtime.Deps(Store(table, self.clock), self._receive, self._schedule,
                                 self.postcalls.append, lambda: self.llm, self.clock)

    def _receive(self, connection_id, message):
        assert connection_id == self.connection
        json.dumps(message)
        self.sent.append(message)
        if message["type"] == "text" and self.on_text:
            hook, self.on_text = self.on_text, None
            hook()

    def _schedule(self, delay, message):
        self.timers.append((self.clock.now + max(0, delay), message))

    # Twilio side -----------------------------------------------------------
    def webhook(self, caller=CALLER, call=CALL, token=TOKEN):
        params = {"CallSid": call, "From": caller, "To": "+18005550100"}
        signature = RequestValidator(token).compute_signature("https://voice.example.com/", params)
        return voice.handler({"requestContext": {"domainName": "voice.example.com"}, "rawPath": "/",
                              "rawQueryString": "", "headers": {"X-Twilio-Signature": signature},
                              "body": urlencode(params), "isBase64Encoded": False})

    def _ws(self, route, body=None, headers=None):
        return ws.handler({"requestContext": {"routeKey": route, "connectionId": self.connection},
                           "headers": headers or {}, "body": json.dumps(body) if body else None})

    def connect(self, token=TOKEN):
        return self._ws("$connect", headers={"x-twilio-signature": RequestValidator(token).compute_signature(WS_URL, {})})

    def event(self, **message):
        assert self._ws("$default", message)["statusCode"] == 200

    def start(self):
        assert self.webhook()["statusCode"] == 200
        assert self.connect()["statusCode"] == 200
        self.event(type="setup", sessionId="VX1", callSid=CALL, customParameters={}, **{"from": CALLER})
        return self

    def say(self, text):
        """The caller speaks. Returns what the agent said as a result."""
        before = len(self.sent)
        self.event(type="prompt", voicePrompt=text, lang="es-US", last=True)
        return self.spoken(before)

    def disconnect(self):
        self._ws("$disconnect")

    def agent_done(self, after=30.0):
        """The audio finished: time passes and Twilio reports agentSpeaking off."""
        self.clock.now += after
        self.event(type="info", name="agentSpeaking", value="off")

    def advance(self, seconds):
        """Move the clock and deliver the timers in order."""
        target = self.clock.now + seconds
        while due := sorted((t for t in self.timers if t[0] <= target), key=lambda t: t[0])[:1]:
            self.timers.remove(due[0])
            self.clock.now = max(self.clock.now, due[0][0])
            timer.handler({"Records": [{"body": json.dumps(due[0][1])}]})
        self.clock.now = target

    # Assertions ------------------------------------------------------------
    def spoken(self, start=0):
        return "".join(m["token"] for m in self.sent[start:] if m["type"] == "text")

    def types(self):
        return [m["type"] for m in self.sent]

    @property
    def state(self):
        return self.deps.store.load(CALL).state

    def to_interview(self, role="backend", level="mid"):
        self.start()
        self.say("sí, claro")
        self.say(f"español, {role}")
        self.say(level)
        assert self.state.stage == "interview"
        return self

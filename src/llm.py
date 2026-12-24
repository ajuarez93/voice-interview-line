"""LLM layer. `LLM.stream` yields Text and ToolStart events and finishes with one Done event."""
import queue
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Iterator, Protocol

from settings import env, secret

CONVERSATION_MODEL = "claude-haiku-5-5"


@dataclass
class Text:
    text: str


@dataclass
class ToolStart:
    name: str


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict


@dataclass
class Done:
    content: list                                   # blocks to send back as the assistant turn
    tool_calls: list = field(default_factory=list)


class LLMError(Exception):
    pass


class LLMTimeout(LLMError):
    pass


class LLM(Protocol):
    def stream(self, system: list, messages: list, tools: list) -> Iterator[object]: ...


class AnthropicLLM:
    def __init__(self, api_key: str, model: str = ""):
        import anthropic

        self._errors = (anthropic.APIError, ValueError)  # ValueError: tool JSON that cannot be parsed
        # No SDK retries: the engine has its own filler + retry with a 2.5 s limit.
        self.client = anthropic.Anthropic(api_key=api_key, timeout=12.0, max_retries=0)
        self.model = model or CONVERSATION_MODEL

    def stream(self, system, messages, tools):
        try:
            with self.client.messages.stream(
                model=self.model,
                max_tokens=600,
                system=system,
                messages=messages,
                tools=tools,
                # Off because barge-in rewrites the last assistant turn to what the caller
                # heard, which would invalidate thinking blocks, and to speak sooner.
                thinking={"type": "disabled"},
                output_config={"effort": "low"},
            ) as stream:
                for event in stream:
                    if event.type == "text":
                        yield Text(event.text)
                    elif event.type == "content_block_start" and event.content_block.type == "tool_use":
                        yield ToolStart(event.content_block.name)
                final = stream.get_final_message()
        except self._errors as err:
            raise LLMError(type(err).__name__) from err
        if final.stop_reason not in ("end_turn", "tool_use"):
            raise LLMError(f"stop_reason={final.stop_reason}")
        calls = [ToolCall(b.id, b.name, b.input) for b in final.content if b.type == "tool_use"]
        yield Done(final.content, calls if final.stop_reason == "tool_use" else [])


class FakeLLM:
    """No network. Plays `script` (one list of items per call), then a simple interviewer.

    Script items: str (text), ToolCall, float (sleep seconds), Exception (raised).
    """

    def __init__(self, script=None, first_token_delay: float = 0.0):
        self.script = list(script or [])
        self.first_token_delay = first_token_delay
        self.calls = []

    def stream(self, system, messages, tools):
        self.calls.append({"system": system, "messages": list(messages), "tools": tools})
        items = self.script.pop(0) if self.script else self._interviewer(system, messages, tools)
        if self.first_token_delay:
            time.sleep(self.first_token_delay)
        content, calls = [], []
        for item in items:
            if isinstance(item, float):
                time.sleep(item)
            elif isinstance(item, Exception):
                raise item
            elif isinstance(item, ToolCall):
                yield ToolStart(item.name)
                calls.append(item)
                content.append({"type": "tool_use", "id": item.id, "name": item.name, "input": item.input})
            else:
                for word in re.findall(r"\S+\s*", item):
                    yield Text(word)
                content.append({"type": "text", "text": item})
        yield Done(content, calls)

    @staticmethod
    def _interviewer(system, messages, tools):
        if not tools:
            return ["You explain your ideas clearly. Next time, add a number to each result."]
        last = messages[-1]["content"]
        if isinstance(last, list) and last[0]["type"] == "tool_result":
            found = re.search(r'"text": "([^"]+)"', last[-1]["content"])
            return ["Thank you. ", found.group(1) if found else "Please tell me more."]
        qid = re.search(r"current_question_id: (\S+)", system[-1]["text"]).group(1)
        n = len(messages)
        return [ToolCall(f"t{n}a", "record_answer", {"qid": qid, "summary": "Gave an example."}),
                ToolCall(f"t{n}b", "get_question", {"role": "backend", "level": "mid", "lang": "es", "exclude": [qid]})]


def pump(events: Iterator[object], first_timeout: float, idle_timeout: float, check_cut) -> Iterator[object]:
    """Read an LLM stream in a thread, with a first-event limit and a frequent barge-in check."""
    box: queue.Queue = queue.Queue()
    stop = threading.Event()

    def work():
        try:
            for event in events:
                if stop.is_set():
                    break
                box.put(event)
        except Exception as err:  # handed to the consumer, which decides
            box.put(err if isinstance(err, LLMError) else LLMError(repr(err)))
        finally:
            close = getattr(events, "close", None)
            if close:
                close()

    threading.Thread(target=work, daemon=True).start()
    deadline = time.monotonic() + first_timeout
    try:
        while True:
            try:
                event = box.get(timeout=max(0.0, min(0.25, deadline - time.monotonic())))
            except queue.Empty:
                check_cut()
                if time.monotonic() >= deadline:
                    raise LLMTimeout("no event in time") from None
                continue
            if isinstance(event, Exception):
                raise event
            yield event
            if isinstance(event, Done):
                return
            deadline = time.monotonic() + idle_timeout
    finally:
        stop.set()


def make_llm() -> LLM:
    provider = env("LLM_PROVIDER", "anthropic")
    if provider == "fake":
        return FakeLLM()
    if provider == "anthropic":
        return AnthropicLLM(secret("anthropic-api-key"), env("CONVERSATION_MODEL"))
    raise ValueError(f"unknown LLM_PROVIDER: {provider}")

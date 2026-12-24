import json

import anthropic
import boto3
import httpx2
import pytest

import bank
import commands
import llm as llm_module
import runtime
import settings
from evaluation import AnthropicEvaluator, Evaluation
from state import CallState


def test_bank_shape():
    q = bank.QUESTIONS
    assert len(q) == 30 and len(bank.BY_ID) == 30
    assert sum(x["type"] == "behavioral" for x in q) == 10
    for role in ("frontend", "backend", "data-ai"):
        for level in ("junior", "mid", "senior"):
            assert sum(x["role"] == role and x["level"] == level for x in q) >= 2  # enough for one call
    for x in q:
        for lang in ("es", "en"):
            assert x["text"][lang] and x["hint"][lang] and len(x["follow_ups"][lang]) == 2
        assert x["rubric"]


@pytest.mark.parametrize("text,lang", [
    ("switch to English", "en"), ("en español", "es"), ("Cambia a inglés, por favor", "en"), ("English please", "en"),
    ("¿Podemos seguir en español?", "es"), ("switch tu inglis", "en"),
    ("The documentation was only available in English so I translated it for the team", ""),
    ("Mi equipo de trabajo escribía los documentos en inglés", ""), ("hola", "")])
def test_language_switch(text, lang):
    assert commands.language_switch(text) == lang


@pytest.mark.parametrize("text,answer", [
    ("sí", True), ("Sí, no hay problema", True), ("no", False), ("no thanks", False), ("I don't want to", False),
    ("claro que sí", True), ("¿quién habla?", None)])
def test_yes_no(text, answer):
    assert commands.yes_no(text) is answer


def test_profile_and_commands():
    assert commands.role("datos e inteligencia artificial") == "data-ai" and commands.role("back end") == "backend"
    assert commands.level("semi senior") == "mid" and commands.level("Sr.") == "senior"
    assert commands.command("repeat that please") == "repeat"
    assert commands.command("I had to repeat the whole migration because the first one failed at night") == ""


def _client(handler):
    return anthropic.Anthropic(api_key="k", max_retries=0,
                               http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)))


def _message(content, stop):
    return {"id": "msg_1", "type": "message", "role": "assistant", "model": "m", "content": content,
            "stop_reason": stop, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}


def _sse(stop):
    events = [
        {"type": "message_start", "message": _message([], None)},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Hola."}},
        {"type": "content_block_stop", "index": 0},
        {"type": "content_block_start", "index": 1, "content_block": {"type": "tool_use", "id": "t1", "name": "end_interview", "input": {}}},
        {"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": '{"reason": "x"}'}},
        {"type": "content_block_stop", "index": 1},
        {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": 5}},
        {"type": "message_stop"}]
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)


def test_anthropic_llm_with_a_local_transport():
    seen, stop = [], ["tool_use"]

    def answer(request):
        seen.append(json.loads(request.content))
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, text=_sse(stop[0]))

    model = llm_module.AnthropicLLM("k")
    model.client = _client(answer)
    events = list(model.stream([], [{"role": "user", "content": "hi"}], []))
    assert [type(e).__name__ for e in events] == ["Text", "ToolStart", "Done"]
    assert events[-1].tool_calls[0].input == {"reason": "x"}
    assert seen[0]["model"] == "claude-haiku-5-5" and seen[0]["thinking"] == {"type": "disabled"}
    assert not {"temperature", "top_p", "top_k"} & set(seen[0])
    for bad in ("refusal", "max_tokens"):
        stop[0] = bad
        with pytest.raises(llm_module.LLMError):
            list(model.stream([], [{"role": "user", "content": "hi"}], []))


def test_evaluator_request_with_a_local_transport():
    c = {"score": 4, "reason": "ok"}
    body = {"clarity": c, "structure": c, "technical": c, "fluency": c, "strength": "s", "improvement": "i",
            "questions": [], "next_steps": []}
    seen = []

    def answer(request):
        seen.append((request.headers["anthropic-beta"], json.loads(request.content)))
        return httpx2.Response(200, json=_message([{"type": "text", "text": json.dumps(body)}], "end_turn"))

    evaluator = AnthropicEvaluator()
    evaluator.client = _client(answer)
    assert isinstance(evaluator(CallState("CA1")), Evaluation)
    beta, request = seen[0]
    assert request["model"] == "claude-sonnet-5-6" and request["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in beta
    assert request["output_config"]["effort"] == "medium" and request["output_config"]["format"]["type"] == "json_schema"


def test_ssm_secret_name(monkeypatch):
    boto3.client("ssm").put_parameter(Name="/voice-interview-line/phone-hash-salt", Value="abc", Type="SecureString")
    assert settings.secret("phone-hash-salt") == "abc"


def test_scheduler_limits_the_delay():
    sqs = boto3.client("sqs")
    url = sqs.create_queue(QueueName="timers")["QueueUrl"]
    runtime.make_scheduler(sqs, url)(-3, {"kind": "silence"})
    assert json.loads(sqs.receive_message(QueueUrl=url)["Messages"][0]["Body"]) == {"kind": "silence"}
    runtime.make_scheduler(sqs, url)(99999, {"kind": "deadline"})  # SQS rejects more than 900

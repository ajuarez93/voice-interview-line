"""The four tools the model can call. None of them can reach data outside this call."""
import json

import bank
from state import TOTAL_QUESTIONS, CallState

ROLES, LEVELS, LANGS = ("frontend", "backend", "data-ai"), ("junior", "mid", "senior"), ("es", "en")


def _tool(name, description, properties):
    return {
        "name": name, "description": description, "eager_input_streaming": True,
        "input_schema": {"type": "object", "properties": properties,
                         "required": list(properties), "additionalProperties": False},
    }


TOOLS = [
    _tool("get_question", "Get the next interview question from the bank. Call it after record_answer.", {
        "role": {"type": "string", "enum": list(ROLES)},
        "level": {"type": "string", "enum": list(LEVELS)},
        "lang": {"type": "string", "enum": list(LANGS)},
        "exclude": {"type": "array", "items": {"type": "string"}, "description": "Question ids already used."},
    }),
    _tool("record_answer", "Save the caller's complete answer to the current question.", {
        "qid": {"type": "string", "description": "The current_question_id."},
        "summary": {"type": "string", "description": "One or two sentences with what the caller answered."},
    }),
    _tool("switch_language", "Change the language of the call.", {"lang": {"type": "string", "enum": list(LANGS)}}),
    _tool("end_interview", "End the interview when the caller wants to stop.", {
        "reason": {"type": "string", "description": "Short reason."},
    }),
]


class ToolInputError(Exception):
    """Bad arguments from the model. The model gets the message and can correct the call."""


def next_question(state: CallState, role="", level="", exclude=()) -> dict:
    """Pick a question and make it the current one."""
    question = bank.pick(role or state.role, level or state.level, {*state.asked, *exclude})
    state.asked.append(question["id"])
    state.current_q = question["id"]
    state.q_spoken = state.follow_up_used = False
    state.turns_on_q = state.hints_on_q = 0
    return question


def record(state: CallState, summary: str) -> None:
    state.answers.append({"qid": state.current_q, "summary": summary[:600],
                          "hints": state.hints_on_q, "follow_up": state.follow_up_used})
    state.current_q = ""


def _one_of(value, allowed, name):
    if value not in allowed:
        raise ToolInputError(f"{name} must be one of {', '.join(allowed)}")
    return value


def run(state: CallState, name: str, args: dict) -> str:
    """Apply one tool call to the state and return the text of its result."""
    if not isinstance(args, dict):
        raise ToolInputError("arguments must be an object")
    if name == "record_answer":
        summary = args.get("summary")
        if not state.current_q or args.get("qid") != state.current_q:
            raise ToolInputError(f"qid must be the current question: {state.current_q or 'none'}")
        if not isinstance(summary, str) or not summary.strip():
            raise ToolInputError("summary is required")
        record(state, summary)
        return json.dumps({"saved": True, "answers": len(state.answers), "of": TOTAL_QUESTIONS})
    if name == "get_question":
        if state.current_q:
            raise ToolInputError("the current question has no recorded answer; call record_answer first")
        if len(state.asked) >= TOTAL_QUESTIONS:
            return json.dumps({"done": True})
        exclude = args.get("exclude") or []
        if not isinstance(exclude, list) or not all(isinstance(q, str) for q in exclude):
            raise ToolInputError("exclude must be a list of ids")
        question = next_question(state, _one_of(args.get("role"), ROLES, "role"),
                                 _one_of(args.get("level"), LEVELS, "level"), exclude)
        lang = state.lang
        return json.dumps({"id": question["id"], "text": question["text"][lang],
                           "follow_ups": question["follow_ups"][lang]}, ensure_ascii=False)
    if name == "switch_language":
        state.lang, state.lang_chosen = _one_of(args.get("lang"), LANGS, "lang"), True
        return json.dumps({"lang": state.lang, "note": "Continue in this language."})
    if name == "end_interview":
        state.end_reason = str(args.get("reason", ""))[:100] or "model"
        return json.dumps({"ended": True})
    raise ToolInputError(f"unknown tool: {name}")

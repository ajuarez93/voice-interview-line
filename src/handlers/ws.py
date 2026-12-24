"""WebSocket routes ($connect, $default, $disconnect) of the Conversation Relay session."""
import json

import runtime
from engine import log
from relay import signature_ok
from settings import env, secret
from store import Cut

OK = {"statusCode": 200}


def handler(event, _context=None):
    context = event["requestContext"]
    route, connection_id = context["routeKey"], context["connectionId"]
    if route == "$connect":
        headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
        valid = signature_ok(secret("twilio-auth-token"), env("WS_URL"), {}, headers.get("x-twilio-signature", ""))
        return OK if valid else {"statusCode": 403}
    d = runtime.deps()
    if route == "$disconnect":
        call_sid = d.store.call_for(connection_id)
        if call_sid:
            d.postcall(call_sid)
        return OK
    try:
        _dispatch(d, connection_id, json.loads(event["body"]))
    except Cut:
        log("cut", connection=connection_id)
    return OK


def _dispatch(d, connection_id: str, message: dict) -> None:
    engine, kind = d.engine(), message.get("type")
    if kind == "setup":
        engine.on_setup(message["callSid"], connection_id)
        return
    call_sid = d.store.call_for(connection_id)
    if not call_sid:
        log("unknown_connection", type=kind)
    elif kind == "prompt":
        if message.get("last", True):
            engine.on_prompt(call_sid, message.get("voicePrompt") or "")
        else:
            engine.on_partial(call_sid)
    elif kind == "interrupt":
        engine.on_interrupt(call_sid, message.get("utteranceUntilInterrupt") or "")
    elif kind == "dtmf":
        engine.on_dtmf(call_sid, str(message.get("digit", "")))
    elif kind == "info":
        if message.get("name") in ("agentSpeaking", "clientSpeaking"):
            engine.on_speaker(call_sid, message["name"], message.get("value"))
    elif kind == "error":
        log("relay_error", call=call_sid, description=str(message.get("description"))[:300])

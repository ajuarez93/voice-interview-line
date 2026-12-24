"""Voice webhook (Function URL): checks the signature and the limits, returns TwiML."""
import base64
import hashlib
import hmac
from urllib.parse import parse_qsl

import runtime
from engine import log
from relay import connect_twiml, say_twiml, signature_ok
from settings import env, env_num, line_is_closed, secret
from state import CallState
from texts import CLOSED, GREETING, LIMIT


def hash_number(number: str) -> str:
    """Salted SHA-256. The clear number is never stored or logged."""
    return hmac.new(secret("phone-hash-salt").encode(), number.encode(), hashlib.sha256).hexdigest()


def _xml(body: str) -> dict:
    return {"statusCode": 200, "headers": {"content-type": "text/xml; charset=utf-8"}, "body": body}


def handler(event, _context=None):
    body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body).decode()
    params = dict(parse_qsl(body, keep_blank_values=True))
    query = event.get("rawQueryString")
    url = f"https://{event['requestContext']['domainName']}{event.get('rawPath', '/')}" + (f"?{query}" if query else "")
    headers = {k.lower(): v for k, v in event.get("headers", {}).items()}
    if not signature_ok(secret("twilio-auth-token"), url, params, headers.get("x-twilio-signature", "")):
        return {"statusCode": 403, "body": "invalid signature"}

    if line_is_closed():
        return _xml(say_twiml(*CLOSED))
    d, call_sid = runtime.deps(), params["CallSid"]
    if not d.store.count(f"NUMBER#{hash_number(params.get('From', ''))}", int(env_num("CALLS_PER_NUMBER", 3))):
        log("limit_number", call=call_sid)
        return _xml(say_twiml(*LIMIT))
    if not d.store.count("ALL", int(env_num("CALLS_PER_DAY", 100))):
        log("limit_total", call=call_sid)
        return _xml(say_twiml(*CLOSED))
    d.store.create_call(CallState(call_sid=call_sid, started_at=d.clock()))
    return _xml(connect_twiml(env("WS_URL"), GREETING))

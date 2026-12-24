"""After the call: evaluation, HTML report in S3, SMS with the link."""
import json
import secrets

import runtime
from engine import log
from evaluation import AnthropicEvaluator
from report import render
from settings import env, env_num, secret

# Only characters of the GSM-7 alphabet: other accents would double the SMS segments.
SMS = {
    "es": "Codigo Guerrero: tu reporte de entrevista ya se puede ver por {days} dias: {url}",
    "en": "Codigo Guerrero: your interview report is ready for {days} days: {url}",
}


class TwilioSms:
    def __init__(self):
        from twilio.rest import Client

        self.client = Client(secret("twilio-account-sid"), secret("twilio-auth-token"))

    def __call__(self, call_sid: str, body: str) -> None:
        """Ask Twilio for the caller's number, so that it stays only in memory."""
        number = self.client.calls(call_sid).fetch()._from
        self.client.messages.create(to=number, from_=env("SMS_FROM"), body=body)


def save_report(key: str, html: str) -> None:
    import boto3

    boto3.client("s3").put_object(Bucket=env("REPORT_BUCKET"), Key=key, Body=html.encode(),
                                  ContentType="text/html; charset=utf-8", CacheControl="private, no-store")


def process(call_sid: str, store, evaluate, send_sms) -> str:
    session = store.load(call_sid)
    if not session or not session.state.sms_ok or not session.state.answers:
        return "skipped"
    state, days = session.state, int(env_num("REPORT_DAYS", 7))
    html = render(state, evaluate(state))
    token = secrets.token_urlsafe(16)
    key = f"reports/{token}.html"
    save_report(key, html)
    store.put_report(token, key, days)
    # Claimed just before sending: a retry after a failed evaluation works, a second SMS does not happen.
    if not store.claim(call_sid, "sms_claimed"):
        return "duplicate"
    send_sms(call_sid, SMS[state.lang].format(days=days, url=f"{env('REPORT_BASE_URL')}r/{token}"))
    return "sent"


def handler(event, _context=None):
    for record in event["Records"]:
        call_sid = json.loads(record["body"])["call_sid"]
        log("postcall", call=call_sid, result=process(
            call_sid, runtime.deps().store, lambda state: AnthropicEvaluator()(state),
            lambda sid, body: TwilioSms()(sid, body)))

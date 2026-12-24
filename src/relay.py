"""Conversation Relay: TwiML and the JSON messages this app sends.

Schema: https://www.twilio.com/docs/voice/conversationrelay/websocket-messages
"""
import json

from twilio.request_validator import RequestValidator
from twilio.twiml.voice_response import Connect, VoiceResponse

LOCALES = {"es": "es-US", "en": "en-US"}
# Default ElevenLabs voices listed by Twilio for each language.
VOICES = {"es": "uDhfdG2VwEjWZ4JYzggn", "en": "UgBBYS2sOqTuMpoF3BR0"}
SLOW_SETTINGS = "-0.8_0.5_0.75"  # speed_stability_similarity
HINTS = "English, español, switch to English, en español, frontend, backend, junior, mid, senior, hint, pista"


def signature_ok(auth_token: str, url: str, params: dict, signature: str) -> bool:
    """Validate X-Twilio-Signature. Accepts the URL with or without the trailing slash."""
    if not signature:
        return False
    validator = RequestValidator(auth_token)
    variants = {url, url.rstrip("/"), url.rstrip("/") + "/"}
    return any(validator.validate(u, params, signature) for u in variants)


def connect_twiml(ws_url: str, greeting: str) -> str:
    response = VoiceResponse()
    connect = Connect()
    relay = connect.conversation_relay(
        url=ws_url,
        welcome_greeting=greeting,
        language=LOCALES["es"],
        tts_provider="ElevenLabs",
        transcription_provider="Deepgram",
        speech_model="nova-3-general",
        interruptible="any",
        dtmf_detection=True,
        report_input_during_agent_speech="dtmf",
        # Interview answers have thinking pauses; semantic turn detection does not cut them.
        turn_detection=True,
        partial_prompt_on_hangup=False,
        partial_prompts=True,  # shows that the caller is speaking, so the silence timer waits
        events="speaker-events",
        hints=HINTS,
    )
    for lang, code in LOCALES.items():
        relay.language(code=code, tts_provider="ElevenLabs", voice=VOICES[lang],
                       transcription_provider="Deepgram", speech_model="nova-3-general")
    response.append(connect)
    return str(response)


def say_twiml(es: str, en: str) -> str:
    response = VoiceResponse()
    response.say(es, language="es-MX")
    response.say(en, language="en-US")
    response.hangup()
    return str(response)


def text(token: str, last: bool, interruptible: bool | None = None) -> dict:
    message = {"type": "text", "token": token, "last": last}
    if interruptible is not None:
        message["interruptible"] = interruptible
    return message


def language(lang: str) -> dict:
    """Both languages are declared in the TwiML, so the codes are enough."""
    return {"type": "language", "ttsLanguage": LOCALES[lang], "transcriptionLanguage": LOCALES[lang]}


def slower() -> dict:
    return {"type": "config", "language": [
        {"code": code, "voice": VOICES[lang] + SLOW_SETTINGS} for lang, code in LOCALES.items()
    ]}


def end(reason: str) -> dict:
    return {"type": "end", "handoffData": json.dumps({"reason": reason})}

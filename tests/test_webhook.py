"""Entry points: signature, kill switch and limits."""
import xml.etree.ElementTree as ET

from relay_client import CALLER, WS_URL


def test_twiml_connects_to_conversation_relay(call):
    relay = ET.fromstring(call.webhook()["body"]).find("Connect/ConversationRelay")
    assert relay.get("url") == WS_URL
    assert (relay.get("ttsProvider"), relay.get("transcriptionProvider")) == ("ElevenLabs", "Deepgram")
    assert relay.get("dtmfDetection") == "true" and "no grabo audio" in relay.get("welcomeGreeting")
    assert [l.get("code") for l in relay.findall("Language")] == ["es-US", "en-US"]


def test_bad_signature_is_rejected(call):
    assert call.webhook(token="other")["statusCode"] == 403
    assert call.connect(token="other")["statusCode"] == 403


def test_kill_switch(call, monkeypatch):
    monkeypatch.setenv("KILL_SWITCH", "true")
    root = ET.fromstring(call.webhook()["body"])
    assert "The line is closed for today" in root.findall("Say")[1].text
    assert root.find("Hangup") is not None and root.find("Connect") is None


def test_three_calls_per_number_per_day(call):
    bodies = [call.webhook(call=f"CA{i}")["body"] for i in range(4)]
    assert ["<Connect>" in b for b in bodies] == [True, True, True, False]
    assert "<Connect>" in call.webhook(caller="+525500000002", call="CA9")["body"]
    call.clock.now += 86400
    assert "<Connect>" in call.webhook(call="CA10")["body"]


def test_daily_budget(call, monkeypatch):
    monkeypatch.setenv("CALLS_PER_DAY", "1")
    call.webhook(call="CA1")
    assert "<Connect>" not in call.webhook(caller="+525500000002", call="CA2")["body"]


def test_clear_number_is_never_stored(call, table, capsys):
    call.to_interview()
    call.say("Reduje el alcance del proyecto.")
    assert CALLER[1:] not in str(table.scan()["Items"])
    out = capsys.readouterr().out
    assert CALLER[1:] not in out and "alcance" not in out

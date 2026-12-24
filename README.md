# Voice Interview Line

> Licensed under the Apache License 2.0. See [LICENSE](LICENSE).

A phone line where Latin American developers practice a short technical interview with an AI interviewer, in Spanish or English, and can change language in the middle of the call. Started by Código Guerrero as an entry for the Twilio Voice AI Hackathon (Track 1: The Voice AI Agent). It was not submitted: the project is published as a complete, tested reference implementation instead.

**Status:** built and tested locally with fakes (57 tests, `sam build` and `sam validate` pass). There is no live deployment and no phone number: Conversation Relay needs a paid Twilio account, and this project runs without one. See [What it takes to turn it on](#what-it-takes-to-turn-it-on).

## What a call is like

1. The agent says it is an AI, explains that it does not record audio, and asks for consent.
2. It asks for language, area (frontend, backend, data and AI) and level (junior, mid, senior).
3. It asks one behavioral and two technical questions from a curated bank, with one follow-up when an answer is short.
4. It says one strength and one improvement, and asks for permission to send the report.
5. After the call, the caller gets an SMS with a link to a report: clarity, STAR structure, technical accuracy and fluency.

At any time the caller can interrupt, or say "repeat", "slower", "hint", "switch to English" or "en español". Key 0 repeats and key 9 ends. A call takes 5 to 7 minutes, with a limit of 10.

## How it works

Twilio Conversation Relay does speech recognition and speech synthesis. AWS Lambda, behind an API Gateway WebSocket, streams the replies of Claude Haiku 5.5 sentence by sentence. Claude Sonnet 5.6 writes the evaluation after the call. See [docs/architecture.md](docs/architecture.md).

| Path | Content |
|---|---|
| `src/engine.py` | The conversation: one method per event |
| `src/handlers/` | Lambda entry points |
| `src/llm.py` | LLM interface, `AnthropicLLM` and `FakeLLM` (`LLM_PROVIDER=anthropic` or `fake`) |
| `src/bank/questions.json` | 30 questions in both languages |
| `src/prompts/` | System prompts in both languages |
| `tests/relay_client.py` | Fake Conversation Relay client |
| `template.yaml` | AWS SAM infrastructure |

## Run the tests

You need Python 3.12. The tests make no network calls and need no keys.

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q
python scripts/latency.py --turns 50 --llm-ms 400
sam validate --lint
```

`latency.py` measures the time that the app adds with a simulated model. It is not the latency of a real call.

## What it takes to turn it on

Nothing here is deployed. To run it for real you need a paid Twilio account (Conversation Relay is not available on trial accounts), an AWS account, and a Claude API key. Expected cost at list prices: about USD 0.27 per 3-minute call, most of it Conversation Relay.

1. In Twilio, accept the Predictive and Generative AI/ML Features Addendum (Voice settings) and buy a number with voice and SMS. Complete the SMS registration that the number needs, and enable the SMS destination countries.
2. Create four `SecureString` parameters in SSM Parameter Store, in `us-east-1`:

   | Name | Value |
   |---|---|
   | `/voice-interview-line/anthropic-api-key` | Claude API key |
   | `/voice-interview-line/twilio-account-sid` | Twilio Account SID |
   | `/voice-interview-line/twilio-auth-token` | Twilio primary Auth Token |
   | `/voice-interview-line/phone-hash-salt` | A long random string |

3. Copy `samconfig.toml.example` to `samconfig.toml` and set `SmsFromNumber`.
4. Run `sam build && sam deploy`.
5. In the Twilio number, set "A call comes in" to the `VoiceWebhookUrl` output, with HTTP POST.

To close the line, deploy with `KillSwitch=true`, or set `KILL_SWITCH=true` in `VoiceFunction`. New calls hear "The line is closed for today". `CallsPerNumber` and `CallsPerDay` limit the cost.

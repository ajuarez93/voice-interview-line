# Architecture

```mermaid
flowchart LR
  caller([Caller]) <-->|phone| twilio[Twilio Voice<br/>Conversation Relay<br/>Deepgram STT, ElevenLabs TTS]
  twilio -->|webhook, signed| voice[VoiceFunction<br/>Function URL]
  voice -->|TwiML| twilio
  twilio <-->|WebSocket, signed| api[API Gateway WebSocket]
  api --> ws[WebSocketFunction]
  ws -->|text, language, config, end| api
  ws <-->|stream| haiku[Claude Haiku 5.5]
  voice --> db[(DynamoDB<br/>state, limits, links)]
  ws <--> db
  ws -->|delayed messages| timers[[TimerQueue]] --> timer[TimerFunction]
  timer -->|silence, goodbye, limit| api
  ws -->|$disconnect| post[[PostcallQueue]] --> eval[PostcallFunction]
  eval --> sonnet[Claude Sonnet 5.6]
  eval --> s3[(S3 report)]
  eval -->|SMS| twilio
  caller -->|link, 7 days| report[ReportFunction] -->|redirect, 15 min| s3
```

## One turn

```mermaid
sequenceDiagram
  participant T as Conversation Relay
  participant A as Lambda A
  participant D as DynamoDB
  participant L as LLM
  participant B as Lambda B
  T->>A: prompt
  A->>D: epoch 6 to 7
  A->>L: stream
  L-->>A: sentence 1
  A->>D: is epoch still 7?
  A->>T: text (last=false)
  T->>B: interrupt (caller speaks)
  B->>D: epoch 7 to 8, keep only the text that was heard
  L-->>A: sentence 2
  A->>D: is epoch still 7? No
  Note over A: stop, send nothing more
```

Each caller event adds 1 to `epoch`. A Lambda compares its epoch before each message, and every 0.25 s while it waits for the model. State saves are conditional on the epoch, so a turn that was cut cannot overwrite the new one.

## Stages

`consent → role → level → interview → permission → ending → ended`

Rules in `src/commands.py` read the consent, the profile and the voice commands. The model works only in the interview and in the spoken summary. Code, not the model, controls the number of questions, the consent, the SMS permission and the end of the call.

## Failure handling

| Failure | Response |
|---|---|
| 8 s of silence | "Are you still there?"; the second time, a polite close |
| No first LLM event in 2.5 s, or an LLM error | Short filler and one retry; then the next question from the local bank |
| Tool error | Bad arguments go back to the model; a crash uses the local bank |
| Empty transcript twice | Ask the caller to repeat, and offer keys 0 and 9 |
| Model stays on one question | After 4 turns the code moves to the next question |
| Call at 8 min | Go to the summary with the answers so far |
| Call at 9 min 45 s | Goodbye and `end` |
| Limits or `KILL_SWITCH=true` | TwiML `<Say>` and hang up |
| Evaluation or S3 fails | SQS retries 3 times, then the dead-letter queue. The SMS is sent at most once |

## Decisions

- **Silence timer.** Conversation Relay has no silence event, and Lambda has no long-running process. A delayed SQS message carries the epoch; it does nothing if something happened in between. `agentSpeaking` and `clientSpeaking` events, and partial prompts, stop it from talking over the caller.
- **Goodbye, then `end`.** `end` returns control of the call to Twilio, and the docs do not say that pending speech is played first. The app sends `end` after `agentSpeaking: off`, or after an estimate of the speech time.
- **Report link.** A URL presigned with Lambda role credentials expires with those credentials, in hours. The SMS has a link to `ReportFunction`, valid for 7 days, which redirects to a new 15-minute presigned URL.
- **Thinking is off in the call.** Barge-in rewrites the last assistant turn to what the caller heard. That edit would invalidate thinking blocks. It also gives a faster first sentence.
- **Slower speech.** The `slower` command sends a `config` message with ElevenLabs speed 0.8. This works with the Flash models, not with v3 or v4.

## Privacy

- No audio is recorded. The transcript stays in DynamoDB for 30 days, and the report in S3 for 30 days.
- The phone number is stored only as a salted SHA-256 (HMAC). To send the SMS, the app asks Twilio for the number of the call and keeps it in memory.
- Logs have the call SID and timings, never caller text or numbers.

"""Call state. One instance per callSid, stored as JSON in DynamoDB."""
import json
from dataclasses import asdict, dataclass, field

CONSENT, ROLE, LEVEL, INTERVIEW, PERMISSION, ENDING, ENDED = (
    "consent", "role", "level", "interview", "permission", "ending", "ended",
)
TOTAL_QUESTIONS = 3


@dataclass
class CallState:
    call_sid: str
    started_at: float = 0.0
    connection_id: str = ""
    lang: str = "es"
    lang_chosen: bool = False
    stage: str = CONSENT
    role: str = ""
    level: str = ""
    asked: list = field(default_factory=list)      # question ids already used
    current_q: str = ""                            # question waiting for an answer
    q_spoken: bool = False                         # the current question was sent to the caller
    turns_on_q: int = 0
    follow_up_used: bool = False
    hints_on_q: int = 0
    answers: list = field(default_factory=list)    # {qid, summary, hints, follow_up}
    transcript: list = field(default_factory=list)  # {role: user|assistant, text}
    last_spoken: str = ""
    reasks: int = 0
    empty_prompts: int = 0
    silences: int = 0
    slow: bool = False
    sms_ok: bool = False
    ending_at: float = 0.0                         # earliest time the goodbye can be over
    end_reason: str = ""

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, raw: str) -> "CallState":
        return cls(**json.loads(raw))

    def add(self, role: str, text: str) -> None:
        if text.strip():
            self.transcript.append({"role": role, "text": text.strip()})

"""Delayed messages: caller silence, goodbye finished, and the call time limit."""
import json

import runtime
from engine import log
from store import Cut


def handler(event, _context=None):
    for record in event["Records"]:
        message = json.loads(record["body"])
        try:
            runtime.deps().engine().on_timer(message)
        except Cut:
            log("cut", timer=message["kind"])

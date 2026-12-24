"""Builds the real dependencies once per container. Tests replace `deps`."""
import json
import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Callable

from engine import Engine
from llm import make_llm
from settings import env
from store import Cut, Store


@dataclass
class Deps:
    store: Store
    send: Callable[[str, dict], None]
    schedule: Callable[[float, dict], None]
    postcall: Callable[[str], None]
    llm: Callable[[], Any]
    clock: Callable[[], float]

    def engine(self) -> Engine:
        """A new engine per event: it holds the state of one turn."""
        return Engine(self.store, self.send, self.schedule, self.llm, self.clock)


def make_sender(client) -> Callable[[str, dict], None]:
    def send(connection_id: str, message: dict) -> None:
        try:
            client.post_to_connection(ConnectionId=connection_id,
                                      Data=json.dumps(message, ensure_ascii=False).encode())
        except client.exceptions.GoneException as err:  # the caller hung up
            raise Cut() from err
    return send


def make_scheduler(sqs, queue_url: str) -> Callable[[float, dict], None]:
    def schedule(delay: float, message: dict) -> None:
        sqs.send_message(QueueUrl=queue_url, MessageBody=json.dumps(message),
                         DelaySeconds=min(900, max(0, math.ceil(delay))))
    return schedule


@lru_cache(maxsize=1)
def _build() -> Deps:
    import time

    import boto3

    store = Store(boto3.resource("dynamodb").Table(env("TABLE_NAME")))
    send = make_sender(boto3.client("apigatewaymanagementapi", endpoint_url=env("WS_ENDPOINT")))
    sqs = boto3.client("sqs")
    schedule = make_scheduler(sqs, env("TIMER_QUEUE_URL"))
    enqueue = make_scheduler(sqs, env("POSTCALL_QUEUE_URL"))
    return Deps(store, send, schedule, lambda call_sid: enqueue(0, {"call_sid": call_sid}), lru_cache(maxsize=1)(make_llm), time.time)


def deps() -> Deps:
    return _build()

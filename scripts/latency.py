"""Measure prompt -> first text locally, with a mocked LLM and an in-memory DynamoDB.

    python scripts/latency.py --turns 50 --llm-ms 400

It reports the time this app adds on top of the LLM. It does not include the network, Twilio,
speech recognition, speech synthesis or the real model: measure those with live calls.
"""
import argparse
import contextlib
import io
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
os.environ.update(AWS_ACCESS_KEY_ID="test", AWS_SECRET_ACCESS_KEY="test", AWS_SESSION_TOKEN="test",
                  AWS_DEFAULT_REGION="us-east-1", LLM_PROVIDER="fake")

import boto3  # noqa: E402
from moto import mock_aws  # noqa: E402

import handlers.voice  # noqa: E402
import handlers.ws  # noqa: E402
import runtime  # noqa: E402
from llm import FakeLLM  # noqa: E402
from relay_client import TOKEN, WS_URL, RelayClient  # noqa: E402


def measure(turns: int, llm_ms: float) -> list:
    os.environ.update(WS_URL=WS_URL, CALLS_PER_NUMBER="1000000", CALLS_PER_DAY="1000000")
    handlers.voice.secret = handlers.ws.secret = lambda name: TOKEN
    table = boto3.resource("dynamodb").create_table(
        TableName="calls", BillingMode="PAY_PER_REQUEST", KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}])
    samples = []
    for _ in range(turns):
        llm = FakeLLM([["¿Qué resultado tuvo? ", "Cuéntame un poco más."]], first_token_delay=llm_ms / 1000)
        client = RelayClient(table, llm)
        runtime.deps = lambda c=client: c.deps
        client.to_interview()
        client.on_text = lambda: samples.append((time.perf_counter() - start) * 1000)
        start = time.perf_counter()
        client.say("Reduje el alcance del proyecto y avisé al cliente.")
    return samples


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--turns", type=int, default=50)
    parser.add_argument("--llm-ms", type=float, default=400, help="simulated time to the first token")
    args = parser.parse_args()
    with mock_aws(), contextlib.redirect_stdout(io.StringIO()):
        samples = sorted(measure(args.turns, args.llm_ms))
    p95 = samples[max(0, round(len(samples) * 0.95) - 1)]
    print(f"prompt -> first text, {len(samples)} turns, simulated first token {args.llm_ms:.0f} ms")
    print(f"p50 {statistics.median(samples):.0f} ms | p95 {p95:.0f} ms | max {samples[-1]:.0f} ms")
    print(f"added by the app (p50): {statistics.median(samples) - args.llm_ms:.0f} ms, local mock of DynamoDB included")


if __name__ == "__main__":
    main()

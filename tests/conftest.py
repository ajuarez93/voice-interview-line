import boto3
import pytest
from moto import mock_aws

import runtime
import settings
from relay_client import TOKEN, WS_URL, RelayClient

SECRETS = {"anthropic-api-key": "k", "twilio-account-sid": "AC1", "twilio-auth-token": TOKEN, "phone-hash-salt": "salt"}


@pytest.fixture(autouse=True)
def environment(monkeypatch):
    for name, value in {"AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test", "AWS_SESSION_TOKEN": "test",
                        "AWS_DEFAULT_REGION": "us-east-1", "WS_URL": WS_URL, "TABLE_NAME": "calls",
                        "REPORT_BUCKET": "reports", "REPORT_BASE_URL": "https://r.example.com/",
                        "SMS_FROM": "+18005550100", "LLM_PROVIDER": "fake", "KILL_SWITCH": "false"}.items():
        monkeypatch.setenv(name, value)
    for module in ("handlers.voice", "handlers.ws", "handlers.postcall", "evaluation", "llm"):
        monkeypatch.setattr(f"{module}.secret", SECRETS.__getitem__)
    settings.secret.cache_clear()
    with mock_aws():
        yield


@pytest.fixture
def table():
    return boto3.resource("dynamodb").create_table(
        TableName="calls", BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}])


@pytest.fixture
def make_call(table, monkeypatch):
    def make(llm=None):
        client = RelayClient(table, llm)
        monkeypatch.setattr(runtime, "deps", lambda: client.deps)
        return client
    return make


@pytest.fixture
def call(make_call):
    return make_call()

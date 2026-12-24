"""Environment settings and SSM secrets. Secrets are read by name at runtime, never stored in env."""
import os
from functools import lru_cache

SECRET_NAMES = ("anthropic-api-key", "twilio-account-sid", "twilio-auth-token", "phone-hash-salt")


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def env_num(name: str, default: float) -> float:
    return float(os.environ.get(name) or default)


def line_is_closed() -> bool:
    return env("KILL_SWITCH", "false").strip().lower() in ("1", "true", "yes", "on")


@lru_cache(maxsize=None)
def secret(name: str) -> str:
    """Return one SecureString from Parameter Store, cached for the life of the container."""
    import boto3

    path = f"{env('SSM_PREFIX', '/voice-interview-line')}/{name}"
    return boto3.client("ssm").get_parameter(Name=path, WithDecryption=True)["Parameter"]["Value"]

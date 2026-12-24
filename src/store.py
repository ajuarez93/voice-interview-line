"""DynamoDB access. Single table, string key `pk`, TTL attribute `ttl`.

`epoch` is the barge-in mechanism. Every caller event that starts a new turn (or an
`interrupt`) adds 1. A Lambda that is still streaming compares its own epoch before each
message and stops when they differ. Saves are conditional on the epoch, so a turn that was
cut cannot overwrite the state of the turn that replaced it.
"""
import time
from dataclasses import dataclass

from botocore.exceptions import ClientError

from state import CallState

DAY = 86400
TTL_DAYS = 30


class Cut(Exception):
    """This turn was replaced by a newer caller event."""


@dataclass
class Session:
    state: CallState
    epoch: int
    activity_at: float      # last time someone was (or will be) speaking
    client_speaking: bool


class Store:
    def __init__(self, table, clock=time.time):
        self.table = table
        self.clock = clock

    def _ttl(self) -> int:
        return int(self.clock()) + TTL_DAYS * DAY

    @staticmethod
    def _session(item) -> Session:
        return Session(
            CallState.from_json(item["data"]), int(item["epoch"]),
            int(item.get("activity_ms", 0)) / 1000, bool(item.get("client_speaking", False)),
        )

    # Calls -----------------------------------------------------------------
    def create_call(self, state: CallState) -> None:
        self.table.put_item(Item={
            "pk": f"CALL#{state.call_sid}", "data": state.to_json(), "epoch": 0,
            "activity_ms": int(self.clock() * 1000), "client_speaking": False, "ttl": self._ttl(),
        })

    def load(self, call_sid: str) -> Session | None:
        item = self.table.get_item(Key={"pk": f"CALL#{call_sid}"}, ConsistentRead=True).get("Item")
        return self._session(item) if item else None

    def bump(self, call_sid: str) -> Session:
        """Start a new turn: cut whatever is streaming and return the fresh state."""
        item = self.table.update_item(
            Key={"pk": f"CALL#{call_sid}"}, UpdateExpression="ADD epoch :one",
            ConditionExpression="attribute_exists(pk)", ExpressionAttributeValues={":one": 1},
            ReturnValues="ALL_NEW",
        )["Attributes"]
        return self._session(item)

    def bump_if(self, call_sid: str, epoch: int) -> Session | None:
        """Like bump, only when nothing happened since `epoch` (timers)."""
        try:
            item = self.table.update_item(
                Key={"pk": f"CALL#{call_sid}"}, UpdateExpression="ADD epoch :one",
                ConditionExpression="epoch = :e", ExpressionAttributeValues={":one": 1, ":e": epoch},
                ReturnValues="ALL_NEW",
            )["Attributes"]
        except ClientError as err:
            if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return None
            raise
        return self._session(item)

    def epoch(self, call_sid: str) -> int:
        item = self.table.get_item(
            Key={"pk": f"CALL#{call_sid}"}, ConsistentRead=True, ProjectionExpression="epoch",
        ).get("Item")
        return int(item["epoch"]) if item else -1

    def save(self, state: CallState, epoch: int) -> None:
        try:
            self.table.update_item(
                Key={"pk": f"CALL#{state.call_sid}"}, UpdateExpression="SET #d = :d",
                ConditionExpression="epoch = :e", ExpressionAttributeNames={"#d": "data"},
                ExpressionAttributeValues={":d": state.to_json(), ":e": epoch},
            )
        except ClientError as err:
            if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise Cut() from err
            raise

    def touch(self, call_sid: str, at: float, client_speaking: bool | None = None) -> None:
        """Record speech activity without starting a turn."""
        expr, values = "SET activity_ms = :a", {":a": int(at * 1000)}
        if client_speaking is not None:
            expr += ", client_speaking = :c"
            values[":c"] = client_speaking
        self.table.update_item(
            Key={"pk": f"CALL#{call_sid}"}, UpdateExpression=expr,
            ConditionExpression="attribute_exists(pk)", ExpressionAttributeValues=values,
        )

    def claim(self, call_sid: str, flag: str) -> bool:
        """Set a one-time flag. False when another execution already set it."""
        try:
            self.table.update_item(
                Key={"pk": f"CALL#{call_sid}"}, UpdateExpression="SET #f = :t",
                ConditionExpression="attribute_exists(pk) AND attribute_not_exists(#f)",
                ExpressionAttributeNames={"#f": flag}, ExpressionAttributeValues={":t": True},
            )
            return True
        except ClientError as err:
            if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise

    # Connections -----------------------------------------------------------
    def link_connection(self, connection_id: str, call_sid: str) -> None:
        self.table.put_item(Item={"pk": f"CONN#{connection_id}", "call_sid": call_sid,
                                  "ttl": int(self.clock()) + DAY})

    def call_for(self, connection_id: str) -> str:
        item = self.table.get_item(Key={"pk": f"CONN#{connection_id}"}, ConsistentRead=True).get("Item")
        return item["call_sid"] if item else ""

    # Limits ----------------------------------------------------------------
    def count(self, key: str, limit: int) -> bool:
        """Add 1 to today's counter. False when the limit is already reached."""
        day = time.strftime("%Y-%m-%d", time.gmtime(self.clock()))
        try:
            self.table.update_item(
                Key={"pk": f"LIMIT#{key}#{day}"}, UpdateExpression="ADD n :one SET #t = :ttl",
                ConditionExpression="attribute_not_exists(n) OR n < :max",
                ExpressionAttributeNames={"#t": "ttl"},
                ExpressionAttributeValues={":one": 1, ":max": limit, ":ttl": int(self.clock()) + 2 * DAY},
            )
            return True
        except ClientError as err:
            if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise

    # Report links ----------------------------------------------------------
    def put_report(self, token: str, s3_key: str, days: int) -> None:
        self.table.put_item(Item={"pk": f"REPORT#{token}", "s3_key": s3_key,
                                  "ttl": int(self.clock()) + days * DAY})

    def report_key(self, token: str) -> str:
        item = self.table.get_item(Key={"pk": f"REPORT#{token}"}).get("Item")
        # DynamoDB deletes expired items late, so check the date here as well.
        return item["s3_key"] if item and int(item["ttl"]) > self.clock() else ""

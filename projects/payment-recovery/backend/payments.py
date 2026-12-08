"""Simulated payments only. The state transition is the sole simulated side effect."""
import hashlib
import json
import logging
import os
import re
import uuid

import boto3
from boto3.dynamodb.conditions import Attr
from botocore.exceptions import ClientError

LOG = logging.getLogger(__name__)
LOG.setLevel(logging.INFO)

def table():
    return boto3.resource("dynamodb").Table(os.environ["PAYMENT_TABLE"])

def response(status, body):
    return {"statusCode": status, "headers": {"Content-Type": "application/json"}, "body": json.dumps(body)}

def conditional(error):
    return error.response["Error"]["Code"] == "ConditionalCheckFailedException"

def submit(event, context):
    headers = {k.lower():v for k,v in (event.get("headers") or {}).items()}
    key = headers.get("idempotency-key", "")
    try:
        payload = json.loads(event.get("body") or "")
        amount = payload["amount_cents"]
        mode = payload.get("scenario", "success")
        if (not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", key) or type(amount) is not int
                or not 0 < amount <= 1_000_000 or mode not in ("success", "failure", "timeout")):
            raise ValueError
    except (KeyError, TypeError, ValueError, AttributeError):
        return response(400, {"error": "Invalid key or synthetic payment request"})
    fingerprint = hashlib.sha256(f"{amount}:{mode}".encode()).hexdigest()
    record = {"id": key, "fingerprint": fingerprint, "amount_cents": amount,
              "scenario": mode, "state": "pending", "attempts": 0}
    db = table()
    try:
        db.put_item(Item=record, ConditionExpression="attribute_not_exists(id)")
    except ClientError as exc:
        if not conditional(exc):
            raise
        record = db.get_item(Key={"id": key}, ConsistentRead=True)["Item"]
        if record["fingerprint"] != fingerprint:
            return response(409, {"error": "Key was already used for different input"})
        return response(200, {"id": key, "state": record["state"]})
    LOG.info(json.dumps({"event": "simulation_accepted"}))
    return response(202, {"id": key, "state": "pending"})

def enqueue(event, context):
    """A schedule discovers persisted work independently of the submit request."""
    db = table()
    sqs = boto3.client("sqs")
    queue = os.environ["PAYMENT_QUEUE"]
    query = {"FilterExpression": Attr("state").eq("pending") & Attr("queued").not_exists(), "Limit": 50}
    sent = 0
    # Bound scheduled work. The next invocation walks past already queued rows.
    while not context or context.get_remaining_time_in_millis() > 5000:
        page = db.scan(**query)
        for item in page["Items"]:
            if context and context.get_remaining_time_in_millis() <= 5000:
                return {"queued": sent}
            sqs.send_message(QueueUrl=queue, MessageBody=json.dumps({"id": item["id"]}))
            db.update_item(Key={"id": item["id"]}, UpdateExpression="SET queued=:yes",
                           ExpressionAttributeValues={":yes": True})
            sent += 1
        if not page.get("LastEvaluatedKey"):
            break
        query["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    return {"queued": sent}

def process(key):
    db = table()
    record = db.get_item(Key={"id": key}, ConsistentRead=True).get("Item")
    if not record or record["state"] != "pending":
        return
    attempt = int(record["attempts"])
    failed = record["scenario"] == "failure" or (record["scenario"] == "timeout" and attempt == 0)
    token = uuid.uuid4().hex
    try:
        db.update_item(Key={"id": key},
                       ConditionExpression=Attr("state").eq("pending") & Attr("attempts").eq(attempt),
                       UpdateExpression="SET #state=:next, transition_id=:token ADD attempts :one",
                       ExpressionAttributeNames={"#state": "state"},
                       ExpressionAttributeValues={":next": "pending" if failed else "completed",
                                                  ":token": token, ":one": 1})
    except ClientError as exc:
        if not conditional(exc):
            raise
        if db.get_item(Key={"id": key}, ConsistentRead=True)["Item"]["state"] == "pending":
            raise RuntimeError("Concurrent attempt still pending")
        return
    if failed:
        raise RuntimeError("Synthetic processing failure")
    LOG.info(json.dumps({"event": "simulation_completed", "attempt": attempt + 1}))

def worker(event, context):
    failures = []
    for message in event["Records"]:
        try:
            process(json.loads(message["body"])["id"])
        except Exception:
            LOG.exception("Simulation message will be retried")
            failures.append({"itemIdentifier": message["messageId"]})
    return {"batchItemFailures": failures}

def recover(event, context):
    """Explicit operator path for a failed synthetic payment, after DLQ inspection."""
    key = event["id"]
    try:
        table().update_item(
            Key={"id": key}, ConditionExpression=Attr("state").eq("pending"),
            UpdateExpression="SET scenario=:success REMOVE queued",
            ExpressionAttributeValues={":success": "success"},
        )
    except ClientError as exc:
        if not conditional(exc):
            raise
        return {"requeued": False}
    return {"requeued": True}

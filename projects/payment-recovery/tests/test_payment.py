import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import boto3
from moto import mock_aws

from backend import payments


@mock_aws
class PaymentTests(unittest.TestCase):
    def setUp(self):
        boto3.resource("dynamodb").create_table(
            TableName="payments", KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST")
        self.sqs = boto3.client("sqs")
        dlq = self.sqs.create_queue(QueueName="dead")["QueueUrl"]
        arn = self.sqs.get_queue_attributes(QueueUrl=dlq, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
        self.queue = self.sqs.create_queue(QueueName="payments", Attributes={
            "VisibilityTimeout": "0", "RedrivePolicy": json.dumps({"deadLetterTargetArn": arn, "maxReceiveCount": 2})
        })["QueueUrl"]
        self.dlq = dlq
        self.enterContext(patch.dict(os.environ, {"PAYMENT_TABLE": "payments", "PAYMENT_QUEUE": self.queue}))

    def submit(self, mode="success", amount=100):
        return payments.submit({"headers": {"Idempotency-Key": "synthetic001"},
                                "body": json.dumps({"scenario": mode, "amount_cents": amount})}, None)["statusCode"]

    def consume(self):
        message = self.sqs.receive_message(QueueUrl=self.queue)["Messages"][0]
        result = payments.worker({"Records": [{"messageId": message["MessageId"], "body": message["Body"]}]}, None)
        if not result["batchItemFailures"]:
            self.sqs.delete_message(QueueUrl=self.queue, ReceiptHandle=message["ReceiptHandle"])
        return result

    def test_concurrent_requests_and_duplicate_workers(self):
        with ThreadPoolExecutor(4) as executor:
            outcomes = list(executor.map(lambda _: self.submit(), range(8)))
        self.assertEqual(outcomes.count(202), 1)
        self.assertEqual(outcomes.count(200), 7)
        self.assertEqual(self.submit(amount=101), 409)
        self.assertEqual(payments.enqueue({}, None), {"queued": 1})
        self.assertEqual(payments.enqueue({}, None), {"queued": 0})
        self.assertEqual(self.consume(), {"batchItemFailures": []})
        with ThreadPoolExecutor(4) as executor:
            list(executor.map(payments.process, ["synthetic001"] * 8))
        self.assertEqual(payments.table().get_item(Key={"id": "synthetic001"})["Item"]["attempts"], 1)

    def test_timeout_then_retry(self):
        self.submit("timeout")
        payments.enqueue({}, None)
        with self.assertLogs("backend.payments", "ERROR"):
            self.assertTrue(self.consume()["batchItemFailures"])
        self.assertEqual(self.consume(), {"batchItemFailures": []})

    def test_permanent_failure_reaches_dlq_and_operator_recovers(self):
        self.submit("failure")
        payments.enqueue({}, None)
        with self.assertLogs("backend.payments", "ERROR"):
            self.assertTrue(self.consume()["batchItemFailures"])
            self.assertTrue(self.consume()["batchItemFailures"])
        self.assertNotIn("Messages", self.sqs.receive_message(QueueUrl=self.queue))
        dead = self.sqs.receive_message(QueueUrl=self.dlq)["Messages"][0]
        self.assertTrue(payments.recover(json.loads(dead["Body"]), None)["requeued"])
        payments.enqueue({}, None)
        self.assertEqual(self.consume(), {"batchItemFailures": []})
        self.sqs.delete_message(QueueUrl=self.dlq, ReceiptHandle=dead["ReceiptHandle"])

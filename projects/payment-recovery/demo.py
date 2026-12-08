"""Run a zero-cost timeout/retry demonstration against Moto."""
import json
import os

import boto3
from moto import mock_aws
from backend import payments


def demo():
    os.environ.update(AWS_DEFAULT_REGION="us-east-1", AWS_EC2_METADATA_DISABLED="true", PAYMENT_TABLE="payments")
    with mock_aws():
        boto3.resource("dynamodb").create_table(
            TableName="payments", KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST")
        sqs = boto3.client("sqs")
        queue = sqs.create_queue(QueueName="payments", Attributes={"VisibilityTimeout": "0"})["QueueUrl"]
        os.environ["PAYMENT_QUEUE"] = queue
        event = {"headers": {"Idempotency-Key": "local-payment-demo"},
                 "body": json.dumps({"amount_cents": 1250, "scenario": "timeout"})}
        steps = {"Accepted": payments.submit(event, None)["statusCode"],
                 "Replay": payments.submit(event, None)["statusCode"],
                 "Queued": payments.enqueue({}, None)["queued"]}
        for index in (1, 2):
            message = sqs.receive_message(QueueUrl=queue)["Messages"][0]
            result = payments.worker({"Records": [{"messageId": message["MessageId"], "body": message["Body"]}]}, None)
            steps[f"Attempt {index}"] = "Retry requested" if result["batchItemFailures"] else "Completed"
            if not result["batchItemFailures"]:
                sqs.delete_message(QueueUrl=queue, ReceiptHandle=message["ReceiptHandle"])
        record = payments.table().get_item(Key={"id": "local-payment-demo"})["Item"]
        steps["Final state"] = record["state"]
        print(json.dumps(steps, indent=2))


if __name__ == "__main__":
    demo()

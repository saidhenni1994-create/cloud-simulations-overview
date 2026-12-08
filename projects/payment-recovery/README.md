# Serverless Payment Recovery & Duplicate Transaction Prevention

A simulated payment workflow and undeployed AWS SAM reference. It accepts integer test amounts in cents and never handles card information, real payments, or an external processor.
![Results captured from the local Moto payment demo](screenshot.png)

```mermaid
flowchart LR
  Client --> API[IAM-authorized API Gateway]
  API --> Submit[Submit Lambda]
  Submit --> DB[(DynamoDB idempotency and state)]
  Poller[Scheduled outbox poller] --> DB
  Poller --> Queue[SQS with redrive]
  Queue --> Worker[Worker Lambda]
  Worker --> DB
  Queue --> DLQ[Dead-letter queue]
  Operator[Operator recovery] --> DB
  DLQ --> Alarm[CloudWatch alarm]
```

## Run and verify

Use Python 3.12. Install `requirements.txt` and run `AWS_DEFAULT_REGION=us-east-1 AWS_EC2_METADATA_DISABLED=true python -m unittest discover -s tests -v`. Run `python demo.py` to exercise an accepted request, duplicate replay, synthetic timeout and successful retry under Moto. Lint `template.yaml` with `cfn-lint`. The demo does not deploy or send a financial transaction.

## Design decisions and recovery

A conditional insert assigns each idempotency key to one request fingerprint. A repeat with different input returns 409. The pending row is durable before enqueueing. The synthetic state change and attempt number are written atomically, so workers can tolerate duplicate standard-queue messages. AWS would retry only failed batch items with the queue visibility timeout and configured DLQ receive limit.

If a record remains pending, inspect the queue, Lambda logs, scheduled poller, and DLQ. Check the operator recovery result before acknowledging the old DLQ message. Recovery clears the queued marker and changes only the simulation outcome. The scheduler then enqueues the pending record again.

The simulator maps timeout mode to a retriable synthetic failure on the first attempt. It does not time out an external processor. The small workload uses a table scan and retains idempotency records. A larger workload needs indexed due work, bounded retention, a DLQ reconciliation policy, and processor-supported payment idempotency. IAM and CloudWatch alarms are defined in the reference and have not been exercised in AWS.

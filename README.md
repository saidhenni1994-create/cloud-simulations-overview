# Cloud and Production Support Labs

Reproducible local exercises for infrastructure, DevOps, and technical support. All incident records and suggested cloud designs are practice scenarios. This repository also preserves the [original simulation index](https://github.com/saidhenni1994-create/cloud-simulations-overview/blob/77c90fc3e631923db6dab7cf8f589f4042ee7df2/README.md).

```mermaid
flowchart LR
  Client --> Service[Kubernetes ClusterIP]
  Service --> Ready[Ready support-lab pods]
  Ready --> Logs[JSON request records]
  Logs --> CLI[Python incident summary]
  HCL[Terraform AWS definitions] --> Plan[Mocked Terraform plan]
```

## Install and run

Python 3.12 works for the CLI and HTTP tests.

```sh
python -m unittest discover -s tests -v
python ops.py --analyze fixtures/incident.jsonl
SIMULATE_DEPENDENCY_FAILURE=1 python ops.py
```

In another terminal, compare `curl -i http://127.0.0.1:8000/livez` with the response from `/readyz`. The fixture contains four requests and two upstream errors attributed to inventory. Log analysis reports malformed records separately and emits only selected fields.

### Docker and Kubernetes

Use a local kind cluster named `support-lab` with kubectl and Docker.

```sh
docker build -t support-lab:local .
kind create cluster --name support-lab
kind load docker-image support-lab:local --name support-lab
kubectl --context kind-support-lab apply -f k8s/app.yaml
kubectl --context kind-support-lab rollout status deployment/support-lab
kubectl --context kind-support-lab port-forward service/support-lab 8088:80
```

Check `http://localhost:8088/readyz`. To exercise an unready rollout, set `SIMULATE_DEPENDENCY_FAILURE=1` on the Deployment in that local context and inspect rollout status and EndpointSlices. Restore service with `kubectl --context kind-support-lab rollout undo deployment/support-lab`. The workload drops Linux capabilities, runs as a non-root user with a read-only filesystem, and omits the service-account token.

### Terraform and CI

With Terraform 1.7 or newer, run `terraform -chdir=terraform init -backend=false`, `terraform -chdir=terraform validate`, then `terraform -chdir=terraform test`. The test uses a mocked AWS provider and plan mode. The sample config includes a DynamoDB table and a table-scoped IAM policy document. GitHub Actions runs tests and builds the container image.

## Incident runbook

1. Confirm which requests are affected and compare the start time with the most recent rollout.
2. Compare liveness and readiness. If readiness is failing while liveness passes, inspect dependencies, pod events, and EndpointSlices before restarting anything.
3. Analyze sanitized logs by status and upstream. Roll back a confirmed bad rollout or repair the failing dependency. Verify request recovery and record what changed.

## Cloud design exercises

Run `python simulate.py fixtures/cloud-scenarios.json` to compare synthetic cost estimates, tunnel routing during outages, and application capacity after losing the largest zone. These are original practice models inspired by the scenarios in the old index. Rates and utilization are supplied as fixture inputs. The model outputs estimated differences and assumes immediate route selection and fixed per-instance throughput.

| Scenario | Evidence and proposed approach |
| --- | --- |
| Resilient cloud VPN concept | Model two independent tunnels and routing failover. Document failure detection, least privilege, and recovery verification. |
| Scalable application design | Sketch a load-balanced Elastic Beanstalk deployment across availability zones. Separate application health from dependent database health. |
| On-call response | Use the inventory fixture and readiness drill to identify the failing upstream, restore service, and draft a customer update. |
| Cloud cost analysis | Model compute as hours × rate and log storage as retained GB × rate. Compare utilization and retention assumptions before proposing savings. |


### Private compute and networking

The reusable module at `terraform/modules/private_compute` describes an EC2 instance in a private VPC subnet. Its security group has no inbound or outbound rules. The instance has no public IP and uses IMDSv2 and an encrypted root volume. The test uses a synthetic AMI ID and the mocked AWS provider. Run the Terraform commands above to evaluate both the DynamoDB and EC2 plans locally. The module is an isolated design exercise with no internet gateway, NAT gateway, or remote administration path.

The Kubernetes CI job also injects a synthetic dependency failure, checks that the rollout stalls at the readiness gate, reverses the faulty revision, and waits for healthy replicas.

## Portfolio applications

| Project | Repository path |
| --- | --- |
| Intelligent API Monitoring & Incident Management Platform | [Incident monitoring](projects/intelligent-api-monitoring/) |
| AI Receptionist & Appointment Management Platform | [Appointment receptionist](projects/appointment-receptionist/) |
| Serverless Payment Recovery & Duplicate Transaction Prevention | [Payment recovery](projects/payment-recovery/) |

## Enterprise Kubernetes Infrastructure Recovery

The existing kind drill starts the hardened Docker workload, confirms Service readiness, injects a dependency failure and rolls back the stalled update. [Recovery script](k8s/recover.sh) · [CPU autoscaling configuration](k8s/scaling.yaml)

```mermaid
flowchart LR
  GitHub[GitHub Actions] --> Docker[Container build]
  Docker --> Kind[Local kind cluster]
  Kind --> Service[ClusterIP Service]
  Service --> Pods[Readiness-gated Pods]
  Drill[Failure and rollback drill] --> Kind
  TF[Mock Terraform tests] --> EKS[Undeployed private EKS control plane]
  ADOT[Undeployed collector config] --> AWS[CloudWatch and X-Ray]
```

The **undeployed EKS reference** adds a private control plane, a two-AZ managed node group, immutable ECR with scan-on-push and retention, and private service access via ECR interface endpoints and an S3 gateway endpoint. The launch template requires IMDSv2 and encrypted gp3 worker storage. The group permits 2–4 nodes and rolls one worker at a time. HPA controls workload replicas when Metrics Server is available. The node-group range by itself does not install a node autoscaler.

| Component | Local or CI evidence | AWS reference |
| --- | --- | --- |
| Registry and worker pool | Docker image load into kind and Terraform mock-plan assertions | ECR, private endpoint routing and managed EKS nodes |
| Load balancing | ClusterIP Service routes requests between kind pods | [Internal ALB ingress](k8s/aws-reference/ingress.yaml) with IP targets and readiness checks |
| Recovery | CI stalls an unhealthy rollout, rolls back and waits for ready replicas | Same readiness and rolling deployment pattern |
| Observability | Workload stdout and probes in kind | Retained EKS audit logs and [ADOT exporter settings](k8s/observability/otel-aws-reference.yaml) for CloudWatch and X-Ray |

A real AWS rollout would require an approved change, access entries for private Kubernetes administration, a privately reachable registry for the controller and app images, AWS Load Balancer Controller with its own IAM identity, and workload instrumentation backed by the collector identity. The internal ALB manifest has an HTTP listener for the reference. TLS needs a regional certificate and explicit listener policy. The collector configuration uses a loopback receiver for a colocated sidecar. It defines exporter behavior and IAM policy, without installing a collector. The example uses the managed CNI policy on the worker role for simplicity. Production designs should move CNI permissions to its own workload identity. AWS ingress reconciliation, telemetry delivery and node autoscaling require separate integration tests.

For a failed local rollout, compare Deployment events, pod readiness and the Service's EndpointSlices. If the process is live but readiness fails, inspect dependency logs before restarting. Run `sh k8s/recover.sh` on the named local kind cluster to reproduce and reverse the fault. For AWS reference diagnosis, start with target health and controller events, then check the ingress class, subnet tags, endpoint access and workload identity.

## Media streaming and CDN troubleshooting

The [AWS Media Streaming & CDN Troubleshooting Lab](projects/media-streaming-cdn/) encodes original synthetic HLS media, exercises an NGINX origin and caching edge, and diagnoses bad manifests, segments and upstream errors. Its AWS Elemental and CloudFront design is an undeployed reference.

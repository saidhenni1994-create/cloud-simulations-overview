#!/bin/sh
# Scope the drill to the dedicated local cluster.
set -eu
context=kind-support-lab
kubectl --context "$context" rollout status deployment/support-lab --timeout=90s
kubectl --context "$context" set env deployment/support-lab SIMULATE_DEPENDENCY_FAILURE=1
if kubectl --context "$context" rollout status deployment/support-lab --timeout=20s; then
  printf '%s\n' 'The readiness gate accepted the faulty revision' >&2
  kubectl --context "$context" rollout undo deployment/support-lab
  exit 1
fi
kubectl --context "$context" rollout undo deployment/support-lab
kubectl --context "$context" rollout status deployment/support-lab --timeout=90s

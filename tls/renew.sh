#!/bin/bash
set +x
set -euo pipefail
umask 077
dir="$HOME/.local/share/samaracb/lego"
auth="$HOME/.config/samaracb/regru.json"
cert="$dir/certificates/wildcard"
export KUBECONFIG="$HOME/.kube/edge-runner.yaml"

# Keep the REG.API credentials out of kubectl and the cluster.
(
  REGRU_USERNAME=$(jq -er .username "$auth")
  REGRU_PASSWORD=$(jq -er .password "$auth")
  export REGRU_USERNAME REGRU_PASSWORD REGRU_PROPAGATION_TIMEOUT=1200 REGRU_POLLING_INTERVAL=15
  "$dir/lego" run --server letsencrypt --accept-tos --account-id samaracb \
    --path "$dir" --cert.name wildcard --domains '*.samaracb.ru' --dns regru
)

# Retry delivery even if the cluster was unreachable on the day of renewal.
kubectl --context=edge-runner -n samaracb-landing create secret tls samaracb-wildcard-tls \
  --cert="$cert.crt" --key="$cert.key" --dry-run=client -o yaml |
  kubectl --context=edge-runner -n samaracb-landing apply --server-side --field-manager=samaracb-tls -f -

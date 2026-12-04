#!/usr/bin/env bash

set -Eeuo pipefail

: "${KUBECONFIG:?KUBECONFIG must point to the coelhonexus kubeconfig}"

kubectl --kubeconfig "${KUBECONFIG}" wait \
  --for=condition=Established \
  crd/certificates.cert-manager.io \
  crd/issuers.cert-manager.io \
  crd/clickhouseclusters.clickhouse.com \
  crd/keeperclusters.clickhouse.com \
  --timeout=180s

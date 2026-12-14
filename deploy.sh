#!/usr/bin/env bash
set -euo pipefail

RELEASE_NAME="webapp"
NAMESPACE="kqw253"
CHART_PATH="./helm/webapp"

if ! command -v helm >/dev/null 2>&1; then
  echo "Error: helm is not installed."
  exit 1
fi

echo "Deploying/Upgrading Helm release '${RELEASE_NAME}' in namespace '${NAMESPACE}'..."
helm upgrade --install "${RELEASE_NAME}" "${CHART_PATH}" \
  --namespace "${NAMESPACE}" \
  --create-namespace

echo ""
echo "Helm release status:"
helm status "${RELEASE_NAME}" -n "${NAMESPACE}"

"""Capture scoped, timestamped snapshots of the disposable lab."""

import argparse
from datetime import datetime, timezone
import json
import os
import re
import subprocess
import sys
import time

from render_bootstrap import ARGO_NAMESPACE, NAMESPACE

APP = "recovery-demo"
PROBE = """
import json
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

result = {}
for path in ('/ready', '/checkout'):
    try:
        try:
            reply = urlopen('http://recovery-demo' + path, timeout=2)
        except HTTPError as error:
            reply = error
        with reply:
            result[path] = {'status': reply.status, 'body': json.load(reply)}
    except (OSError, URLError, ValueError):
        result[path] = {'status': None}
print(json.dumps(result))
"""


def run_kubectl(context, namespace, *args):
    return subprocess.run(
        ["kubectl", "--context", context, "--namespace", namespace, "--request-timeout=8s", *args],
        capture_output=True, text=True, timeout=12, check=True,
    ).stdout


def get(context, namespace, *args):
    return json.loads(run_kubectl(context, namespace, "get", *args, "-o", "json"))


def digest(image):
    match = re.search(r"sha256:[0-9a-f]{64}$", image or "")
    return match.group(0) if match else None


def ready(pod):
    return not pod["metadata"].get("deletionTimestamp") and any(
        c["type"] == "Ready" and c["status"] == "True"
        for c in pod.get("status", {}).get("conditions", [])
    )


def snapshot(context):
    timestamp = datetime.now(timezone.utc).isoformat()
    argo = get(context, ARGO_NAMESPACE, "applications.argoproj.io", APP).get("status", {})
    deployment = get(context, NAMESPACE, "deployment", APP)
    status = deployment.get("status", {})
    metadata = deployment["metadata"]
    template = deployment["spec"]["template"]
    pods = get(context, NAMESPACE, "pods", "-l", f"app={APP}")["items"]
    slices = get(context, NAMESPACE, "endpointslices", "-l", f"kubernetes.io/service-name={APP}")["items"]
    sync = argo.get("sync", {})
    operation = argo.get("operationState") or {}
    service = None
    candidate = next((pod for pod in pods if ready(pod)), None)
    if candidate:
        try:
            service = json.loads(run_kubectl(
                context, NAMESPACE, "exec", candidate["metadata"]["name"],
                "-c", "demo", "--", "python", "-c", PROBE,
            ))
        except (subprocess.SubprocessError, ValueError):
            service = {"error": "probe failed"}

    return {
        "timestamp_utc": timestamp,
        "argo": {
            "sync": sync.get("status"), "compared_revision": sync.get("revision"),
            "health": (argo.get("health") or {}).get("status"),
            "operation_phase": operation.get("phase"),
            "operation_revision": (operation.get("syncResult") or {}).get("revision"),
        },
        "deployment": {
            "generation": metadata.get("generation"), "observed_generation": status.get("observedGeneration"),
            "rollout_revision": metadata.get("annotations", {}).get("deployment.kubernetes.io/revision"),
            "desired_replicas": deployment["spec"].get("replicas"),
            "updated_replicas": status.get("updatedReplicas", 0),
            "available_replicas": status.get("availableReplicas", 0),
            "conditions": [
                {key: c.get(key) for key in ("type", "status", "reason")}
                for c in status.get("conditions", [])
            ],
            "template_digest": digest(template["spec"]["containers"][0]["image"]),
            "drift_marker": template["metadata"].get("annotations", {}).get("lab.example.org/drift-marker"),
        },
        "pods": [
            {
                "phase": pod.get("status", {}).get("phase"),
                "ready": ready(pod),
                "desired_digest": digest(pod["spec"]["containers"][0]["image"]),
                "runtime_digest": digest(next(
                    (container.get("imageID") for container in pod.get("status", {}).get("containerStatuses", [])
                     if container["name"] == "demo"), None,
                )),
            }
            for pod in pods
        ],
        "endpoint_readiness": [
            endpoint.get("conditions", {}).get("ready")
            for item in slices for endpoint in item.get("endpoints", [])
        ],
        "service": service,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--context", required=True, help="Explicit disposable lab context")
    parser.add_argument("--samples", type=int, default=1)
    parser.add_argument("--interval", type=float, default=2)
    args = parser.parse_args()
    if not re.fullmatch(r"eks-gitops-recovery-lab(?:-[a-z0-9]{1,10})?", args.context):
        parser.error("Context must be the disposable lab alias")
    if len(os.environ.get("KUBECONFIG", "").split(os.pathsep)) != 1 or not os.environ.get("KUBECONFIG"):
        parser.error("Set KUBECONFIG to the single, dedicated lab kubeconfig")
    if args.samples < 1 or args.interval < 0:
        parser.error("Samples must be positive and interval non-negative")
    failures = 0
    for index in range(args.samples):
        try:
            print(json.dumps(snapshot(args.context)), flush=True)
        except (OSError, subprocess.SubprocessError, ValueError):
            failures += 1
            print(json.dumps({
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "error": "snapshot failed",
            }), flush=True)
        if index + 1 < args.samples:
            time.sleep(args.interval)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

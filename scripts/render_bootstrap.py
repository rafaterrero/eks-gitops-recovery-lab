"""Render deployment-specific Argo CD objects to a private file or pipe."""

import json
import os
import re

NAMESPACE = "eks-gitops-lab"
ARGO_NAMESPACE = "argocd"


def render(repo_url, image_repository):
    if not re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+\.git", repo_url, re.ASCII):
        raise ValueError("Use a credential-free HTTPS GitHub repository URL ending in .git")
    if not re.fullmatch(
        r"[0-9]{12}\.dkr\.ecr\.[a-z0-9-]+\.amazonaws\.com/eks-gitops-recovery-lab(?:-[a-z0-9]{1,10})?",
        image_repository,
    ):
        raise ValueError("Use the disposable lab's private ECR repository URL")
    destination = {"server": "https://kubernetes.default.svc", "namespace": NAMESPACE}
    metadata = {"name": "recovery-demo", "namespace": ARGO_NAMESPACE}
    workload_kinds = [
        {"group": "apps", "kind": "Deployment"},
        {"group": "", "kind": "Service"},
    ]
    return {
        "apiVersion": "v1",
        "kind": "List",
        "items": [
            {"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": NAMESPACE}},
            {
                "apiVersion": "argoproj.io/v1alpha1",
                "kind": "AppProject",
                "metadata": metadata,
                "spec": {
                    "sourceRepos": [repo_url],
                    "destinations": [destination],
                    "clusterResourceWhitelist": [],
                    "namespaceResourceWhitelist": workload_kinds,
                },
            },
            {
                "apiVersion": "argoproj.io/v1alpha1",
                "kind": "Application",
                "metadata": metadata,
                "spec": {
                    "project": "recovery-demo",
                    "source": {
                        "repoURL": repo_url,
                        "targetRevision": "main",
                        "path": "gitops/workload",
                        "helm": {
                            "parameters": [
                                {"name": "imageRepository", "value": image_repository, "forceString": True}
                            ],
                        },
                    },
                    "destination": destination,
                    "syncPolicy": {"automated": {"enabled": True, "selfHeal": True, "prune": False}},
                },
            },
        ],
    }


if __name__ == "__main__":
    try:
        document = render(os.environ["LAB_GIT_REPO"], os.environ["LAB_IMAGE_REPOSITORY"])
    except (KeyError, ValueError) as error:
        raise SystemExit(str(error)) from None
    print(json.dumps(document, indent=2))

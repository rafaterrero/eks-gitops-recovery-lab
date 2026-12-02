# Validation runbook

## 1. Local preflight

From the repository root, with Python 3, Terraform 1.10 or later, Helm 4 and actionlint available:

```bash
python3 -m unittest discover -s tests -v
terraform -chdir=infra fmt -check -recursive
terraform -chdir=infra init -backend=false -input=false -lockfile=readonly
terraform -chdir=infra validate
actionlint .github/workflows/check.yml .github/workflows/publish.yml

demo_digest="sha256:$(printf '%064d' 1)"
helm lint gitops/workload \
  --set-string imageRepository=registry.example.org/recovery-demo \
  --set-string "imageDigest=$demo_digest"
helm template recovery-demo gitops/workload \
  --set-string imageRepository=registry.example.org/recovery-demo \
  --set-string "imageDigest=$demo_digest"
```

The example renders local YAML only. A missing or malformed digest fails the Helm schema. Initialization fetches the locked provider from HashiCorp. It needs no AWS credentials. With a local Docker Engine already available, build both variants using the commands in [the CI check](.github/workflows/check.yml). The application tests also exercise a real HTTP server bound to loopback.

## 2. Conditions for a future EKS run

Use a dedicated non-production AWS account, a time-boxed budget and a fresh lab GitHub repository audited before upload. This design assumes a GitHub source Argo CD can read anonymously after review. Use standard commercial AWS regions, two available zones, Docker-compatible GitHub-hosted CI, and AWS CLI v2, kubectl 1.36, jq, curl and Python 3 on the operator machine. Use Bash for the commands below.

The pinned starting points are AWS provider 6.28.0, EKS Kubernetes 1.36, Argo CD 3.6.4 and the Python base image digest in the Dockerfile. Confirm EKS standard support in the selected region and record the actual managed node AMI and tool versions. Plan for the EKS control plane, one t3.large and its disk, ECR storage, one NAT gateway, public IPv4 and network charges. The single NAT and single worker keep this experiment small and create single points of failure. [EKS versions](https://docs.aws.amazon.com/eks/latest/userguide/kubernetes-versions.html) · [EKS pricing](https://aws.amazon.com/eks/pricing/) · [ECR pricing](https://aws.amazon.com/ecr/pricing/) · [VPC pricing](https://aws.amazon.com/vpc/pricing/)

In GitHub, protect `main`, require review for GitOps promotions, and configure the `lab-publish` environment so only `main` may deploy to it. Require an environment reviewer where available. Confirm the repository's exact OIDC subject privately. The legacy form is `repo:OWNER/REPOSITORY:environment:lab-publish`. With immutable claims it is `repo:OWNER@OWNER_ID/REPOSITORY@REPO_ID:environment:lab-publish`. The AWS trust compares the whole subject and STS audience exactly. Keep any token or decoded claims out of logs. If a custom subject template is in place, review it and the input validation before proceeding. [GitHub OIDC subject formats](https://docs.github.com/en/actions/reference/security/oidc) · [AWS OIDC trust](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_create_for-idp_oidc.html)

## 3. Provision and bootstrap after authorization

1. Set a restrictive file creation mask with `umask 077`. Create `.local/` and `evidence/` at the repository root. Add the provisioning values in ignored `infra/lab.tfvars`. The inputs are `region`, `expected_account_id`, the operator's reachable IPv4 address as `operator_cidr` with /32, and `github_oidc_subject`. Set `manage_github_oidc_provider = true` only if a dedicated account has no existing GitHub OIDC provider. Leave it false to use the existing provider. Optionally select a unique `lab_name` suffix and pin `node_release_version`.
2. Initialize the locked provider, then run `terraform -chdir=infra plan -var-file=lab.tfvars -out=lab.tfplan`. Review the plan privately. It should create only the lab resources, scope public API access to the operator /32 and grant CI publishing permissions in the one lab ECR. Record the expected account, region and resources in the private inventory. Following approval, apply that saved plan with `terraform -chdir=infra apply lab.tfplan`. Keep the local state until teardown is verified.
3. Set the GitHub environment secrets `LAB_CI_ROLE_ARN` and `LAB_AWS_ACCOUNT_ID` through the environment configuration. Set environment variables `LAB_AWS_REGION` and `LAB_ECR_REPOSITORY`, using the lab name for the latter. Dispatch **Publish one lab image** twice from the same application source commit, once with `good` and once with `faulty`. Record Actions run IDs, source commit, tags and distinct digests. Retain both images in ECR until the end. Use reviewed Git changes for the subsequent promotions. [ECR push IAM permissions](https://docs.aws.amazon.com/AmazonECR/latest/userguide/image-push-iam.html)
4. On the Mac, set `AWS_REGION` to the lab region and use the same authorized provisioning identity for bootstrap. Keep the dedicated kubeconfig private. Check that the selected context is the lab before any Kubernetes write.

```bash
export KUBECONFIG="$PWD/.local/kubeconfig"
LAB_CONTEXT="$(terraform -chdir=infra output -raw cluster_name)"
aws eks update-kubeconfig --region "$AWS_REGION" --name "$LAB_CONTEXT" \
  --alias "$LAB_CONTEXT" --kubeconfig "$KUBECONFIG"
test "$(kubectl config current-context)" = "$LAB_CONTEXT" || exit 1
k() { kubectl --kubeconfig "$KUBECONFIG" --context "$LAB_CONTEXT" "$@"; }
k get nodes
```

5. Download and verify the Argo CD installer locally. Apply it in the new lab cluster. The Argo CD service stays internal. Keep the application namespace separate.

```bash
set -e -o pipefail
curl -fsSL \
  https://raw.githubusercontent.com/argoproj/argo-cd/79451a971995f2e3d61cb6dd222755f78c172afd/manifests/install.yaml \
  -o .local/argocd-install.yaml
printf '%s\n' 'e26d1a14dac27b38af2929a6936954da00f00d4b9721acae37d2fd1c59b2f88d  .local/argocd-install.yaml' | shasum -a 256 -c
k create namespace argocd
k -n argocd apply --server-side --force-conflicts -f .local/argocd-install.yaml
k wait --for=condition=Established --timeout=120s \
  crd/applications.argoproj.io crd/appprojects.argoproj.io
k -n argocd rollout status deployment/argocd-repo-server --timeout=300s
k -n argocd rollout status statefulset/argocd-application-controller --timeout=300s
```

6. In a promotion branch, run `python3 scripts/promote.py "$GOOD_DIGEST"` using the good digest from CI. Review the change to `gitops/workload/values.yaml` and merge to `main` after review. Record the commit that became the tip of `main`. Set `LAB_GIT_REPO` locally to the audited repository's HTTPS URL ending in `.git`, with no embedded credentials. Bootstrap the namespace, scoped AppProject and single-source Application.

```bash
LAB_IMAGE_REPOSITORY="$(terraform -chdir=infra output -raw registry_repository)" \
  LAB_GIT_REPO="$LAB_GIT_REPO" python3 scripts/render_bootstrap.py > .local/bootstrap.json
k apply --dry-run=server -f .local/bootstrap.json
k apply -f .local/bootstrap.json
```

Inspect the lab node image and Argo reconciliation configuration privately. Keep the default reconciliation settings unless recording a deliberate change. Record the repo tip before each trial and avoid unrelated changes to `main` during observation. The readiness progress deadline is 90 seconds from the controller's last progress. The client wait and the controller deadline are separate signals. [Argo CD install](https://argo-cd.readthedocs.io/en/stable/getting_started/) · [Automated sync and self-healing](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/) · [Deployment conditions](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/#deployment-status)

## 4. Experiments and acceptance criteria

Run from the root with the isolated kubeconfig. In each trial collect comparable snapshots. Capture Deployment watch events in a separate terminal for drift and live undo, since polling can miss transient states. Start the watch before changing anything and stop it with Ctrl+C as soon as the trial ends. Keep the raw watch private.

```bash
python3 scripts/observe.py --context "$LAB_CONTEXT" > evidence/baseline.jsonl
# In an observation terminal with the same k() wrapper and dedicated kubeconfig:
k -n eks-gitops-lab get deployment recovery-demo --watch --output-watch-events -o json \
  > evidence/live-undo-watch.json
# A separate bounded series is useful for Argo and Service observations:
python3 scripts/observe.py --context "$LAB_CONTEXT" --samples 80 --interval 2 \
  > evidence/live-undo-samples.jsonl
```

The observer emits UTC snapshots and probes the ClusterIP Service from a ready lab Pod. It records desired Pod and runtime image digests separately. If the runtime reports a different digest type, map it to the ECR manifest before making a claim. It records failure to obtain a sample and leaves the Service response empty when there is no ready lab Pod from which to probe. A watch records transitions in the Deployment object and supplies no independent HTTP evidence. Mark action times separately in UTC and retain the commit or rollout revision used for each action. An initial five-minute observation window per phase allows for polling and rollout progression under default settings. If a transition falls outside the window, record that and stop to diagnose.

| Trial | Action | Acceptance criteria |
| --- | --- | --- |
| Baseline | Wait for the reviewed good commit to sync. Capture a fresh snapshot after rollout convergence. | Expected Git revision is Synced. Desired digest and ready runtime map to the good image. `/ready` and `/checkout` succeed through the Service and the response identifies the intended build. |
| Live drift | Start the watch, then patch the declared Pod template annotation as shown below. Leave Git unchanged. | Live marker first differs, then returns to `declared`. Git revision is unchanged. Record the transient state if caught and verify the good release again before continuing. |
| Failed release | Promote the faulty digest with `scripts/promote.py` in a reviewed commit. Record the pre-fault Deployment revision after baseline convergence. | Argo CD applies the faulty Git state. The new image is pulled and starts, then stays unready. Observe controller conditions, the old ready replica and the Service response. Keep a stall and an outage as separate claims. `ImagePullBackOff` fails the experimental setup. |
| Live undo | With the faulty commit still at `main` and self-healing enabled, start the watch and undo to the explicit known-good Deployment revision. | Capture the undo and determine whether the good template appears and whether Argo reapplies the faulty one. Record the observed sequence even if the anticipated transient state is missed. Treat a successful undo command as action evidence only. |
| Git-first | Restore and verify baseline between the comparison arms. Promote the same faulty digest with a fresh reviewed commit and re-establish the same failure. Revert that promotion in Git through a review. | Recovery commit is Synced, the latest observed Deployment generation matches the desired generation, and its intended replica is updated and available. A ready Pod runs the good image, and Service checks identify the good build and synthetic checkout succeeds. |

```bash
# Live drift only, with the baseline healthy.
k -n eks-gitops-lab patch deployment recovery-demo --type=merge \
  -p '{"spec":{"template":{"metadata":{"annotations":{"lab.example.org/drift-marker":"operator-edit"}}}}}'

# Live undo only, after capturing the fully reconciled good revision before the fault
# and after observing the faulty rollout. Set GOOD_ROLLOUT_REVISION to that number.
k -n eks-gitops-lab rollout history deployment/recovery-demo
k -n eks-gitops-lab rollout undo deployment/recovery-demo --to-revision="$GOOD_ROLLOUT_REVISION"
```

For the Git-first step, start from current `main`, use `git revert "$FAULT_PROMOTION_COMMIT"` on a review branch, and verify that the diff restores only the known-good digest. If the promotion commit contains unrelated changes, restore only the digest in a reviewed commit. Verify the SHA that lands on `main` and the live Service. Log failed observations and timeouts with their actual reason. Use timings as individual trials and avoid converting them into production recovery claims.

## 5. Teardown

1. Stop the local observation terminals. Ensure the publish workflow is idle. Stop automated writes by deleting this lab Application, then delete its AppProject and workload namespace within the dedicated cluster. Confirm namespaces and Argo CD installation belong to this disposable cluster before removing them. No production cluster or SSH session is part of this procedure.
2. Run `terraform -chdir=infra plan -destroy -var-file=lab.tfvars -out=destroy.tfplan`. Review the plan against the private inventory. The lab ECR is configured for deletion with its synthetic images. If using a shared pre-existing OIDC provider, it must remain intact. Apply the reviewed plan with `terraform -chdir=infra apply destroy.tfplan`.
3. Verify with separate AWS inventory checks for EKS, ECR, IAM roles, VPC, NAT gateway, EC2 instances and disks, and Elastic IP. EKS-owned interfaces may take time to disappear. Record any surviving resource and resolve it against Terraform state before removing local credentials or state. Remove the lab's GitHub environment secrets and variables after the run. Remove the isolated kubeconfig and local bootstrap payload when no longer needed. Preserve only evidence needed for review under the agreed retention policy.

## 6. Privacy before any commit or upload

Keep real account IDs, role ARNs, OIDC claims, AWS endpoints, operator IPs, Kubernetes config and raw diagnostics in ignored local paths or the GitHub environment. Keep Git history clean from the first commit. Never attach raw runs, plans, credentials, Docker config, unredacted watch output, screenshots or a local directory archive to the public repository. Commit the provider lock file, source, manifests, and explicitly reviewed sanitized evidence only.

From the repository root, inventory the files and review the content. Once an audited Git repository exists, check the exact staged paths and scan its history before publishing:

```bash
gitleaks dir --redact --max-target-megabytes 2 .
git status --short --ignored
git diff --cached --name-only
git diff --cached
gitleaks git --staged --redact .
gitleaks git --log-opts="--all" --redact .
```

Review workflow logs, summaries, metadata, Git author identity and sanitized snapshots manually. Share only synthetic payloads and allowed observations, such as approved public commit and image digests, Kubernetes condition names and relative timing. The observer limits collected fields, but evidence still requires review. If a secret ever enters Git, revoke it and remove it from all refs before sharing.

### Scope

The workload is stateless and has no migrations, production traffic, external load balancer or third-party side effects. One replica and one worker cannot demonstrate high availability. This protocol measures reconciliation behavior for one Argo CD Application, one source, a fixed rollout strategy and a synthetic readiness failure.

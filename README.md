# EKS GitOps recovery lab

This lab follows the [original Kubernetes readiness experiment](https://dev.to/rafaterrero/kubernetes-deployment-success-is-not-production-readiness-cl9). What happens when you undo a live Deployment while Argo CD still reads a Git commit declaring the faulty image?

**Observed in kind.** Kubernetes acknowledged the undo. The next Deployment read showed the faulty image again, and Argo CD reported a successful automatic operation at the same commit. Reverting the release in Git gave Argo CD a new target. The good rollout then completed. A request to checkout returned HTTP 200 from the good Pod both during the stalled rollout and after recovery.

- [Verified results](docs/kind-results.md) — the observed commits, readiness states and limits of the evidence.
- [Repeat the kind experiment](kind/README.md) — use a disposable local cluster and a local Git repository.
- [EKS runbook](RUNBOOK.md) — Terraform, ECR, GitHub Actions OIDC and recovery on EKS await a live cloud test.

| Path | Purpose |
| --- | --- |
| `infra/` | Terraform for EKS, a private worker, ECR and a scoped GitHub OIDC publishing role |
| `app/`, `Dockerfile` | Synthetic HTTP application and independently built good and faulty image variants |
| `.github/workflows/` | Unprivileged tests and a separate, manually dispatched ECR publisher |
| `gitops/workload/` | Helm chart and the digest selected by the reviewed GitOps commit |
| `scripts/` | Git digest promotion, Argo CD object rendering and evidence collection |
| [RUNBOOK.md](RUNBOOK.md) | Local checks, future EKS procedure, acceptance criteria, teardown and privacy review |

The app reports its build source and variant. Both variants keep liveness and the synthetic checkout handler operational. The faulty variant always fails readiness, so Kubernetes should keep it out of normal Service traffic. There is one namespace, one Argo CD Application, and one Git source. The proposed EKS workflow publishes images to ECR and supplies the private image repository to Argo CD through bootstrap configuration. A reviewed Git commit selects the digest.

All demo data is synthetic. Keep AWS account information, private registry addresses, tokens, Terraform state and plans, kubeconfig files, and raw evidence outside tracked files. Use the private workspace and review in the runbook before any future upload.

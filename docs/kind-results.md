# Recovery observed in kind

One local run on 2026-12-02 used Kubernetes 1.37.0, Argo CD 3.6.4, one desired replica, automated sync and self-healing. The two images differed in readiness behavior. The earlier Pod continued to serve the synthetic checkout while the new Pod failed readiness. The SHAs below identify the disposable manifest history used by the experiment. A fresh reproduction creates different SHAs.

| Checkpoint | Git main | Observation |
| --- | --- | --- |
| Baseline | `79e8465` | Kubernetes revision 1 completed. Checkout through the Service returned HTTP 200 from `good`. |
| Faulty promotion | `6997381` | The rollout stalled. Both Pods were running. The good endpoint was ready, the faulty endpoint was unready. A sampled checkout returned 200 from `good`. |
| Live undo to revision 1 | `6997381` | The operator saw `rolled back`, then read the faulty image again. Argo CD reported an automatic, successful operation with the Deployment `configured` at this SHA. There was no continuous capture of the intermediate template. |
| Git revert | `695f30e` | After verifying that the served branch had advanced, Argo CD synced the revert automatically. The Deployment completed with one updated, available good replica. The only ready endpoint was good. Checkout returned HTTP 200, `accepted=true`, `variant=good`. |

Two consecutive readings showed `Synced / Degraded / 6997381` at 21:21:49 UTC and `Synced / Healthy / 695f30e` at 21:21:53 UTC. The interval between samples does not measure recovery latency. Individual requests do not establish continuous availability.

The local Git server was the source for Argo CD. No hosted CI, ECR push, cloud identity exchange or EKS reconciliation was established by this run. The separate annotation-drift trial remains pending.

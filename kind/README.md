# Repeat the undo and Git revert in kind

Run the blocks in order in one Bash shell from the repository root. Read each checkpoint before continuing. You need Docker on this machine, kind, kubectl, Helm 4, Git, curl, shasum and Python 3. Docker builds and the Argo CD installer require access to their public upstreams. On Docker Desktop allow the temporary directory to be mounted. The only repository visible to the cluster is a new, synthetic bare repository.

This version mounts the local bare repository read-only into a Git Smart HTTP fixture. The recorded experiment copied Git objects into an in-cluster fixture. Both arrangements let Argo CD read the branch actually served by Git. The mount-based instructions have not yet been rerun end to end.

## 1. Prepare the branch and two image tags

```bash
set -euo pipefail
umask 022
lab_dir=$(mktemp -d)
lab_dir=$(cd "$lab_dir" && pwd -P)
name="recovery-$(date +%s)-$$"
export KUBECONFIG="$lab_dir/kubeconfig"
repo="$lab_dir/manifests"
bare="$lab_dir/demo.git"
git init -q -b main "$repo"
git init -q --bare -b main "$bare"
git -C "$repo" config user.name "Kind Lab"
git -C "$repo" config user.email "lab@example.invalid"
git -C "$repo" config commit.gpgsign false
git -C "$repo" config core.hooksPath /dev/null
git -C "$repo" remote add origin "$bare"
digest="sha256:$(printf '%064d' 1)"
helm template recovery-demo gitops/workload \
  --set-string imageRepository=registry.example.org/recovery-demo \
  --set-string "imageDigest=$digest" > "$lab_dir/base.yaml"

render_release() {
  sed "s|registry.example.org/recovery-demo@$digest|$name:$1|" \
    "$lab_dir/base.yaml" > "$repo/recovery-demo.yaml"
  grep -Fq "image: \"$name:$1\"" "$repo/recovery-demo.yaml"
}
for variant in good faulty; do
  docker build --build-arg "RELEASE_VARIANT=$variant" --build-arg RELEASE_SOURCE=kind-lab \
    -t "$name:$variant" .
done
docker build -t "$name:git" kind/git-http
render_release good
git -C "$repo" add recovery-demo.yaml
git -C "$repo" commit -qm 'Deploy good'
git -C "$repo" push origin main
```

## 2. Start a dedicated cluster and its Git reader

```bash
cat > "$lab_dir/cluster.yaml" <<YAML
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
nodes:
  - role: control-plane
    extraMounts:
      - hostPath: "$bare"
        containerPath: /lab/demo.git
        readOnly: true
YAML
kind create cluster --name "$name" --config "$lab_dir/cluster.yaml" \
  --image kindest/node:v1.37.0 --kubeconfig "$KUBECONFIG" --wait 120s
k() { kubectl --kubeconfig "$KUBECONFIG" --context "kind-$name" "$@"; }
kind load docker-image "$name:good" "$name:faulty" "$name:git" --name "$name"
sed "s|recovery-git-http:local|$name:git|" kind/git-service.yaml | k apply -f -
k rollout status deployment/lab-git --timeout=120s
tip() { git -C "$repo" rev-parse HEAD; }
served() {
  k exec deploy/lab-git -- git ls-remote \
    http://lab-git.default.svc.cluster.local:8080/demo.git refs/heads/main | cut -f1
}
test "$(served)" = "$(tip)"
```

Install the pinned Argo CD manifest in the new cluster. The Redis image mirror matches the local experiment.

```bash
curl -fsSL https://raw.githubusercontent.com/argoproj/argo-cd/79451a971995f2e3d61cb6dd222755f78c172afd/manifests/install.yaml \
  -o "$lab_dir/install.yaml"
(cd "$lab_dir" && echo 'e26d1a14dac27b38af2929a6936954da00f00d4b9721acae37d2fd1c59b2f88d  install.yaml' | shasum -a 256 -c)
k create namespace argocd
sed 's|public.ecr.aws/docker/library/redis:|docker.io/library/redis:|g' "$lab_dir/install.yaml" | \
  k -n argocd apply --server-side -f -
k wait --for=condition=Established --timeout=120s crd/applications.argoproj.io
k -n argocd rollout status deployment/argocd-repo-server --timeout=300s
k -n argocd rollout status statefulset/argocd-application-controller --timeout=300s
k apply -f kind/application.yaml
sync_tip() {
  k -n argocd wait --timeout=300s \
    --for="jsonpath={.status.sync.revision}=$(tip)" application/recovery-demo
  k -n argocd wait --timeout=180s \
    --for=jsonpath='{.status.sync.status}'=Synced application/recovery-demo
}
checkout() {
  k exec deploy/lab-git -- python -c \
    'from urllib.request import urlopen; r=urlopen("http://recovery-demo/checkout",timeout=5); print(r.status,r.read().decode())'
}
sync_tip
k rollout status deployment/recovery-demo --timeout=120s
good_revision=$(k get deploy recovery-demo -o jsonpath='{.metadata.annotations.deployment\.kubernetes\.io/revision}')
checkout
```

Record the revision and the response variant. This is the baseline.

## 3. Introduce the readiness failure

```bash
render_release faulty
git -C "$repo" diff
git -C "$repo" commit -qam 'Deploy faulty'
faulty_commit=$(tip)
git -C "$repo" push origin main
test "$(served)" = "$faulty_commit"
sync_tip
k wait --timeout=180s --for=jsonpath='{.status.conditions[?(@.type=="Progressing")].reason}'=ProgressDeadlineExceeded deploy/recovery-demo
k get pods -l app=recovery-demo
k get endpointslice -l kubernetes.io/service-name=recovery-demo \
  -o jsonpath='{range .items[*].endpoints[*]}{.targetRef.name}{" ready="}{.conditions.ready}{"\n"}{end}'
checkout
```

Match the endpoint names to the Pods. Record the serving variant even if checkout returns 200.

## 4. Undo while Git stays fixed

```bash
k get deploy recovery-demo --watch -o custom-columns='GEN:.metadata.generation,IMAGE:.spec.template.spec.containers[0].image' \
  > "$lab_dir/template-watch.txt" &
watch_pid=$!
for attempt in {1..50}; do
  grep -Fq "$name:faulty" "$lab_dir/template-watch.txt" && break
  sleep 0.2
done
grep -Fq "$name:faulty" "$lab_dir/template-watch.txt"
k rollout undo deployment/recovery-demo --to-revision="$good_revision"
k get deploy recovery-demo -o jsonpath='{.spec.template.spec.containers[0].image}{"\n"}'
k -n argocd get application recovery-demo -o jsonpath='{.status.operationState.startedAt}{" "}{.status.operationState.operation.initiatedBy.automated}{" "}{.status.operationState.phase}{" "}{.status.operationState.syncResult.revision}{"\n"}{range .status.operationState.syncResult.resources[*]}{.kind}{" "}{.name}{" "}{.message}{"\n"}{end}'
cat "$lab_dir/template-watch.txt"
```

Repeat the last two reads while leaving Git unchanged. Check the operation start time and resource result so an earlier successful sync is not mistaken for a new one. Record any transient template the watch actually captured. Continue once the faulty template has returned, or record that the trial did not reproduce it.

## 5. Revert in Git and verify through the Service

```bash
git -C "$repo" revert --no-edit "$faulty_commit"
git -C "$repo" push origin main
test "$(served)" = "$(tip)"
sync_tip
k rollout status deployment/recovery-demo --timeout=180s
k -n argocd get application recovery-demo -o jsonpath='{.status.sync.revision}{" "}{.status.health.status}{"\n"}'
k get deploy recovery-demo -o jsonpath='{.spec.template.spec.containers[0].image}{" "}{.status.availableReplicas}{" available\n"}'
k get endpointslice -l kubernetes.io/service-name=recovery-demo \
  -o jsonpath='{range .items[*].endpoints[*]}{.targetRef.name}{" ready="}{.conditions.ready}{"\n"}{end}'
checkout
```

Compare the served Git ref, synced SHA, rolled-out image, ready endpoints and the version that answered.

## 6. End the local run

```bash
if [ -n "${watch_pid:-}" ]; then
  kill "$watch_pid" 2>/dev/null || true
  wait "$watch_pid" 2>/dev/null || true
fi
kind delete cluster --name "$name" --kubeconfig "$KUBECONFIG"
docker image rm "$name:good" "$name:faulty" "$name:git"
printf 'Private temporary files for this run: %s\n' "$lab_dir"
```

The unique cluster contains the application, the Git HTTP server and Argo CD. Remove the reported temporary directory after reviewing your observations. It includes the isolated kubeconfig and synthetic Git history.

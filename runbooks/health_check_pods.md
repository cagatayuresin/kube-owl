# Kubernetes Pod Stability/Health Check

This document describes the baseline checks used to determine whether the
different components and microservices (pods) in a Kubernetes cluster are
running stably.

## 1. CrashLoop or Container Creation Failures

Find the pods across all namespaces that are not running or are stuck in a
restart loop.

```bash
kubectl get pods --all-namespaces | grep -v 'Running\|Completed'
```

**Expected state:** there should be no pods permanently stuck in `Pending`,
`CrashLoopBackOff`, `ErrImagePull`, or `ImagePullBackOff`. Short-lived pending
states can be normal.

## 2. Pods That Restarted Excessively Recently

Even when pods look "Running", they may be restarting in the background due to
OOMKilled (out of memory) or panics.

```bash
kubectl get pods --all-namespaces -o jsonpath="{range .items[*]}{.metadata.namespace}{'\t'}{.metadata.name}{'\t'}{.status.containerStatuses[*].restartCount}{'\n'}{end}" | awk '$3 > 2'
```

**Action:** if the restart count has grown a lot in the last few hours,
investigate why the application is crashing (logs and OOM state). Look for
"OOMKilled" under "Last State" in `kubectl describe pod <pod-name> -n <ns>`.

## 3. Resource Consumption

Check for pods that are close to their limits, or that affect other services
because they are configured without limits.

```bash
kubectl top pods --all-namespaces
```

**Action:** identify the biggest consumer in each namespace and verify against
the application's monitoring dashboards (Prometheus etc.) that it is on its
normal consumption curve.

## 4. Critical Container Log Anomalies

Scan the tail logs of randomly sampled critical services for anomalies.

```bash
kubectl logs -l app=<critical-service-name> -n <namespace> --tail=50
```

**Action:** check for continuously printed `Error`, `Exception`, or `Timeout`
log lines.

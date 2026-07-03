# Service Unreachable Diagnosis Guide

## Symptoms

- An application cannot reach another service
- `curl http://<service-name>:<port>` returns a connection error
- DNS resolution fails: `nslookup <service>` does not respond
- Requests through the Ingress return 502/503 errors

## Layered Diagnosis Approach

Diagnose network problems layer by layer, bottom up:
**Pod -> Service -> Endpoint -> DNS -> Ingress**

---

## 1. Check Pod Health

```bash
kubectl get pods -n <namespace> -l app=<label>
kubectl logs <pod-name> -n <namespace>
```

If the pods are not Running, fix the pod problem first.

---

## 2. Check the Service and Endpoints

```bash
kubectl get svc -n <namespace>
kubectl describe svc <service-name> -n <namespace>
kubectl get endpoints <service-name> -n <namespace>
```

**Critical check:** if the `Endpoints` field is empty (`<none>`), the labels do
not match between the pods and the service.

**Diagnosis:**

```bash
# Show the service's selector
kubectl get svc <service-name> -o jsonpath='{.spec.selector}'

# Show the pods' labels
kubectl get pods -n <namespace> --show-labels
```

**Fix:** the Service `selector` must match the Pod `labels`.

```yaml
# Service
spec:
  selector:
    app: my-app          # <- this

# Pod template
metadata:
  labels:
    app: my-app          # <- must match this
```

---

## 3. Check DNS Resolution

Test whether DNS is the problem:

```bash
# Start a throwaway debug pod
kubectl run debug-pod --image=busybox --rm -it --restart=Never -- sh

# DNS tests inside the pod
nslookup <service-name>.<namespace>.svc.cluster.local
nslookup kubernetes.default.svc.cluster.local
```

**CoreDNS check:**

```bash
kubectl get pods -n kube-system | grep coredns
kubectl logs -n kube-system -l k8s-app=kube-dns
```

If the CoreDNS pods are not running, DNS resolution cannot work.

---

## 4. Check NetworkPolicies

A NetworkPolicy may be blocking pod-to-pod traffic.

```bash
kubectl get networkpolicies -n <namespace>
kubectl describe networkpolicy <policy-name> -n <namespace>
```

**Common mistake:** an overly restrictive policy in the namespace blocks all
incoming traffic.

**Test:** temporarily remove the NetworkPolicy to test (in staging).

---

## 5. Check the Ingress

```bash
kubectl get ingress -n <namespace>
kubectl describe ingress <ingress-name> -n <namespace>
```

**502 Bad Gateway:** the backend pods are unreachable.
**503 Service Unavailable:** no upstream (empty endpoints).
**504 Gateway Timeout:** the pod does not respond.

```bash
# Check the ingress controller pods
kubectl get pods -n ingress-nginx
kubectl logs -n ingress-nginx -l app.kubernetes.io/name=ingress-nginx
```

---

## Port and Protocol Mismatch

```bash
# Check the Service port -> targetPort mapping
kubectl get svc <service-name> -o yaml | grep -A10 ports
```

```yaml
ports:
  - port: 80           # Service port (external)
    targetPort: 8080   # Port the pod listens on <- the pod must listen here
    protocol: TCP
```

---

## Quick Check Command Set

```bash
# 1. Service and endpoint state
kubectl get svc,endpoints -n <namespace>

# 2. Ingress state
kubectl get ingress -A

# 3. NetworkPolicy presence
kubectl get networkpolicies -A

# 4. CoreDNS health
kubectl get pods -n kube-system | grep dns

# 5. Compare pod labels against the service selector
kubectl get pods -n <namespace> --show-labels
kubectl get svc <svc> -o jsonpath='{.spec.selector}'
```

---

## Failure Scenario Summary

| Error | Likely Cause | Check |
|------|------------|---------|
| Endpoints: `<none>` | No label match | `svc selector` vs `pod labels` |
| DNS resolution fails | CoreDNS not running | `kubectl get pods -n kube-system` |
| 502 Bad Gateway | Backend pod unreachable | `kubectl get pods`, check ports |
| 503 Service Unavailable | No endpoints | `kubectl get endpoints` |
| Connection refused | NetworkPolicy | `kubectl get networkpolicies` |

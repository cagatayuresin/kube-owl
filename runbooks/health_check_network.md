# Kubernetes Network and Communication Health Check

This document is for checking the health of the network configuration, service
routes (Services), and externally exposed entry points (Ingress/NodePort) in a
Kubernetes cluster.

## 1. Endpoint Connection Completeness

A Kubernetes service must have running pods behind it to serve requests. If the
pods are not ready, the "Endpoints" list may be empty, which causes downtime or
HTTP 502/503 errors.

```bash
kubectl get endpoints --all-namespaces
```

**Expected state:** the services you deployed (in `default` and your other
application namespaces) should list pod IPs and ports in the `ENDPOINTS`
column. If it is `<none>`, the label match may be broken.

## 2. CoreDNS and Service Name Resolution

For pods to talk to each other by service name, the DNS service must be healthy.

```bash
kubectl get pods -n kube-system -l k8s-app=kube-dns
```

**Action:** verify that all coredns pods are "Running" and not restarting.
Check their logs with `kubectl logs -n kube-system -l k8s-app=kube-dns --tail=20`
for errors.

## 3. Ingress Controller State

Check the health of the Ingress Controller (Nginx, Traefik, etc.) that exposes
the application to the outside world.

```bash
kubectl get ingress --all-namespaces
```

**Expected state:** every valid ingress object should have a valid IP address
or hostname assigned by the load balancer in its ADDRESS column.

## 4. General Connectivity Error Events

Surface the network-related errors reported by the kubelet and the ingress
controller.

```bash
kubectl get events --all-namespaces | grep -i 'network\|ingress\|service'
```

**Action:** if there are recent Warning or Failed events, inspect the specific
service involved.

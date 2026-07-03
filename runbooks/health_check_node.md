# Kubernetes Node Health Check

This document contains the standard procedures for verifying the overall
health, resource usage, and stability of the nodes in a Kubernetes cluster.

## 1. Node Status Check

All nodes are expected to be `Ready`. A `NotReady` node may indicate a network
outage or a crashed kubelet.

```bash
kubectl get nodes -o wide
```

**Expected state:** the STATUS column must be "Ready" for every node.

## 2. Disk Pressure and Memory Pressure

The kubelet raises "pressure" conditions when node resources hit critical levels.

```bash
kubectl describe nodes | grep -i -E "Name:|DiskPressure|MemoryPressure|PIDPressure"
```

**Action:** if any pressure condition is "True", inspect the high-consumption
pods on that node (`kubectl top pods --all-namespaces`).

## 3. Overall Resource Utilization

Check CPU and memory consumption per node.

```bash
kubectl top nodes
```

**Expected state:** average CPU and memory utilization below 80% indicates a
healthy system. If 90%+ usage persists, verify that the autoscaling mechanism
(Cluster Autoscaler) is kicking in.

## 4. Events and Errors

Check for unusual node-level events in the recent past.

```bash
kubectl get events --sort-by='.metadata.creationTimestamp' | grep Node
```

**Action:** look for kubelet crashes, image pull failures, or volume
attach/detach errors.

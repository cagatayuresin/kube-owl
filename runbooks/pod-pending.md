# Pod Pending Diagnosis Guide

## Symptoms

The pod stays in the `Pending` state for a long time and never runs.
`kubectl get pods` shows STATUS: Pending.

## Possible Causes

### 1. Insufficient Resources (CPU/Memory)

The most common cause. The cluster does not have as much CPU or memory as the pod requests.

**Diagnosis:**

```bash
kubectl describe pod <pod-name> -n <namespace>
```

The Events section shows a message like:

```
Warning  FailedScheduling  0/3 nodes are available: 3 Insufficient cpu.
```

**Fix:**

- Lower the pod's `resources.requests`
- Add new nodes to the cluster
- Check which nodes have free capacity: `kubectl top nodes`

### 2. Taint / Toleration Mismatch

If nodes carry taints, the pod cannot be scheduled onto them.

**Diagnosis:**

```bash
kubectl describe node <node-name> | grep Taint
kubectl describe pod <pod-name> | grep -A5 Tolerations
```

**Fix:**

- Add a matching toleration to the pod spec:

```yaml
tolerations:
  - key: "key1"
    operator: "Equal"
    value: "value1"
    effect: "NoSchedule"
```

### 3. NodeSelector / Affinity Constraint

The pod wants a node with a specific label, but no such node exists.

**Diagnosis:**

```bash
kubectl describe pod <pod-name> | grep -A10 "Node-Selectors"
kubectl get nodes --show-labels
```

**Fix:**

- Review the `nodeSelector` or `affinity` rules
- Add the required label to the nodes (cluster admin): `kubectl label node <node> key=value`

### 4. PersistentVolumeClaim (PVC) Not Binding

The pod waits for a PVC that is not yet Bound.

**Diagnosis:**

```bash
kubectl get pvc -n <namespace>
kubectl describe pvc <pvc-name>
```

If the PVC is `Pending`, the StorageClass may be the problem.

**Fix:**

- Check the StorageClass: `kubectl get storageclass`
- Make sure the PVC references the correct StorageClass

### 5. Resource Quota Exceeded

The namespace quota is exhausted; new pods cannot be added.

**Diagnosis:**

```bash
kubectl describe resourcequota -n <namespace>
```

**Fix:**

- Clean up unused pods/deployments
- Raise the namespace quota (cluster admin)

## Diagnosis Flow

```
kubectl describe pod <pod-name>
       |
Inspect the Events section
       |
+---------------------------------------------------------------+
| "Insufficient cpu/memory"  -> resource shortage               |
| "didn't match node selectors" -> NodeSelector problem         |
| "had taints that the pod didn't tolerate" -> taint            |
| "pod has unbound immediate PersistentVolumeClaims" -> PVC     |
| "exceeded quota" -> ResourceQuota                             |
+---------------------------------------------------------------+
```

## Quick Check Commands

```bash
# Pending pods across all namespaces
kubectl get pods -A --field-selector=status.phase=Pending

# Node resource capacity
kubectl describe nodes | grep -A5 "Allocated resources"

# Namespace resource quota
kubectl get resourcequota -A

# PVC status
kubectl get pvc -A
```

# Node NotReady Troubleshooting Runbook

## Symptoms

- Node status: NotReady
- Pods on the node are not running or are being evicted
- New pods cannot be scheduled onto the node
- `kubectl get nodes` shows STATUS = NotReady
- Cluster capacity is reduced

## Possible Causes

1. **kubelet not running:** the kubelet service on the node has stopped
2. **Network plugin problem:** the CNI (Calico, Flannel, Cilium) is not working
3. **Disk pressure:** the node's disk is full
4. **Memory pressure:** the node is out of memory
5. **PID pressure:** too many processes on the node
6. **PLEG problem:** the Pod Lifecycle Event Generator is unhealthy
7. **Container runtime:** Docker/containerd is failing
8. **Network connectivity:** the node lost contact with the API server

## Diagnosis Steps

### Step 1: Check the Node States

Command: `kubectl get nodes`

Check: find the nodes with NotReady in the STATUS column

### Step 2: Inspect the Node Details

Command: `kubectl describe node <node-name>`

Check:

- The Conditions section:
  - Ready: True/False
  - MemoryPressure: True/False
  - DiskPressure: True/False
  - PIDPressure: True/False
  - NetworkUnavailable: True/False
- The Reason and Message fields (error descriptions)
- LastHeartbeatTime (when was the last heartbeat?)
- Taints (has a NotReady taint been added?)

### Step 3: Node Resource Usage

Command: `kubectl top nodes`

Check: CPU and memory utilization

### Step 4: Check the Pods on the Node

Command: `kubectl get pods --all-namespaces --field-selector spec.nodeName=<node-name>`

Check: are there pods in Evicted or Terminating state?

### Step 5: Check the Events

Command: `kubectl get events --sort-by=.lastTimestamp`

Check: NodeNotReady, NodeStatusUnknown, FailedNodeCondition events

## Fixes

### For kubelet Problems

- SSH into the node
- Check the kubelet status: `systemctl status kubelet`
- Inspect the kubelet logs: `journalctl -u kubelet -f --lines=50`
- Restart the kubelet: `systemctl restart kubelet`
- Check the kubelet configuration: `/var/lib/kubelet/config.yaml`

### For Network Plugin (CNI) Problems

- Check the CNI pods: `kubectl get pods -n kube-system | grep calico` (or flannel/cilium)
- Check the CNI logs
- Check the CNI configuration files: `/etc/cni/net.d/`
- Check the CNI binaries: `/opt/cni/bin/`
- Last resort: reinstall the CNI plugin

### For Container Runtime Problems

- Docker: `systemctl status docker` and `docker info`
- containerd: `systemctl status containerd` and `crictl info`
- Restart the runtime: `systemctl restart containerd`

### For Disk Pressure (detailed fix in the disk-pressure runbook)

- Check disk usage: `df -h`
- Prune unused container images: `crictl rmi --prune`
- Clean up old logs
- Delete evicted pods

### For Memory Pressure

- Check memory usage: `free -h`
- Find the processes using the most memory: `top -o %MEM`
- Move pods to other nodes (drain)
- Add more RAM to the node

### For PLEG Problems

- PLEG tracks pod lifecycle events
- It can slow down when there are many pods
- Restart the container runtime
- Reduce the number of pods on the node

### If the Node Is Unreachable

- Check the network connectivity
- Check the firewall rules (port 6443 for the API server)
- Check the node's physical state (via the cloud provider console)
- Check the instance state at the IaaS provider

## Emergency Procedure

1. Move the affected workloads to other nodes:
   - `kubectl drain <node-name> --ignore-daemonsets --delete-emptydir-data`
2. If the node cannot be repaired, remove it from the cluster:
   - `kubectl delete node <node-name>`
3. Add a new node (via the cloud provider or kubeadm join)

## Related Commands

- `kubectl get nodes` — list node states
- `kubectl describe node <node-name>` — node details
- `kubectl top nodes` — node resource usage
- `kubectl get pods --all-namespaces -o wide` — all pods with their nodes
- `kubectl get events --sort-by=.lastTimestamp` — recent events

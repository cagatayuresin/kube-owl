# Disk Pressure Troubleshooting Runbook

## Symptoms

- Node condition: DiskPressure = True
- Pods are being evicted from the node
- New pods cannot be scheduled
- "Eviction threshold met" events
- kubelet logs "attempting to reclaim ephemeral-storage"
- Image pulls may start failing

## What Is Disk Pressure?

The kubelet continuously monitors disk usage on the node. When usage crosses
certain thresholds, the DiskPressure condition becomes active and the kubelet
starts evicting low-priority pods to reclaim disk space.

Default eviction thresholds:

- nodefs.available < 15% (soft eviction)
- nodefs.available < 10% (hard eviction)
- imagefs.available < 15%

## Diagnosis Steps

### Step 1: Check the Node State

Command: `kubectl get nodes`

Check: the node state (there may be a DiskPressure taint)

### Step 2: Inspect the Node Details

Command: `kubectl describe node <node-name>`

Check:

- Conditions -> DiskPressure: True/False
- Allocatable -> ephemeral-storage value
- FreeDiskSpaceFailed, EvictionThreshold, Evicted messages in the Events section

### Step 3: Node Resource Usage

Command: `kubectl top nodes`
On the node over SSH: `df -h`

Check: disk utilization, the /var/lib/kubelet and /var/lib/containerd directories

### Step 4: Check the Evicted Pods

Command: `kubectl get pods --all-namespaces --field-selector status.phase=Failed`
Command: `kubectl get pods --all-namespaces | grep Evicted`

Check: are there pods in Evicted state?

### Step 5: Analyze Disk Consumption on the Node

SSH into the node:

- `du -sh /var/lib/kubelet/*` — space used by the kubelet
- `du -sh /var/lib/containerd/*` — container runtime storage
- `du -sh /var/log/*` — log files
- `df -h` — overall disk usage

## Fixes

### Urgent: Reclaim Disk Space

1. **Delete evicted pods:**

   ```
   kubectl get pods --all-namespaces --field-selector status.phase=Failed -o json | \
     kubectl delete -f -
   ```

2. **Prune unused container images:**
   On the node: `crictl rmi --prune`
   or with Docker: `docker system prune -af`

3. **Clean up old container logs:**
   On the node: `find /var/log/containers -name "*.log" -mtime +7 -delete`
   Caution: do not delete the logs of running containers!

4. **Remove temporary files:**
   On the node: `rm -rf /tmp/large-files`

### Medium Term: Configure Log Rotation

1. Configure container runtime log rotation:

   ```
   # /etc/containerd/config.toml
   [plugins."io.containerd.grpc.v1.cri"]
     max_container_log_line_size = 16384
   ```

2. kubelet log rotation settings:

   ```
   # kubelet config
   containerLogMaxSize: "10Mi"
   containerLogMaxFiles: 5
   ```

3. Configure logrotate for system logs

### Long Term: Permanent Fixes

#### Grow the Disk

- Resize the disk at the cloud provider (EBS, Persistent Disk, Managed Disk)
- Attach and mount an additional disk
- Recreate the node pool with larger disks

#### Use PersistentVolumes

- Move application data onto PV/PVCs
- Use PersistentVolumes instead of EmptyDir
- Configure the storage classes correctly

#### Image Management

- Avoid unnecessarily large images
- Shrink images with multi-stage builds
- Set the image pull policy to IfNotPresent
- Configure regular image garbage collection:

  ```
  # kubelet config
  imageGCHighThresholdPercent: 85
  imageGCLowThresholdPercent: 80
  ```

#### Monitoring and Alerting

- Monitor disk usage with Prometheus
- Alert BEFORE DiskPressure hits (at a 70-80% threshold)
- Track disk trends in Grafana dashboards

## Pod Eviction Order

Under DiskPressure the kubelet evicts pods in this order:

1. BestEffort pods (no resource requests/limits)
2. Burstable pods (partial requests/limits)
3. Guaranteed pods (request = limit) are evicted last

**Tip:** put critical pods in the Guaranteed QoS class so they are evicted last
under DiskPressure.

## Related Commands

- `kubectl get nodes` — list node states
- `kubectl describe node <node-name>` — node details (conditions)
- `kubectl top nodes` — node resource usage
- `kubectl get pods --all-namespaces --field-selector status.phase=Failed` — failed pods
- `kubectl get events --sort-by=.lastTimestamp` — recent events

# OOMKilled (Out of Memory) Troubleshooting Runbook

## Symptoms

- Pod status: CrashLoopBackOff or Terminated
- Last State Reason: OOMKilled
- Exit Code: 137
- "Memory cgroup out of memory" messages in the kernel logs
- Container memory usage is very close to the limit
- The pod restart count keeps increasing

## What Is OOMKilled?

Kubernetes uses Linux cgroups to prevent containers from exceeding their memory
limit. When a container crosses that limit, the Linux kernel OOM Killer (Out of
Memory Killer) steps in and kills the main process in the container. This state
is reported as OOMKilled.

## Diagnosis Steps

### Step 1: Confirm OOMKilled

Command: `kubectl describe pod <pod-name> -n <namespace>`

Check:

- Last State -> Reason: OOMKilled
- Exit Code: 137
- Containers -> Resources -> Limits -> memory value

### Step 2: Current Memory Usage

Command: `kubectl top pod <pod-name> -n <namespace>`

Check: compare the MEMORY column against the limit

### Step 3: Total Resource State on the Node

Command: `kubectl top nodes`
Command: `kubectl describe node <node-name>`

Check: the Allocatable vs Allocated memory ratio

### Step 4: Container Logs

Command: `kubectl logs <pod-name> -n <namespace> --previous`

Check: memory-related warnings, OutOfMemoryError, heap dump messages

## Fixes

### Short Term: Increase the Memory Limit

- Set the limit to 1.5-2x the current usage
- Set the request to 50-75% of the limit
- Command: `kubectl set resources deployment/<name> -n <ns> --limits=memory=512Mi --requests=memory=256Mi`
- Caution: make sure the node has enough memory

### For JVM (Java) Applications

- Set -Xmx to 70-80% of the container memory limit
- Example: container limit 512Mi -> -Xmx384m
- Account for JVM metaspace and native memory too
- Enable GC logs: `-Xlog:gc*`
- Capture heap dumps: `-XX:+HeapDumpOnOutOfMemoryError -XX:HeapDumpPath=/tmp/heap.hprof`

### For Node.js Applications

- Use the `--max-old-space-size` flag
- Example: container limit 512Mi -> `--max-old-space-size=384`
- To find memory leaks: `node --inspect` with Chrome DevTools
- Monitor event loop lag

### For Python Applications

- Profile memory with the tracemalloc module
- Process large datasets in chunks
- Use generators to save memory
- The gc module can force garbage collection

### Long-Term Fixes

1. Investigate memory leaks (use profiling tools)
2. Install the Vertical Pod Autoscaler (VPA) for automatic limit tuning
3. Review the application's caching strategy
4. Avoid holding unnecessary data in memory
5. Set up early-warning monitoring (Prometheus alerts)

## Related Commands

- `kubectl get pods -n <namespace>` — list pod states
- `kubectl describe pod <pod-name> -n <namespace>` — pod details
- `kubectl top pod -n <namespace>` — resource usage
- `kubectl logs <pod-name> -n <namespace> --previous` — previous container logs
- `kubectl get events -n <namespace> --sort-by=.lastTimestamp` — recent events

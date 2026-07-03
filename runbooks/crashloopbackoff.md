# CrashLoopBackOff Troubleshooting Runbook

## Symptoms

- Pod status: CrashLoopBackOff
- The pod restarts continuously; the RESTARTS column keeps increasing
- The container starts and exits immediately
- The back-off delay keeps growing (10s, 20s, 40s, 80s, 160s, 300s max)

## Diagnosis Steps

### Step 1: Check the Pod Status

Command: `kubectl get pods -n <namespace>`

Check: CrashLoopBackOff in the STATUS column, the RESTARTS count

### Step 2: Inspect the Pod Details

Command: `kubectl describe pod <pod-name> -n <namespace>`

Check:

- Last State -> Reason field (OOMKilled, Error, ContainerCannotRun)
- Exit Code (137 = OOMKilled, 1 = Application Error, 127 = Command Not Found)
- The latest errors in the Events section
- The container image and tag

### Step 3: Check the Container Logs

Command: `kubectl logs <pod-name> -n <namespace> --previous`

Note: the `--previous` flag returns the logs of the previous (crashed) container

Check: stack traces, connection errors, missing environment variables

### Step 4: Check Resource Usage

Command: `kubectl top pod <pod-name> -n <namespace>`

Check: is memory usage close to the limit?

### Step 5: Check the Events

Command: `kubectl get events -n <namespace> --sort-by=.lastTimestamp`

Check: events such as OOMKilling, FailedMount, FailedScheduling

## Fixes

### Exit Code 137 (OOMKilled)

- Increase the memory limit (1.5-2x the current usage is recommended)
- Increase the request value proportionally as well
- Command: `kubectl set resources deployment/<name> -n <ns> --limits=memory=<value> --requests=memory=<value>`
- Longer term: investigate memory leaks, run profiling
- For JVM applications: set -Xmx to 70-80% of the container limit

### Exit Code 1 (Application Error)

- Inspect the logs and identify the error message
- Check the image tag (it may be the wrong version)
- Check the environment variables (something may be missing)
- Check the ConfigMap/Secret mounts
- Verify the database connection string

### Exit Code 127 (Command Not Found)

- Check that the required binary exists in the container image
- Check that the ENTRYPOINT/CMD in the Dockerfile is correct
- With multi-stage builds, make sure the required files are copied

### Exit Code 126 (Permission Denied)

- Check the file permissions
- Check the SecurityContext settings
- A ReadOnlyRootFilesystem restriction may be the cause

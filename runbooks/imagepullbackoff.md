# ImagePullBackOff Troubleshooting Runbook

## Symptoms

- Pod status: ImagePullBackOff or ErrImagePull
- The container cannot start; the image cannot be pulled
- The pod shows 0/1 in the READY column
- "Failed to pull image" messages in the Events

## Possible Causes

1. **Wrong image tag:** the specified tag does not exist in the registry
2. **Registry authentication:** credentials are missing for a private registry
3. **Network problem:** the nodes cannot reach the registry
4. **Rate limiting:** Docker Hub or another registry is rate-limiting pulls
5. **Registry down:** the registry server is unreachable
6. **Typo:** the image name is misspelled

## Diagnosis Steps

### Step 1: Check the Pod Status

Command: `kubectl get pods -n <namespace>`

Check: ImagePullBackOff or ErrImagePull in the STATUS column

### Step 2: Inspect the Pod Details

Command: `kubectl describe pod <pod-name> -n <namespace>`

Check:

- The error message in the Events section (read the full error text)
- The image name and tag
- The ImagePullSecrets setting

### Step 3: Verify the Image Name

- Check that the image and tag exist in the registry
- Make sure the tag is spelled correctly (it is case-sensitive)
- Prefer a specific tag over "latest"

### Step 4: Test the Registry Connection

- Try connecting to the registry from a node with curl/wget
- Check that DNS resolution works
- Check the firewall rules

### Step 5: Check the Secrets

Command: `kubectl get secrets -n <namespace>`

Check: is an image pull secret defined? Is the correct secret name referenced?

## Fixes

### For a Wrong Tag

- Find the correct tag:
  - Check the available tags in the registry UI
  - Test locally with `docker pull <image>:<tag>`
- Update the deployment with the correct tag:
  - `kubectl set image deployment/<name> <container>=<image>:<correct-tag> -n <ns>`

### For Private Registry Authentication

1. Create a Docker registry secret:

   ```
   kubectl create secret docker-registry my-registry-secret \
     --docker-server=<registry-url> \
     --docker-username=<user> \
     --docker-password=<pass> \
     --docker-email=<email> \
     -n <namespace>
   ```

2. Add imagePullSecrets to the Deployment/Pod spec:

   ```yaml
   spec:
     imagePullSecrets:
       - name: my-registry-secret
   ```

### For Network Problems

- Verify that the nodes can resolve DNS
- Check the proxy settings (HTTP_PROXY, HTTPS_PROXY)
- Check the Docker daemon's proxy settings
- In air-gapped environments: preload images onto the nodes

### For Docker Hub Rate Limits

- Use authenticated pulls (even a free account raises the limit)
- Set up a mirror/cache registry
- Copy frequently used images into your own registry

### If the Registry Is Down

- Verify that the registry service is running
- Check the load balancer / ingress state
- The SSL certificate may have expired

## Related Commands

- `kubectl get pods -n <namespace>` — list pod states
- `kubectl describe pod <pod-name> -n <namespace>` — pod details
- `kubectl get secrets -n <namespace>` — list secrets
- `kubectl get events -n <namespace> --sort-by=.lastTimestamp` — recent events

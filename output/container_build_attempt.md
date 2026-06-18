# Container Build Attempt

Date: 2026-06-18

## Docker

`docker ps` failed for the current user/session:

```text
permission denied while trying to connect to the docker API at unix:///var/run/docker.sock
```

## Podman

`podman ps` works in rootless mode, but the initial base image build required the base image name to be registry-qualified. `environment/Dockerfile` was updated from:

```dockerfile
FROM nvidia/cuda:12.4.1-devel-ubuntu22.04
```

to:

```dockerfile
FROM docker.io/nvidia/cuda:12.4.1-devel-ubuntu22.04
```

After that, Podman pulled from Docker Hub but failed while unpacking the CUDA image on this host:

```text
Error: creating build container: copying system image from manifest list: writing blob: adding layer with blob "sha256:3c645031de2917ade93ec54b118d5d3e45de72ef580b8f419a8cdc41e01d042c": processing tar file(lsetxattr /boot: operation not supported): exit status 1
```

This is a host/rootless Podman storage limitation, not a task-layout validation failure. A Docker-enabled environment or Podman storage configured to support the CUDA image layers is still needed for full verifier execution.

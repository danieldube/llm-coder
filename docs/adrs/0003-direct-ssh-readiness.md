# Use the direct SSH endpoint within the startup budget

* Status: proposed

## Context

* RunPod v2 can report `RUNNING` before assigning its public SSH endpoint.
  The controller needs SSH port forwarding and host-key verification.

## Considered Options

* Use the proxy SSH address as a fallback. It supports interactive shells
  but lacks port forwarding.
* Poll for `ssh.direct` on the selected Pod's lookup.

## Decision Outcome

* Poll until the selected Pod is running and exposes a valid direct host and
  port. Discovery and SSH probing share the existing startup budget.
* Build SSH commands locally and use the persisted host-key policy. Fail
  promptly if the Pod reaches a terminal state while starting.

## Links

* [RunPod Pod lookup](https://docs.runpod.io/api-reference-v2/pods/get-a-pod)
* [Host-key policy](../../SECURITY.md#dynamic-ssh-endpoints-and-host-keys)

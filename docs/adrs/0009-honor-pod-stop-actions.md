# Use RunPod actions to decide when to stop a Pod

* Status: proposed

## Context

* A provisioning Pod may still allocate resources without allowing stop.

## Considered Options

* Infer the stop action from lifecycle state, or wait for it to change.

## Decision Outcome

* Check the advertised actions on shutdown and replacement. If the Pod is
  neither exited nor terminated and stop is unavailable, report the allocation.

## Consequences

* The operator can retry shutdown once stop becomes available. Replacement
  waits for a successful stop request or an already stopped Pod.

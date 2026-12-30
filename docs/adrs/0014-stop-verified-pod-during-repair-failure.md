# Stop the verified Pod when selection repair fails

* Status: proposed

## Context

* Shutdown can verify a replacement Pod from its pending marker. A recurring
  local write failure can prevent shutdown from stopping that Pod.

## Considered Options

* Require local repair before stopping, risking continued GPU allocation.
* Skip repair during shutdown, leaving recoverable markers for startup.
* Attempt repair and report its failure while continuing to the stop check.

## Decision Outcome

* After verifying the pending selection, let shutdown check the Pod's stop
  action even if local repair fails. Include the repair error in the shutdown
  result and keep the marker available for retry.

## Consequences

* A stoppable Pod can be stopped while the command reports incomplete
  cleanup. Startup still requires successful repair before using the Pod.

## Links

* Extends [ADR 0012](0012-recover-confirmed-pod-selection.md).

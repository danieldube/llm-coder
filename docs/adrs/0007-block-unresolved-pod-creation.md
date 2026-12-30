# Block retries of unresolved Pod creation

* Status: proposed

## Context

* A lost response or interrupted local write can leave a billable Pod
  without a recorded selection, for initial creation and replacement.

## Considered Options

* Look up by name, which can miss an invisible or delayed Pod.
* Retry using a provider idempotency key, which expires and is scoped to the caller.

## Decision Outcome

* Persist a private marker before the POST and clear it after a recorded
  selection or an explicit rejection. The lifecycle lock serializes access.

## Consequences

* An ambiguous outcome requires operator recovery before another create.

## Links

* Supersedes [ADR 0006](0006-reconcile-ambiguous-create.md).

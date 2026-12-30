# Preserve Pod selection on an ambiguous 404

* Status: proposed

## Context

* RunPod can return the same lookup 404 for a missing or inaccessible Pod.

## Considered Options

* Fall back to name adoption after a well-formed 404, risking a new selection
  under different credentials.

## Decision Outcome

* Retain the saved ID, specification and endpoint. Reject a stale endpoint
  bound to another selection and require explicit recovery.

## Consequences

* Status reports an unresolved lookup. An operator must verify the account
  and Pod before abandoning the selection.

## Links

* Supersedes [ADR 0001 on 404 recovery](0001-runpod-v2-lifecycle.md).

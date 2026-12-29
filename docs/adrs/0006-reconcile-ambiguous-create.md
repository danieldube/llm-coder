# Reconcile ambiguous initial create results by name

* Status: proposed

## Context

* A lost or unusable create response can leave a newly created Pod running.

## Considered Options

* Retry the POST using a persisted v2 idempotency key. This requires defining
  a new durable create intent and its lifetime.
* Extend exact-name reconciliation to transport and protocol failures.

## Decision Outcome

* Reconcile an ambiguous initial POST through the paginated list, including
  on server errors and unusable success responses. An explicit client error
  is reported directly. A unique exact match recovers the ID without a
  second POST. A duplicate or failed list prevents adoption.
* Eventual consistency may delay visibility. A later startup runs the normal
  lookup again before attempting creation.

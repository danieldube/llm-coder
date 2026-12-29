# Report pending Pod creation in status

* Status: proposed

## Context

* A pending create can leave an allocated Pod invisible to normal status
  lookup and can prevent lifecycle operations.

## Considered Options

* Report an inspection failure for every pending marker.
* Report a distinct degraded provider state with the recovery location.

## Decision Outcome

* Give the pending marker precedence over saved ID and name lookups. Report
  degraded status when local inspections succeed and preserve inspection
  failure precedence otherwise.

## Consequences

* Operators can distinguish pending creation from an inactive installation.
  Status leaves the marker in place for lifecycle or operator recovery.

# Validate the request before stopping a Pod for replacement

* Status: proposed

## Context

* REST v2 can reject settings that were compatible with a retained Pod.

## Considered Options

* Validate during the create call after stopping the selected Pod.

## Decision Outcome

* Build and validate the create request before attempting to stop the selected Pod.

## Consequences

* Local payload errors leave the selected Pod running.

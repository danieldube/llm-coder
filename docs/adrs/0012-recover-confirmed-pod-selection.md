# Recover the confirmed Pod selection from the pending marker

* Status: proposed

## Context

* An interrupted replacement can pair a new Pod ID with an older fingerprint.
  Clearing the marker then allows startup to replace the new Pod.

## Considered Options

* Require manual repair using independently verified settings and identity.
* Store ID and fingerprint in a new single selection file, migrating existing
  state and still tracking the outcome of the remote create.
* Record the returned ID and requested fingerprint in the existing marker.

## Decision Outcome

* Use the marker to replay confirmed selection writes under the lifecycle
  lock. Verify the Pod by ID and name, preserve SSH trust checks, and clear the
  marker after both local values match.

## Consequences

* Existing state readers keep their file formats. Ambiguous results and older
  markers without a confirmed selection still require operator recovery.

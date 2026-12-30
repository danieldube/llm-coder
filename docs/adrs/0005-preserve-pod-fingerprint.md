# Preserve saved Pod fingerprints across API versions

* Status: proposed

## Context

* A wire-format migration can change the serialized create request while
  leaving the model and Pod settings compatible.

## Considered Options

* Version or recompute the fingerprint from the v2 request. This would require
  a state migration or cause compatible Pods to be replaced.
* Keep the existing settings-based serialization and digest.

## Decision Outcome

* Preserve the fingerprint byte-for-byte. Resume compatible Pods in place
  using the saved ID and attached storage. Continue to apply the existing
  replacement rules when model or placement settings change.

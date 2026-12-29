# Use the RunPod v2 Pod lifecycle contract

* Status: proposed

## Context

* RunPod retired REST v1. Startup, shutdown, and status require working Pod
  lookup and state transitions.

## Considered Options

* Keep both versions temporarily. This preserves a fallback path to a retired
  service and adds a second set of response contracts.
* Use v2 for the entire lifecycle. The endpoints and schemas migrate together.

## Decision Outcome

* Use the v2 bearer-authenticated Pod endpoints, parse lifecycle status at
  the provider boundary, and validate the Pod identity returned by actions.
* Require a valid v2 problem body for a lookup 404 before callers may
  discard saved identity. The provider may also use 404 for inaccessible
  resources. Malformed 404s, transport failures, and explicit authentication
  errors leave the saved selection intact.

## Links

* [RunPod migration guide](https://docs.runpod.io/api-reference-v2/migrate-from-v1)

# Declare persistent storage at Pod creation

* Status: proposed

## Context

* RunPod v2 creates Pods without persistent storage unless mounts are explicit.

## Considered Options

* Require network volumes for every new Pod. This adds an account dependency
  for installations that currently use a Pod-local disk.
* Map both configured storage modes to their v2 equivalents.

## Decision Outcome

* Create on-demand Pods with either `mounts.persistent` or `mounts.network`
  at the configured path. Carry over the image, registry credential ID,
  GPU constraints, container disk, and SSH-only port declaration.
* Apply the provider's 10 GiB persistent disk minimum at creation. Existing
  Pods can still resume with a compatible saved specification.

## Links

* [RunPod v2 OpenAPI schema](https://api.runpod.io/v2/openapi.json)

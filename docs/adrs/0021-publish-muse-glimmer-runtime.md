# Publish the Muse Glimmer runtime in GitHub Actions

* Status: proposed

## Context

* The Muse profile needs a published SSH runtime digest. The CUDA 12.9
  publishing workflow builds and validates the Qwen runtime.

## Considered Options

* A manual release requires a workstation with Docker and GHCR write access.
* A shared workflow can reuse publishing steps but would need separate inputs,
  path filters, and validation rules for the two runtime contracts.
* An independent workflow can build and validate Muse when its own inputs change.

## Decision Outcome

* Build the pinned Muse Dockerfile in GitHub Actions for Linux amd64. Publish
  to the existing runtime repository with the workflow token.
* Verify SSH login and attest the candidate by digest before promoting the
  discovery tag. Report the repository and digest for deployment in the run
  summary.
* Clear the runner's BuildKit cache before pulling the candidate for the SSH
  test to avoid keeping two copies of the large runtime on disk.

## Consequences

* Each runtime has its own release trigger and validation. Publishing uses
  a GitHub runner and deployment remains pinned to an explicit digest.

## Links

* [Muse publishing workflow](../../.github/workflows/publish-muse-glimmer-image.yml)

# Publish Muse runtime images from main

* Status: proposed

## Context

* A manual dispatch can target a feature branch and promote its image to
  the shared Muse release tag.

## Considered Options

* Removing manual dispatch would limit releases to pushes and remove the
  ability to retry publication on demand.
* Checking the ref at the job level retains manual publication from main
  and skips the build, registry login, and promotion on other refs.

## Decision Outcome

* Require `refs/heads/main` for the publish job on every trigger.
* Check the exact ref before checkout because GitHub Actions compares
  strings case-insensitively in job expressions.

## Links

* [Muse publishing workflow](../../.github/workflows/publish-muse-glimmer-image.yml)

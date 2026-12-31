# Inspect Muse startup processes from the runner

* Status: proposed

## Context

* The candidate must start SSH without starting vLLM. The runtime
  launcher executes the vLLM module through the image's Python binary.

## Considered Options

* Running `pgrep` inside the container needs an in-image utility and
  careful handling of both its exit status and Docker execution errors.
* Listing processes through Docker lets the runner check startup using
  the same command for any candidate image.

## Decision Outcome

* Fetch the candidate's process arguments with `docker top`. Fail the
  smoke step if the listing fails or contains a vLLM serve command
  launched through Python or the CLI.

## Links

* [Muse publishing workflow](../../.github/workflows/publish-muse-glimmer-image.yml)

# Verify dispatch through the installed vLLM launcher

* Status: proposed

## Context

* A broken executable can coexist with a loadable console entry point.
  Both image builds and release SSH checks need to detect that failure.

## Considered Options

* Load the entry point from metadata. This covers imports but misses runtime
  failures in the executable selected by `PATH`.
* Run `vllm serve --help` directly. The pinned Muse CLI initializes device
  defaults before printing help.
* Execute the launcher with a temporary Python startup hook that replaces its
  registered callback after loading it.

## Decision Outcome

* Use the startup hook for the probe subprocess. Require a marker from the
  replacement callback and a successful launcher exit within 60 seconds.
  Hide CUDA devices for the duration of the probe.

## Consequences

* The probe requires the launcher's interpreter to honor `sitecustomize`.
  Serving arguments and GPU behavior are covered by separate checks.

## Links

* Supersedes [ADR 0025](0025-check-vllm-console-command.md).

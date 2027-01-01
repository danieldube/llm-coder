# Check the vLLM console command before publishing

* Status: proposed

## Context

* The initial Muse image passed software import checks and accepted SSH
  logins. Its serving invocation failed when the controller requested it.

## Considered Options

* Check the executable path, which cannot detect CLI import failures.
* Run `vllm serve --help`. The pinned Muse CLI initializes device defaults
  for help and fails on a runner without a GPU.
* Check the executable and load its registered Python entry point.
* Gate every build on live inference. This requires GPU allocation and model
  weights for each build and depends on provider capacity.

## Decision Outcome

* Require the executable and entry-point checks in both builds and publishing
  smoke tests. Exercise the launcher's argument handling with separate
  unit-test substitutes for the Python probe and serving executable.

## Consequences

* The build and release checks cover CLI availability without GPU allocation.
  Model loading and inference still require the live qualification procedure.

## Links

* [Runtime qualification](../runtime-qualification.md)

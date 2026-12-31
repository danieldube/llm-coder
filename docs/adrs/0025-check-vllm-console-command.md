# Check the vLLM console command before publishing

* Status: proposed

## Context

* The initial Muse image passed software import checks and accepted SSH
  logins. Its serving invocation failed when the controller requested it.

## Considered Options

* Check the executable path, which cannot detect CLI import failures.
* Run `vllm serve --help` during builds and through candidate SSH sessions.
* Gate every build on live inference. This requires GPU allocation and model
  weights for each build and depends on provider capacity.

## Decision Outcome

* Require the serving help command in both image builds and both publishing
  smoke tests. Exercise the launcher's argument handling with separate
  unit-test substitutes for the Python probe and serving executable.

## Consequences

* The build and release checks cover CLI execution without GPU allocation.
  Model loading and inference still require the live qualification procedure.

## Links

* [Runtime qualification](../runtime-qualification.md)

# Start vLLM through its console command

* Status: proposed

## Context

* The pinned Muse image ships the `vllm` console script but lacks
  `vllm.__main__`. The shared launcher exits before opening its listener.

## Considered Options

* Use the console script in the shared launcher. Both images supply it.
* Add a Muse-only invocation. This limits the immediate change to Muse but
  splits the serving path and keeps the Qwen launcher tied to a module entry.
* Call the internal Python CLI module. This shares the implementation but
  depends on an internal path that could change across versions.

## Decision Outcome

* Execute the console script directly with the existing arguments. Keep
  `vllm-python` for probes that need the image's Python interpreter.

## Consequences

* Both builds use the packaged CLI. A deployment needs a rebuilt, pinned
  image digest to pick up the launcher change.

## Links

* [Shared launcher](../../docker/start-vllm.cuda129.sh)

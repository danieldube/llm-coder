# Qualify Muse OpenCode streaming and GPU context

* Status: proposed

## Context

* The doctor probes use short non-streaming requests. They leave the OpenCode
  stream, tool results, reasoning variants, and 131,072-token limit untested.

## Considered Options

* Use only direct API probes, leaving client behavior unverified.
* Use OpenCode for all probes, where compaction and output reservation can
  prevent the full prompt from reaching vLLM.
* Exercise OpenCode and measure server context through the same local proxy.

## Decision Outcome

* Qualify streamed chat and a read-only tool round trip in OpenCode for both
  reasoning settings. Use a direct chat request with measured token usage to
  verify the advertised context on the RTX PRO 4500.

## Consequences

* Qualification identifies client and GPU failures separately. It requires a
  live deployment and uses synthetic data because remote request logs persist.

## Links

* [Runtime qualification](../runtime-qualification.md)

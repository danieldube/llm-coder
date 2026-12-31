# Wrap the pinned Muse Glimmer image for SSH

* Status: proposed

## Context

* Muse Glimmer 1.5 needs the upstream CUDA 13.0 build. Its entrypoint starts
  vLLM directly and the image lacks the project's SSH integration.

## Considered Options

* Install the inference engine into the existing CUDA 12.9 image. This would
  change the reviewed runtime stack for existing profiles.
* Extend the upstream Muse image using the shared SSH bootstrap and launcher.

## Decision Outcome

* Pin the upstream image by digest. Build a separate SSH runtime from
  [Dockerfile.muse-glimmer](../../docker/Dockerfile.muse-glimmer) and require
  its published digest when selecting the profile.
* Generate SSH host keys at container boot. The controller starts vLLM on loopback through
  the existing verified connection.

## Links

* [vLLM recipe](https://recipes.vllm.ai/meta-models/Muse-Glimmer-1.5-30B)

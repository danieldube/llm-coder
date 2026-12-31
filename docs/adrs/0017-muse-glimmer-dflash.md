# Pin the Muse Glimmer DFlash2 drafter

* Status: proposed

## Context

* The NVFP4 target has a corresponding DFlash2 checkpoint. Both contribute
  to the tested runtime configuration and download state.

## Considered Options

* Load the draft model from its moving default branch. The launch command
  stays shorter, but binaries and model weights can drift independently.
* Pin both model revisions and include the Muse-specific flags in the image.

## Decision Outcome

* Use the NVFP4 draft with 15 speculative tokens and the model's automatic
  generation config. The Muse wrapper passes these options as a Bash argument
  array through the shared launcher. Both model caches use
  `/workspace/huggingface` on the persistent disk.

## Links

* [Draft model](https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B-NVFP4-assistant)

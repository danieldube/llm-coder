# Configure Muse Glimmer reasoning in OpenCode

* Status: proposed

## Context

* The Muse recipe recommends `high` and `xhigh` reasoning levels for coding.

## Considered Options

* Leave reasoning to the server's generation config. This offers no
  model-specific selection in OpenCode.
* Generate the supported reasoning settings with the model entry.

## Decision Outcome

* Use `high` by default and offer an `xhigh` variant over the existing local
  OpenAI-compatible provider. The API model identifier is the full NVFP4
  checkpoint name.

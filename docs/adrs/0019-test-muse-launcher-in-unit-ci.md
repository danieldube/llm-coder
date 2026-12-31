# Test the Muse launcher in unit CI

* Status: proposed

## Context

* The image build and Python settings tests can pass when the driver check or
  the arguments forwarded to vLLM are broken.

## Considered Options

* Inspect shell text in static checks, which cannot verify argument boundaries
  or exit behavior.
* Run the image in CI, which couples the test to image availability and setup.
* Execute both scripts with temporary substitutes for their external commands.

## Decision Outcome

* Use the existing CI unit suite to run the Bash launcher chain. Redirect the
  two image-specific executable paths into a temporary directory, mock
  `nvidia-smi` and CUDA, and capture the final vLLM argument vector.

## Consequences

* The test exercises driver rejection and the exact speculative configuration
  on both supported Python versions. The image build still checks packaging.

## Links

* [Launcher test](../../python-src/tests/test_muse_launcher.py)

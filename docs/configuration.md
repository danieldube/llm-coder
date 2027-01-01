# Configuration

## Loading and syntax

`config.py` reads `config.env`, then `secrets.env`, then supported variables
from the current process environment. Later values win, including empty ones.
Unknown settings are ignored.

Files use `NAME=VALUE`, with uppercase names. Blank lines and full-line `#`
comments are ignored; matching outer quotes are stripped. Files are not shell
scripts: `export`, command substitution, interpolation between settings, and
inline comments are not supported. Only path settings expand environment
variables and `~`; other values remain literal. Boolean and cloud-type values
are case-insensitive.

Validation aggregates missing values, invalid types, and range errors without
printing secret values. It does not check image availability, CUDA
compatibility, file permissions, or credentials against RunPod. `llm-install`
atomically creates missing configuration files from the packaged examples with
mode 0600 before validating settings. It preserves existing paths, including
symbolic links. If a link target is unavailable, restore the target and rerun
`llm-install`. If settings validation fails, edit the reported files and rerun
`llm-install`. Other runtime operations load settings before their lifecycle
side effects.

Use configuration files for durable settings. Generated units do not embed
shell overrides or forward XDG variables: services read their user-systemd
manager environment. A shell-only override can therefore disagree with the
runtime. Keep XDG paths consistent between the shell and user services.

## Paths

| Location | Content |
| --- | --- |
| `${XDG_CONFIG_HOME:-~/.config}/llm-coding/` | `config.env`, `secrets.env` |
| `${XDG_STATE_HOME:-~/.local/state}/llm-coding/` | Runtime state and generated `opencode.json` |
| `${XDG_DATA_HOME:-~/.local/share}/llm-coding/` | Reserved installation directory; executable assets come from the Python package |
| `${XDG_CONFIG_HOME:-~/.config}/systemd/user/` | Three generated units |
| `~/.opencode/bin/opencode` | Downloaded OpenCode binary; not XDG-relative |
| `~/.jetbrains/acp.json` | Shared ACP registration; not XDG-relative |
| `/workspace/llm-coding/` on the Pod | Model cache, logs, PID, runtime signature |

Keep both environment files mode 0600 and application directories private.
The loader does not enforce permissions on existing files. See the
[setup procedure](../README.md#installation) for initial template creation.

## Settings

Required nonempty strings: `RUNPOD_API_KEY`, `RUNPOD_SSH_KEY`,
`RUNPOD_POD_NAME`, `RUNPOD_IMAGE_REPOSITORY`, `MODEL`, and
`OPENCODE_VERSION`. API key placeholders `REPLACE_ME`, `CHANGEME`,
`YOUR_API_KEY`, and `<API_KEY>` are rejected case-insensitively. The documented
`RUNPOD_IMAGE_REPOSITORY` placeholder and the `runpod/pytorch` base-image
family are rejected before a Pod is created. Other image references are not
checked against a registry or inspected for the required launcher locally.

`MODEL` selects a reviewed internal model contract. It owns the Hugging Face
ID, served name, context/output limits, vLLM/CUDA versions, all vLLM launch
flags, GPU type/count, and tensor parallelism. Direct settings for those values
are rejected to prevent a model from starting on incompatible hardware.
The available keys are `qwen3-coder-30b-a3b-fp8`,
`qwen3-coder-next-fp8`, `qwen3.8-nvfp4`, and `muse-glimmer-1.5-nvfp4`.
The Qwen 3.8 profile requests one NVIDIA GeForce RTX 5090, uses a 32K
context, FP8 KV cache, eager mode, and the `qwen3` reasoning parser.

`RUNPOD_IMAGE_REPOSITORY` supplies the registry/repository prefix.
The Qwen profiles append the reviewed CUDA 12.9 runtime digest and request
hosts reporting CUDA capability `12.9` or `13.0`. Muse Glimmer uses the
separate CUDA 13.0 runtime described below. An image digest change makes
the saved Pod incompatible with the new profile.

| Provider setting | Default | Contract |
| --- | --- | --- |
| `RUNPOD_CLOUD_TYPE` | `SECURE` | `SECURE` or `COMMUNITY` |
| `RUNPOD_IMAGE_REPOSITORY` | Required | Runtime-image repository |
| `RUNPOD_MUSE_GLIMMER_IMAGE_DIGEST` | Empty | Published SSH runtime digest required for `muse-glimmer-1.5-nvfp4` |
| `RUNPOD_CONTAINER_REGISTRY_AUTH_ID` | Empty | RunPod registry credential ID, never a token |
| `RUNPOD_CONTAINER_DISK_GB` | `40` | 1–2048 GiB |
| `RUNPOD_VOLUME_GB` | `100` | 10–65536 GiB for new Pods without a network volume |
| `RUNPOD_VOLUME_MOUNT_PATH` | `/workspace` | Keep this value; remote cache paths are fixed |
| `RUNPOD_MIN_RAM_PER_GPU` | `48` | 1–4096 GiB |
| `RUNPOD_MIN_VCPU_PER_GPU` | `8` | 1–1024 |
| `RUNPOD_NETWORK_VOLUME_ID` | Empty | Existing network volume mounted in place of a Pod-local volume disk |

RunPod REST v2 creates an on-demand Pod with the selected model's GPU type,
count, and CUDA placement constraint. The request explicitly
mounts a Pod-local volume disk or the configured network volume and publishes
only `22/tcp`. The 10 GiB minimum applies when creating a Pod-local volume.
Existing Pods can resume with their saved configuration and storage.
The selected image must include this project's vLLM launcher and the RunPod
SSH startup integration. It uses RunPod's documented `PUBLIC_KEY` variable.

| Inference setting | Contract |
| --- | --- |
| `MODEL` | Required reviewed model key; resolves model and hardware together |
| `REMOTE_VLLM_PORT` | `8000` | 1–65535; remote loopback listener |
| `LOCAL_PROXY_PORT` | `18000` | 1–65535; stable host endpoint |
| `LOCAL_TUNNEL_PORT` | `18001` | 1–65535; must differ from proxy port |

The selected model profile pins the vLLM/CUDA versions and model revision that
its runtime image contains. The launcher always passes that revision. GPU memory
and model support are runtime constraints beyond these numeric ranges.

CUDA 12.9 inherits CUDA, PyTorch, and vLLM from the official vLLM image. The
image does not replace its driver-library or CUDA-compatibility configuration.
The host placement filter does not prove that PTX or lazily compiled Triton
kernels work; real-GPU inference qualification remains required.

| Lifecycle/integration setting | Default | Contract |
| --- | --- | --- |
| `IDLE_SHUTDOWN` | `30min` | Positive integer followed by `us`, `ms`, `s`, `min`, `h`, `d`, or `w` |
| `RUNPOD_START_TIMEOUT_SECONDS` | `1200` | 1–86400; endpoint discovery and SSH readiness; a Pod that exits fails immediately |
| `VLLM_START_TIMEOUT_SECONDS` | `1800` | 1–86400; remote health polling |
| `LIFECYCLE_LOCK_TIMEOUT_SECONDS` | `30` | 1–300; full installation always uses 30 seconds |
| `JETBRAINS_AGENT_NAME` | `OpenCode RunPod` | ACP entry name |
| `ENABLE_IDEA_MCP` | `true` | Expose JetBrains IDE tools to this ACP agent |
| `ENABLE_CUSTOM_MCP` | `false` | Expose configured custom MCP servers to this ACP agent |

`OPENCODE_VERSION` must be a reviewed release in `opencode.py` for a new
download. An existing binary reporting that version is reused without hashing.
The generated provider is `runpod`, uses `@ai-sdk/openai-compatible`, and serves
`SERVED_MODEL_NAME` at `http://127.0.0.1:LOCAL_PROXY_PORT/v1`.

## Muse Glimmer 1.5 NVFP4

`MODEL=muse-glimmer-1.5-nvfp4` requests one NVIDIA RTX PRO 4500 Blackwell
(32 GB VRAM), at least 32 GB RAM and eight vCPUs, a 50 GB container disk,
and a 50 GB Pod-local volume at `/workspace`. These settings take precedence
over the shared disk, RAM, vCPU, mount-path, and network-volume settings.
RunPod applies a CUDA 13.0 minimum and the launcher checks for NVIDIA
driver 580 or newer.

The [Publish Muse Glimmer runtime image workflow](../.github/workflows/publish-muse-glimmer-image.yml)
builds the Linux amd64 SSH runtime on relevant pushes to `main` and for manual
runs targeting `main`. After the SSH and vLLM CLI checks pass and the job
attests the candidate, it promotes the image to the `muse-glimmer-15` tag in
`ghcr.io/<owner>/<repository>-runtime`.

Copy `RUNPOD_IMAGE_REPOSITORY` and `RUNPOD_MUSE_GLIMMER_IMAGE_DIGEST` from
the successful workflow run's summary into `config.env`. Then select the
model and follow [Applying changes](#applying-changes).

If upgrading from the initial Muse image
(`sha256:2ed5ad948591b85d81ca26f67f89548211c72eb14496c5248931a5a8d688323d`),
use the new image digest. The initial image exits with
`No module named vllm.__main__` before it opens the vLLM listener.

The launcher uses 131,072 context tokens, two sequences, 90% GPU memory,
both `muse_glimmer` parsers, and the pinned NVFP4 DFlash2 drafter with 15
speculative tokens. It caches the weights at `/workspace/huggingface`
and listens on `127.0.0.1` inside the Pod. OpenCode connects through the
usual local proxy with `high` reasoning by default and an `xhigh` variant.
Direct OpenAI clients can send `reasoning_effort: "high"` with the API
model ID `meta-models/Muse-Glimmer-1.5-30B-NVFP4`.

The 131K context has not been qualified on this GPU. See the
[vLLM serving recipe](https://recipes.vllm.ai/meta-models/Muse-Glimmer-1.5-30B)
and the [GPU qualification procedure](runtime-qualification.md).

## Applying changes

Stop the runtime with `llm-down` before editing configuration. Then run
`llm-install` to update units, OpenCode, and ACP, followed by `llm-up`.
Unit files are rewritten but already-active listeners are not restarted by
installation alone. OpenCode configuration is regenerated on launch and
successful activation. Existing configuration files are never migrated or
replaced automatically with new examples.

The controller persists a fingerprint of the model and Pod definition. On
`llm-up`, a selected model whose fingerprint differs from the current Pod stops
that Pod and creates a replacement. It never deletes the old Pod or storage.
The transition clears only that Pod's saved SSH endpoint before enrolling the
replacement through the normal fail-closed host-key flow.
If an adopted Pod has no saved specification, `llm-up` stops with its Pod ID
instead of replacing it. Verify that Pod's image, GPU, volume, and SSH
configuration in RunPod before treating it as the current deployment.

Changing `JETBRAINS_AGENT_NAME` creates a new entry without removing the old
name. Remove the old integration before renaming if it should not remain.
ACP registration stores MCP settings on the named agent. If an earlier
installation set shared `default_mcp_settings` entries, review those values
in `~/.jetbrains/acp.json` before changing the defaults for other agents.

## Pod recovery

A saved Pod that returns HTTP 404 may be deleted or inaccessible. Verify the
saved `runtime.pod-id` in the original RunPod account or team. If it still
exists, restore API key access and retry. The saved ID, fingerprint, and SSH
trust are retained for this case.

If `runtime.pod-create-pending` exists, `llm-status` shows the marker and
reports degraded status unless a local inspection also fails. When the marker
contains the ID returned by RunPod and the requested fingerprint, startup and
shutdown can verify that ID and name in RunPod and finish saving the selection.
The controller clears the marker after saving and verifying both the ID and
fingerprint. If lookup fails, restore access to the original account and retry.
If local repair fails after verification, shutdown still attempts an advertised
`stop`, keeps the marker, and reports the repair error. Correct the local state
error and retry to finish recovery.

For a marker without a confirmed ID or fingerprint, check the create outcome
in the original account. A name match alone cannot establish the outcome.
Keep the marker while the outcome is uncertain. Stop any Pod that would
otherwise be left running.

Before editing state files, ensure the local socket, proxy, and tunnel are
stopped and no activation is running. Before archiving the marker, verify
that `runtime.pod-id` and the fingerprint in `runtime.pod-spec.json` belong
to the same verified deployment and that any saved SSH endpoint belongs to
that Pod. Restore a verified set from backup if needed. If you cannot verify
a fingerprint for the selected Pod, archive the unverified specification and
keep the verified ID and its matching SSH endpoint. Startup will then require
manual specification verification before replacement. If you confirmed the
saved Pod is gone and intend to create a fresh one, archive
`runtime.pod-id`, `runtime.pod-spec.json`, and `runtime.ssh-endpoint.json`
together. If the old endpoint will be reused, verify the new host key in
RunPod before removing that endpoint's precise entry from `known_hosts`.
Check for same-name Pods before retrying, since adoption of an existing
Pod still requires manual specification verification.

## Removal

`llm-down --remove-integration` removes only generated OpenCode configuration
and the currently configured ACP agent entry after shutdown. It leaves socket
enablement and installed units intact; a later activation can register again.

For complete local removal from a checkout, run `./uninstall.sh`. It stops the
proxy, asks the installed `llm-runtime` to remove the configured ACP entry,
disables the socket, removes generated unit files and every console entry
point, clears the installation directory, and reloads the user manager. It
does not source configuration files.

The script deliberately preserves configuration, state, SSH keys, OpenCode,
and RunPod storage. Remove the Python package separately if it was installed
into a virtual environment:

```bash
./uninstall.sh
.venv/bin/python -m pip uninstall llm-coding
```

Keep the package installed until shutdown has finished, because unit stop hooks
invoke `llm-runtime`. Configuration, state, SSH keys, the OpenCode binary, and
remote storage require separate removal decisions. Verify Pod state in RunPod
if shutdown reports errors.

# External references

Links and documented interfaces were reviewed on 2026-09-07. Upstream pages
may describe newer releases than this project's pins. This review did not
rebuild the GPU image, rehash release binaries, or run live inference.

## Provider and image interfaces

- RunPod REST v1: [create](https://docs.runpod.io/api-reference/pods/POST/pods)
  and [list](https://docs.runpod.io/api-reference/pods/GET/pods) Pods. Creation
  documents `containerRegistryAuthId`, public TCP ports, and volume settings.
- [RunPod SSH](https://docs.runpod.io/pods/configuration/use-ssh): this project
  requires direct SSH over a public IP and forwarded TCP port.
- [Custom Pod templates](https://docs.runpod.io/pods/templates/create-custom-template):
  background for the base image and startup integration.
- [GitHub Container Registry](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry):
  `GITHUB_TOKEN` for publishing, a classic PAT with `read:packages` for private
  image pulls, and digest references for fixed image selection.

## Agent and IDE interfaces

- OpenCode [providers](https://opencode.ai/docs/providers),
  [permissions](https://opencode.ai/docs/permissions), and
  [configuration precedence](https://opencode.ai/docs/config/).
  `OPENCODE_CONFIG` participates in configuration merging; it does not exclude
  project configuration.
- [OpenCode ACP](https://opencode.ai/docs/acp): the `opencode acp` stdio server.
- [Custom ACP agents in Air](https://www.jetbrains.com/help/air/air-in-ides-manage-agents.html#add-a-custom-acp-agent):
  `agent_servers` and per-agent MCP settings in `~/.jetbrains/acp.json`.
- [Agents in CLion](https://www.jetbrains.com/help/clion/agents-in-clion.html):
  selecting agents in Air and starting an agent session.
- [OpenCode v1.18.14](https://github.com/anomalyco/opencode/releases/tag/v1.18.14):
  configured release. Reviewed artifact names and SHA-256 values are maintained
  in `python-src/llm_coding/opencode.py`; link availability does not verify hashes.

## Inference pins

- [vLLM v0.28.0 release](https://github.com/vllm-project/vllm/releases/tag/v0.28.0),
  which publishes `vllm/vllm-openai:v0.28.0-cu129-ubuntu2404`, and its
  [Docker deployment documentation](https://docs.vllm.ai/en/latest/deployment/docker/).
  The runtime inherits that official image's CUDA, PyTorch, and vLLM packages.
  CI inspection observed PyTorch `2.13.0+cu129`.
- [NVIDIA CUDA 12.9 release notes](https://docs.nvidia.com/cuda/archive/12.9.0/pdf/CUDA_Toolkit_Release_Notes.pdf)
  and [minor-version compatibility](https://docs.nvidia.com/deploy/cuda-compatibility/minor-version-compatibility.html).
  CUDA 12.x minor compatibility has PTX and feature limitations, so import
  checks do not qualify CUDA 12.9 for RTX 5090 inference.
- [vLLM tool calling](https://docs.vllm.ai/en/latest/features/tool_calling/):
  documents the `qwen3_xml` parser for Qwen3-Coder.
- [Qwen3-Coder-30B-A3B-Instruct-FP8](https://huggingface.co/Qwen/Qwen3-Coder-30B-A3B-Instruct-FP8)
  and [pinned revision](https://huggingface.co/Qwen/Qwen3-Coder-30B-A3B-Instruct-FP8/tree/e8ab3f2db9e388999a004eea5a31c16a8b517bc0)
  containing updated chat-template/tool-parser files.

## Socket proxy

- [systemd-socket-proxyd manual mirror](https://man7.org/linux/man-pages/man8/systemd-socket-proxyd.8.html):
  socket activation and `--exit-idle-time` refer to connection activity.
  Verified against the [upstream manual source](https://raw.githubusercontent.com/systemd/systemd/main/man/systemd-socket-proxyd.xml);
  the freedesktop.org HTML endpoint returned HTTP 403.

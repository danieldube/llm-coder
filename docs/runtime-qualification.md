# Runtime qualification

The Qwen profiles reference the published CUDA 12.9 image. Its software and
SSH startup have passed CI checks, but RunPod GPU inference has not been
qualified. Do not treat those checks as proof of model compatibility.

Both image builds and publishing workflows run the installed vLLM console
script and verify that it reaches its registered entry point. The probe
substitutes a callback before CLI parsing so it can run without a GPU.
RunPod qualification checks the serving arguments, model loading, and
inference.

## Required RunPod qualification

Use the normal controller path: create or resume the Pod, connect through SSH,
and let the controller invoke `start-vllm`. Do not start an alternative vLLM
command for the test.

For an RTX 5090, test `Inferact/Qwen3.8-27B-NVFP4` with the existing
`qwen3.8-nvfp4` profile. Record the candidate image digest, `nvidia-smi`
output, driver version, GPU name, compute capability, PyTorch version, CUDA
version, and vLLM version. Before controller startup, confirm that no vLLM
process exists. Then confirm:

1. SSH public-key authentication works and the container remains alive.
2. `validate-runtime` reports the expected software stack.
3. vLLM starts only after the controller request and listens on `127.0.0.1`.
4. The tunneled health endpoint succeeds.
5. The target model loads, non-streaming inference succeeds, streaming
   inference succeeds, and a representative prompt succeeds.
6. Logs contain no PTX, unsupported architecture, Triton, CUDA driver/runtime,
   illegal-instruction, missing-cubin/kernel-image, or NVFP4 kernel error.
7. vLLM stops cleanly and the Pod can be restarted and used again.

Qualify L40S with `qwen3-coder-30b-a3b-fp8` and H200 with
`qwen3-coder-next-fp8` separately. A result on one GPU/model path does not
qualify another.

Qualify `muse-glimmer-1.5-nvfp4` on one RTX PRO 4500 Blackwell using its
separate CUDA 13.0 image. Record the image digest, GPU, driver (580 or newer),
software versions, and successful DFlash2 startup. Check the software versions
against the Muse image’s CUDA 13.0 base.

1. Run `llm-doctor --activate` to verify model identity and the short,
   non-streaming chat and tool probes.
2. Launch `opencode-runpod` in a trusted scratch directory with the Muse
   profile selected. Ask a short question in a fresh session and confirm that
   the answer appears incrementally and completes. Create `probe.txt` with
   a unique synthetic value. In a separate prompt, ask OpenCode to read that
   file using its Read tool and quote the value. Confirm that the tool call
   targets the file, the tool returns the value, and the final streamed
   answer includes it. Run both probes with the default `high` reasoning and
   repeat in a fresh session with the `xhigh` variant. Record the results
   for each variant, including any client, parser, or stream error.
3. Use the same Pod and the configured localhost proxy to verify the server
   limit. Prepare a synthetic chat prompt with a unique marker near the start
   and an instruction at the end to return it. Count the rendered chat
   tokens with vLLM's `POST /tokenize` using the served model and chat
   messages. Adjust the filler to target 130,816 prompt tokens, including
   chat-template overhead, leaving 256 tokens for output. Send those
   messages to `POST /v1/chat/completions` with `stream: false`,
   `reasoning_effort: "high"`, and `max_tokens: 256`, without truncation.
   Verify that the response returns the marker, finishes normally,
   and reports `usage.prompt_tokens` near the target and
   `usage.total_tokens` at or below 131,072. Record the actual counts and
   completion status. This measures the server limit independently of
   OpenCode's conversation compaction and output reservation.
4. Confirm the Pod stops and resumes with the same volume.

## Recorded results

No real RunPod GPU qualification has been performed from this checkout. The
published image digest is
`sha256:e5899e0f548aaf2a5c9bab129fe4ded0855c39517214fd99e6e3ff839ab378db`.
No host driver, model-loading, streaming, tool-calling, or restart result is
recorded. Qualify each profile before relying on it for production work.

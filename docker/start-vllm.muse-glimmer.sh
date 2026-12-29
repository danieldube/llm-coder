#!/usr/bin/env bash
set -euo pipefail

if [[ "$#" -ne 14 ]]; then
    echo 'Muse Glimmer requires the controller launcher arguments.' >&2
    exit 2
fi
exec >"${14}" 2>&1

if ! driver_versions="$(nvidia-smi --query-gpu=driver_version --format=csv,noheader)" \
    || [[ ! "${driver_versions}" =~ ^([0-9]+)\.[0-9]+(\.[0-9]+)?$ ]] \
    || (( 10#${BASH_REMATCH[1]} < 580 )); then
    echo 'Muse Glimmer requires one NVIDIA GPU with driver 580 or newer.' >&2
    exit 1
fi

export HF_HOME=/workspace/huggingface

speculative_config="$(cat <<'JSON'
{
  "method": "dflash",
  "model": "meta-models/Muse-Glimmer-1.5-30B-NVFP4-assistant",
  "revision": "29586efd3008f8df8f0c6fd573ec283e3cd85e43",
  "num_speculative_tokens": 15
}
JSON
)"

exec /opt/llm-coding/bin/serve-vllm.sh "$@" \
    --generation-config auto \
    --speculative-config "${speculative_config}"

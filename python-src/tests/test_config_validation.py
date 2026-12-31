"""Regression contracts for the authoritative configuration schema."""

# ruff: noqa: PT009, PT027

import json
import tempfile
import unittest
from pathlib import Path

from llm_coding.config import ConfigurationError, Settings, parse_settings
from llm_coding.opencode import create_config
from llm_coding.runpod import pod_create_body


class TestConfigValidation(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        root = Path(self.temporary.name)
        self.config_file = root / 'config.env'
        self.secrets_file = root / 'secrets.env'
        self.valid = {
            'RUNPOD_API_KEY': 'real-test-token',
            'RUNPOD_SSH_KEY': '$HOME/.ssh/runpod_test',
            'RUNPOD_POD_NAME': 'test-pod',
            'RUNPOD_IMAGE_REPOSITORY': 'example.invalid/runtime',
            'MODEL': 'qwen3-coder-next-fp8',
            'OPENCODE_VERSION': '1.2.3',
        }

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def parse(self, changes: dict[str, str] | None = None) -> Settings:
        values = dict(self.valid)
        values.update(changes or {})
        self.config_file.write_text(
            ''.join(f'{key}={value}\n' for key, value in values.items())
        )
        self.secrets_file.write_text('')
        return parse_settings(self.config_file, self.secrets_file, {})

    def test_missing_and_placeholder_values_are_aggregated(self) -> None:
        with self.assertRaises(ConfigurationError) as raised:
            self.parse({'RUNPOD_API_KEY': 'REPLACE_ME', 'MODEL': ''})
        message = str(raised.exception)
        self.assertIn('MODEL is required', message)
        self.assertIn(
            'RUNPOD_API_KEY contains a documented placeholder', message
        )
        self.assertNotIn('REPLACE_ME', message)

    def test_incompatible_runtime_image_values_are_rejected(self) -> None:
        cases = {
            'documented placeholder': (
                'ghcr.io/example/runtime:sha-REPLACE_WITH_COMMIT',
                'RUNPOD_IMAGE_REPOSITORY contains a documented placeholder',
            ),
            'RunPod base image': (
                'runpod/pytorch:1.1.0-cu1290-torch291-ubuntu2404',
                'RUNPOD_IMAGE_REPOSITORY must reference an llm-coding '
                'runtime image, not a runpod/pytorch base image',
            ),
        }
        for name, (image, expected) in cases.items():
            with (
                self.subTest(name=name),
                self.assertRaises(ConfigurationError) as raised,
            ):
                self.parse({'RUNPOD_IMAGE_REPOSITORY': image})
            self.assertEqual(raised.exception.errors, (expected,))

    def test_malformed_values_are_rejected(self) -> None:
        cases = {
            'LOCAL_PROXY_PORT': 'zero',
            'ENABLE_IDEA_MCP': 'yes',
            'RUNPOD_CLOUD_TYPE': 'PRIVATE',
            'VLLM_GPU_MEMORY_UTILIZATION': '1.01',
            'IDLE_SHUTDOWN': 'forever',
            'LIFECYCLE_LOCK_TIMEOUT_SECONDS': '301',
        }
        for key, value in cases.items():
            with self.subTest(key=key), self.assertRaises(ConfigurationError):
                self.parse({key: value})

    def test_gpu_memory_utilization_must_be_finite(self) -> None:
        for value in ('nan', 'NaN', 'inf', '-inf', '1e309'):
            with (
                self.subTest(value=value),
                self.assertRaises(ConfigurationError) as raised,
            ):
                self.parse({'VLLM_GPU_MEMORY_UTILIZATION': value})
            self.assertIn(
                'VLLM_GPU_MEMORY_UTILIZATION is selected internally by MODEL',
                raised.exception.errors,
            )

    def test_gpu_memory_utilization_range_boundaries(self) -> None:
        with self.assertRaises(ConfigurationError) as raised:
            self.parse({'VLLM_GPU_MEMORY_UTILIZATION': '0'})
        self.assertIn(
            'VLLM_GPU_MEMORY_UTILIZATION is selected internally by MODEL',
            raised.exception.errors,
        )

        settings = self.parse()
        self.assertEqual(settings.vllm_gpu_memory_utilization, 0.90)

    def test_qwen38_profile_resolves_launch_configuration(self) -> None:
        settings = self.parse({'MODEL': 'qwen3.8-nvfp4'})
        self.assertEqual(settings.model_id, 'Inferact/Qwen3.8-27B-NVFP4')
        self.assertEqual(settings.runpod_gpu_type, 'NVIDIA GeForce RTX 5090')
        self.assertEqual(settings.vllm_tensor_parallel_size, 1)
        self.assertEqual(settings.vllm_kv_cache_dtype, 'fp8')
        self.assertTrue(settings.vllm_enforce_eager)
        self.assertTrue(settings.vllm_language_model_only)
        self.assertEqual(settings.vllm_max_num_seqs, 8)
        self.assertEqual(settings.vllm_reasoning_parser, 'qwen3')
        self.assertEqual(settings.vllm_tool_call_parser, 'qwen3_coder')

        for key, value in (
            ('VLLM_TENSOR_PARALLEL_SIZE', '0'),
            ('VLLM_MAX_NUM_SEQS', 'zero'),
        ):
            with self.subTest(key=key), self.assertRaises(ConfigurationError):
                self.parse({key: value})

    def test_boundaries_relationships_and_defaults(self) -> None:
        settings = self.parse(
            {
                'LOCAL_PROXY_PORT': '1',
                'LOCAL_TUNNEL_PORT': '65535',
            }
        )
        self.assertEqual(settings.local_proxy_port, 1)
        self.assertEqual(settings.runpod_volume_gb, 100)
        self.assertEqual(settings.lifecycle_lock_timeout_seconds, 30)
        self.assertEqual(settings.startup_timeout_seconds, 3120)

    def test_paths_expand_environment_and_home(self) -> None:
        settings = self.parse()
        self.assertEqual(
            settings.runpod_ssh_key, Path.home() / '.ssh' / 'runpod_test'
        )

    def test_model_profile_resolves_h200_runtime_contract(self) -> None:
        settings = self.parse()
        self.assertEqual(settings.model_id, 'Qwen/Qwen3-Coder-Next-FP8')
        self.assertEqual(
            settings.model_revision,
            'da6e2ed27304dd39abadd9c82ef50e8de67bdd4c',
        )
        self.assertEqual(settings.runpod_gpu_type, 'NVIDIA H200')
        self.assertEqual(settings.runpod_gpu_count, 1)
        self.assertEqual(settings.context_size, 32768)
        self.assertEqual(settings.vllm_tool_call_parser, 'qwen3_coder')
        self.assertEqual(settings.vllm_version, '0.28.0')
        self.assertEqual(settings.vllm_cuda_version, '129')
        self.assertEqual(
            settings.runpod_image,
            'example.invalid/runtime@'
            'sha256:e5899e0f548aaf2a5c9bab129fe4ded0855c39517214fd99e6e3ff839ab378db',
        )
        body = pod_create_body(settings, 'ssh-ed25519 public')
        self.assertEqual(body['gpu']['id'], 'NVIDIA H200')
        self.assertEqual(body['gpu']['count'], 1)
        self.assertEqual(body['gpu']['allowedCudaVersions'], ['12.9', '13.0'])
        self.assertEqual(body['ports'], ['22/tcp'])
        self.assertEqual(body['env'], {'PUBLIC_KEY': 'ssh-ed25519 public'})

    def test_muse_glimmer_uses_fixed_runpod_hardware_and_loopback_client(
        self,
    ) -> None:
        digest = 'sha256:' + 'b' * 64
        settings = self.parse(
            {
                'MODEL': 'muse-glimmer-1.5-nvfp4',
                'RUNPOD_MUSE_GLIMMER_IMAGE_DIGEST': digest,
                'RUNPOD_MIN_RAM_PER_GPU': '96',
                'RUNPOD_MIN_VCPU_PER_GPU': '16',
                'RUNPOD_CONTAINER_DISK_GB': '100',
                'RUNPOD_VOLUME_GB': '150',
                'RUNPOD_VOLUME_MOUNT_PATH': '/other',
                'RUNPOD_NETWORK_VOLUME_ID': 'qwen-volume',
            }
        )
        model_id = 'meta-models/Muse-Glimmer-1.5-30B-NVFP4'
        self.assertEqual(settings.model_id, model_id)
        self.assertEqual(settings.served_model_name, model_id)
        self.assertEqual(settings.context_size, 131072)
        self.assertEqual(settings.vllm_max_num_seqs, 2)
        self.assertEqual(settings.vllm_gpu_memory_utilization, 0.90)
        self.assertEqual(settings.vllm_reasoning_parser, 'muse_glimmer')
        self.assertEqual(settings.vllm_tool_call_parser, 'muse_glimmer')
        self.assertEqual(settings.vllm_cuda_version, '130')

        body = pod_create_body(settings, 'ssh-ed25519 public')
        self.assertEqual(body['image'], f'example.invalid/runtime@{digest}')
        self.assertEqual(
            body['gpu'],
            {
                'id': 'NVIDIA RTX PRO 4500 Blackwell',
                'count': 1,
                'minCudaVersion': '13.0',
                'minRamPerGpu': 32,
                'minVcpuCountPerGpu': 8,
            },
        )
        self.assertEqual(body['disk'], 50)
        self.assertEqual(
            body['mounts'], {'persistent': {'size': 50, 'path': '/workspace'}}
        )
        self.assertEqual(body['ports'], ['22/tcp'])
        self.assertEqual(body['env'], {'PUBLIC_KEY': 'ssh-ed25519 public'})

        generated = create_config(settings, self.config_file.parent)
        client = json.loads(generated.read_text())
        provider = client['provider']['runpod']
        self.assertEqual(client['model'], f'runpod/{model_id}')
        self.assertEqual(
            provider['options']['baseURL'], 'http://127.0.0.1:18000/v1'
        )
        model = provider['models'][model_id]
        self.assertTrue(model['reasoning'])
        self.assertEqual(model['options'], {'reasoningEffort': 'high'})
        self.assertEqual(
            model['variants']['xhigh'], {'reasoningEffort': 'xhigh'}
        )

    def test_muse_glimmer_requires_a_pinned_ssh_runtime(self) -> None:
        for digest in ('', 'latest', 'sha256:abcd'):
            with (
                self.subTest(digest=digest),
                self.assertRaisesRegex(
                    ConfigurationError, 'RUNPOD_MUSE_GLIMMER_IMAGE_DIGEST'
                ),
            ):
                self.parse(
                    {
                        'MODEL': 'muse-glimmer-1.5-nvfp4',
                        'RUNPOD_MUSE_GLIMMER_IMAGE_DIGEST': digest,
                    }
                )

    def test_model_owned_settings_are_rejected(self) -> None:
        cases = {
            'RUNPOD_GPU_TYPE': 'NVIDIA L40S',
            'RUNPOD_ALLOWED_CUDA_VERSIONS': '12.8',
            'RUNPOD_IMAGE': 'example.invalid/unreviewed:latest',
            'VLLM_VERSION': '0.1.0',
        }
        for key, value in cases.items():
            with (
                self.subTest(key=key),
                self.assertRaises(ConfigurationError) as raised,
            ):
                self.parse({key: value})
            self.assertIn(
                f'{key} is selected internally by MODEL',
                raised.exception.errors,
            )

    def test_checked_in_example_resolves_the_profile_image(self) -> None:
        root = Path(__file__).parents[2]
        examples = root / 'python-src/llm_coding/assets/config'
        settings = parse_settings(
            examples / 'config.env.example',
            examples / 'secrets.env.example',
            {'RUNPOD_API_KEY': 'real-test-token'},
        )
        self.assertEqual(
            settings.runpod_image,
            'ghcr.io/danieldube/llm-coder-runtime@'
            'sha256:e5899e0f548aaf2a5c9bab129fe4ded0855c39517214fd99e6e3ff839ab378db',
        )


if __name__ == '__main__':
    unittest.main()

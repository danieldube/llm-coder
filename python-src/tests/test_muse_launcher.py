import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from llm_coding.models import MODEL_SPECS

DOCKER_DIR = Path(__file__).resolve().parents[2] / 'docker'


class MuseLauncherTests(unittest.TestCase):
    def test_validate_cli_requires_launcher_dispatch(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            launcher = root / 'vllm'
            helper = root / 'vllm-python'
            helper.write_text((DOCKER_DIR / 'vllm-python').read_text())
            helper.chmod(0o700)
            validator = (DOCKER_DIR / 'validate-vllm-cli').read_text()
            validator = validator.replace(
                '/usr/local/bin/vllm-python', shlex.quote(str(helper))
            )
            (root / 'fake_cli.py').write_text(
                'def main():\n'
                '    raise RuntimeError("CLI dispatch requires a GPU")\n'
                'value = 42\n'
            )
            metadata = root / 'vllm-0.0.dist-info'
            metadata.mkdir()
            (metadata / 'METADATA').write_text('Name: vllm\nVersion: 0.0\n')
            entry_points = metadata / 'entry_points.txt'
            dispatch = 'from fake_cli import main\nraise SystemExit(main())\n'
            for entry_point, source, expected in (
                ('main', dispatch, 0),
                ('main', 'raise SystemExit(2)\n', 1),
                ('main', 'raise SystemExit(0)\n', 1),
                ('main', 'from fake_cli import main\nmain()\nexit(2)\n', 1),
                ('value', dispatch, 1),
            ):
                with self.subTest(entry_point=entry_point, source=source):
                    launcher.write_text(f'#!{sys.executable}\n{source}')
                    launcher.chmod(0o700)
                    entry_points.write_text(
                        f'[console_scripts]\nvllm = fake_cli:{entry_point}\n'
                    )
                    result = subprocess.run(
                        ['/bin/bash', '-c', validator],
                        env={
                            'PATH': os.pathsep.join((directory, os.defpath)),
                            'PYTHONPATH': directory,
                        },
                        capture_output=True,
                        text=True,
                        timeout=5,
                        check=False,
                    )
                    assert result.returncode == expected, result.stderr

    def test_driver_gate_and_vllm_arguments(self) -> None:
        for driver, status, expected in (
            ('579.99.99', '0', 1),
            ('580.0', '0', 0),
            ('580.65.06', '0', 0),
            ('581.0', '0', 0),
            ('580.0\n580.0', '0', 1),
            ('unknown', '0', 1),
            ('580.0', '1', 1),
        ):
            with self.subTest(driver=driver, status=status):
                self.check_launch(driver, status, expected)

    def check_launch(self, driver: str, status: str, expected: int) -> None:
        spec = MODEL_SPECS['muse-glimmer-1.5-nvfp4']
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            captured = root / 'vllm-args'
            log = root / 'launcher log'
            nvidia_smi = root / 'nvidia-smi'
            nvidia_smi.write_text(
                '#!/bin/bash\n'
                '[[ "$1" == "--query-gpu=driver_version" && '
                '"$2" == "--format=csv,noheader" ]] || exit 2\n'
                'printf "%s\\n" "$DRIVER_VERSION"\n'
                'exit "$DRIVER_STATUS"\n'
            )
            nvidia_smi.chmod(0o700)
            vllm_python = root / 'vllm-python'
            vllm_python.write_text(
                '#!/bin/bash\n'
                '[[ "$#" == 1 && "$1" == "-" ]] || {\n'
                '    echo "Expected only the CUDA probe" >&2\n'
                '    exit 2\n'
                '}\n'
                'cat >/dev/null\n'
            )
            vllm_python.chmod(0o700)
            vllm = root / 'vllm'
            vllm.write_text(
                '#!/bin/bash\n'
                '[[ "$1" == "serve" ]] || exit 2\n'
                'printf "%s\\0" "$HF_HOME" "$@" >"$VLLM_ARGS"\n'
            )
            vllm.chmod(0o700)

            # See ADR 0019 for exercising both launchers without an image.
            serve = root / 'serve-vllm'
            serve_source = (DOCKER_DIR / 'start-vllm.cuda129.sh').read_text()
            vllm_path = '/usr/local/bin/vllm-python'
            assert vllm_path in serve_source
            serve.write_text(
                serve_source.replace(vllm_path, shlex.quote(str(vllm_python)))
            )
            serve.chmod(0o700)
            launcher = (DOCKER_DIR / 'start-vllm.muse-glimmer.sh').read_text()
            serve_path = '/opt/llm-coding/bin/serve-vllm.sh'
            assert serve_path in launcher
            launcher = launcher.replace(serve_path, shlex.quote(str(serve)))
            result = subprocess.run(
                [
                    '/bin/bash',
                    '-c',
                    launcher,
                    'start-vllm',
                    spec.model_id,
                    spec.model_revision,
                    spec.served_model_name,
                    str(spec.context_size),
                    str(spec.gpu_memory_utilization),
                    str(spec.tensor_parallel_size),
                    spec.kv_cache_dtype,
                    'false',
                    'false',
                    str(spec.max_num_seqs),
                    spec.reasoning_parser,
                    spec.tool_call_parser,
                    '8000',
                    str(log),
                ],
                env={
                    'PATH': os.pathsep.join((directory, os.defpath)),
                    'DRIVER_VERSION': driver,
                    'DRIVER_STATUS': status,
                    'VLLM_ARGS': str(captured),
                },
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            diagnostic = log.read_text() if log.exists() else result.stderr
            assert result.returncode == expected, diagnostic
            if expected:
                assert 'driver 580 or newer' in diagnostic
                assert not captured.exists()
                return

            cache, *args = captured.read_text().removesuffix('\0').split('\0')
            assert cache == '/workspace/huggingface'
            assert args[:2] == ['serve', spec.model_id]
            for flag, value in (
                ('--host', '127.0.0.1'),
                ('--revision', spec.model_revision),
                ('--max-model-len', '131072'),
                ('--reasoning-parser', 'muse_glimmer'),
                ('--tool-call-parser', 'muse_glimmer'),
                ('--generation-config', 'auto'),
            ):
                assert args.count(flag) == 1, flag
                assert args[args.index(flag) + 1] == value, flag
            flag = '--speculative-config'
            assert args.count(flag) == 1
            assert json.loads(args[args.index(flag) + 1]) == {
                'method': 'dflash',
                'model': 'meta-models/Muse-Glimmer-1.5-30B-NVFP4-assistant',
                'revision': '29586efd3008f8df8f0c6fd573ec283e3cd85e43',
                'num_speculative_tokens': 15,
            }

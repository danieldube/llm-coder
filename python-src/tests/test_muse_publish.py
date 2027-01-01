import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

WORKFLOW = (
    Path(__file__).resolve().parents[2]
    / '.github/workflows/publish-muse-glimmer-image.yml'
)


class MusePublishTests(unittest.TestCase):
    def test_publishing_job_requires_main(self) -> None:
        workflow = yaml.load(WORKFLOW.read_text(), Loader=yaml.BaseLoader)
        publish = workflow['jobs']['publish']
        assert 'workflow_dispatch' in workflow['on']
        assert publish.get('if') == "github.ref == 'refs/heads/main'"
        guard = publish['steps'][0]['run']
        for ref, expected in (
            ('refs/heads/main', 0),
            ('refs/heads/Main', 1),
            ('refs/heads/feature', 1),
            ('refs/tags/main', 1),
        ):
            with self.subTest(ref=ref):
                result = subprocess.run(
                    ['/bin/bash', '-c', guard],
                    env={'GITHUB_REF': ref},
                    timeout=5,
                    check=False,
                )
                assert result.returncode == expected

    def test_smoke_step_requires_cli_and_idle_startup(self) -> None:
        workflow = yaml.load(WORKFLOW.read_text(), Loader=yaml.BaseLoader)
        smoke = next(
            step['run']
            for step in workflow['jobs']['publish']['steps']
            if step.get('name') == 'Verify SSH startup'
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            docker = root / 'docker'
            docker.write_text(
                '#!/bin/bash\n'
                'case "$1" in\n'
                '  run|rm) exit 0 ;;\n'
                '  port) echo 127.0.0.1:2222 ;;\n'
                '  top)\n'
                '    expected="top muse-glimmer-ssh-test -ww -eo pid,args"\n'
                '    [[ "$*" == "$expected" ]] || exit 2\n'
                '    [[ "$TOP_STATUS" == 0 ]] || exit "$TOP_STATUS"\n'
                '    printf "%s\\n" "PID COMMAND" "101 sshd"'
                ' "102 $PROCESS_ARGS" ;;\n'
                '  *) exit 2 ;;\n'
                'esac\n'
            )
            docker.chmod(0o700)
            ssh = root / 'ssh'
            ssh.write_text(
                '#!/bin/bash\n'
                'if [[ "${!#}" == /usr/local/bin/validate-vllm-cli ]]; then\n'
                '    exit "$CLI_STATUS"\n'
                'fi\n'
                'exit 0\n'
            )
            ssh.chmod(0o700)
            keygen = root / 'ssh-keygen'
            keygen.write_text('#!/bin/bash\ntouch "${!#}.pub"\n')
            keygen.chmod(0o700)

            for process_args, top_status, cli_status, expected in (
                ('sleep infinity', '0', '0', 0),
                ('sleep infinity', '0', '3', 3),
                ('/opt/venv/bin/python -m vllm serve model', '0', '0', 1),
                ('vllm serve model', '0', '0', 1),
                ('python /opt/venv/bin/vllm serve model', '0', '0', 1),
                ('', '1', '0', 1),
            ):
                with self.subTest(
                    process_args=process_args,
                    top_status=top_status,
                    cli_status=cli_status,
                ):
                    result = subprocess.run(
                        ['/bin/bash', '-c', smoke],
                        env={
                            'PATH': os.pathsep.join((directory, os.defpath)),
                            'GITHUB_RUN_ID': 'test',
                            'CANDIDATE': 'image',
                            'TOP_STATUS': top_status,
                            'PROCESS_ARGS': process_args,
                            'CLI_STATUS': cli_status,
                        },
                        capture_output=True,
                        text=True,
                        timeout=5,
                        check=False,
                    )
                    assert result.returncode == expected, result.stderr
                    if top_status != '0':
                        assert 'Could not inspect' in result.stderr
                    elif expected == 1:
                        assert 'vLLM started' in result.stderr

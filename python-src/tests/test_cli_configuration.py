"""Regression coverage for configuration errors reported by CLI commands."""

from __future__ import annotations

import tempfile
import unittest
from importlib.resources import files
from pathlib import Path
from stat import S_IMODE
from unittest.mock import patch

from click.testing import CliRunner
from llm_coding.cli import llm_install, llm_up


class LlmInstallConfigurationTests(unittest.TestCase):
    """Verify fresh installation can be bootstrapped and retried."""

    def test_bootstrap_preserves_dangling_configuration_links(self) -> None:
        for name in ('config.env', 'secrets.env'):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                config_dir = root / 'config' / 'llm-coding'
                config_dir.mkdir(parents=True)
                destination = config_dir / name
                target = root / 'unavailable-mount' / name
                destination.symlink_to(target)
                env = {
                    'XDG_CONFIG_HOME': str(config_dir.parent),
                    'XDG_STATE_HOME': str(root / 'state'),
                    'XDG_DATA_HOME': str(root / 'data'),
                }

                with patch.dict('os.environ', env, clear=True):
                    result = CliRunner().invoke(llm_install)

                assert result.exit_code == 1
                assert destination.is_symlink()
                assert destination.readlink() == target
                assert not target.exists()
                assert str(destination) in result.output
                assert 'unavailable target' in result.output
                assert 'run llm-install again' in result.output

    def test_bootstrap_preserves_file_created_during_template_read(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config_dir = root / 'config' / 'llm-coding'
            destination = config_dir / 'config.env'
            env = {
                'XDG_CONFIG_HOME': str(config_dir.parent),
                'XDG_STATE_HOME': str(root / 'state'),
                'XDG_DATA_HOME': str(root / 'data'),
            }
            settings = '# Settings created by another process\n'

            def read_template(package: str, template: str) -> str:
                if template == 'config.env.example':
                    with destination.open('x') as stream:
                        stream.write(settings)
                return (
                    files('llm_coding.assets')
                    .joinpath(package, template)
                    .read_text(encoding='utf-8')
                )

            with (
                patch.dict('os.environ', env, clear=True),
                patch('llm_coding.runtime._asset_text', read_template),
            ):
                result = CliRunner().invoke(llm_install)

            assert result.exit_code == 1
            assert 'RUNPOD_API_KEY' in result.output
            assert destination.read_text() == settings
            assert list(config_dir.glob('.config.env.*.tmp')) == []

    def test_bootstrap_then_retry_preserves_config_and_installs(self) -> None:
        with (
            tempfile.TemporaryDirectory() as directory,
            patch('llm_coding.runtime.ensure_installed') as install_opencode,
            patch('llm_coding.runtime.ensure_acp_registration') as register,
            patch('llm_coding.runtime.systemd_install') as install_units,
            patch('llm_coding.command.subprocess.run') as run,
        ):
            root = Path(directory)
            key = root / 'test-key'
            key.touch()
            config_dir = root / 'config' / 'llm-coding'
            config_path = config_dir / 'config.env'
            secrets_path = config_dir / 'secrets.env'
            env = {
                'XDG_CONFIG_HOME': str(config_dir.parent),
                'XDG_STATE_HOME': str(root / 'state'),
                'XDG_DATA_HOME': str(root / 'data'),
                'RUNPOD_SSH_KEY': str(key),
            }
            runner = CliRunner()
            with patch.dict('os.environ', env, clear=True):
                result = runner.invoke(llm_install)

            assert result.exit_code == 1
            assert 'Error: Invalid configuration:' in result.output
            assert 'RUNPOD_API_KEY' in result.output
            assert str(config_dir) in result.output
            assert 'run llm-install again' in result.output
            assert 'Traceback' not in result.output
            install_opencode.assert_not_called()
            register.assert_not_called()
            install_units.assert_not_called()
            assert S_IMODE(config_dir.stat().st_mode) == 0o700
            assets = files('llm_coding.assets.config')
            for path in (config_path, secrets_path):
                example = assets.joinpath(f'{path.name}.example')
                assert path.read_bytes() == example.read_bytes()
                assert S_IMODE(path.stat().st_mode) == 0o600

            config_text = config_path.read_text() + '\n# Local settings\n'
            config_path.write_text(config_text)
            secrets_text = 'RUNPOD_API_KEY=synthetic-test-key\n'
            secrets_path.write_text(secrets_text)
            with patch.dict('os.environ', env, clear=True):
                retry = runner.invoke(llm_install)

            assert retry.exit_code == 0, retry.exception
            assert config_path.read_text() == config_text
            assert secrets_path.read_text() == secrets_text
            install_opencode.assert_called_once()
            register.assert_called_once()
            install_units.assert_called_once()
            run.assert_not_called()


class LlmUpConfigurationTests(unittest.TestCase):
    """Verify llm-up presents setup failures without a Python traceback."""

    def test_missing_configuration_files_explain_how_to_recover(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with patch('llm_coding.cli.check_dependencies'):
                result = CliRunner().invoke(
                    llm_up, env={'XDG_CONFIG_HOME': directory}
                )

        assert result.exit_code == 1
        assert 'Missing configuration files' in result.output
        assert 'Create config.env and secrets.env' in result.output
        assert 'Traceback' not in result.output

    def test_invalid_configuration_is_a_click_error(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_dir = Path(directory) / 'llm-coding'
            config_dir.mkdir()
            (config_dir / 'config.env').write_text(
                'RUNPOD_IMAGE_REPOSITORY=\n'
            )
            (config_dir / 'secrets.env').write_text(
                'RUNPOD_API_KEY=test-key\n'
            )
            with patch('llm_coding.cli.check_dependencies'):
                result = CliRunner().invoke(
                    llm_up, env={'XDG_CONFIG_HOME': directory}
                )

        assert result.exit_code == 1
        assert 'Error: Invalid configuration:' in result.output
        assert 'RUNPOD_IMAGE_REPOSITORY is required' in result.output
        assert 'Update the files in' in result.output
        assert 'Traceback' not in result.output


if __name__ == '__main__':
    unittest.main()

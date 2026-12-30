"""Lifecycle orchestration for the on-demand RunPod endpoint."""

import hashlib
import importlib.resources
import json
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import requests

from .command import run_command
from .config import ConfigManager, Settings
from .interfaces import (
    Clock,
    CommandRunner,
    RuntimeState,
    Sleeper,
    SystemdController,
)
from .opencode import (
    ensure_acp_registration,
    ensure_installed,
    remove_acp_registration,
)
from .runpod import (
    RunPodAPIError,
    RunPodClient,
    RunPodEndpoint,
    RunPodPodStoppedError,
    RunPodProtocolError,
    pod_create_body,
)
from .ssh import command as ssh_command
from .ssh import (
    endpoint_pod_id,
    exec_tunnel,
    forget_endpoint_for_replacement,
    is_host_key_mismatch,
    prepare_endpoint,
    public_key_path,
)
from .state import (
    ACTIVATION_FAILURE_FILE,
    ACTIVATION_STATUS_FILE,
    PENDING_POD_CREATE_FILE,
    FileStateStore,
    atomic_write_private,
    lifecycle_lock,
    pending_pod_create,
    pending_pod_create_detail,
)
from .systemd import Systemd
from .systemd import ensure_socket as systemd_ensure_socket
from .systemd import install as systemd_install
from .vllm import VLLMProtocolError, VLLMStatusError, response_model_ids


class PodProvider(Protocol):
    def find_pod_by_name(self, name: str) -> dict[str, Any] | None: ...
    def get_pod(self, pod_id: str) -> dict[str, Any]: ...
    def get_pod_endpoint(
        self, pod_id: str, *, timeout: float = 120
    ) -> RunPodEndpoint | None: ...
    def create_pod(self, pod_config: dict[str, Any]) -> str: ...
    def start_pod(self, pod_id: str) -> None: ...
    def stop_pod(self, pod_id: str) -> None: ...


_REMOTE_FAILURE_PREFIX = 'LLM_CODING_REMOTE_FAILURE='
_REMOTE_FAILURE_MESSAGES = {
    'missing_launcher': (
        'RunPod vLLM startup failed: the selected image has no prebuilt '
        'llm-coding launcher. Set RUNPOD_IMAGE_REPOSITORY to the published '
        'runtime image, then retry llm-up.'
    ),
    'no_cuda': (
        'RunPod vLLM startup failed: the prebuilt runtime cannot access a '
        'CUDA device. Verify the Pod GPU assignment and selected runtime '
        'image, then '
        'retry llm-up.'
    ),
    'vllm_exited': (
        'RunPod vLLM exited before it became ready. Check image and model '
        'compatibility or available GPU memory, then retry llm-up.'
    ),
    'vllm_timeout': (
        'RunPod vLLM did not become ready before VLLM_START_TIMEOUT_SECONDS. '
        'A first model download can take longer; increase that setting or '
        'review /workspace/llm-coding/vllm.log through trusted SSH access.'
    ),
}


def _remote_startup_error(exc: subprocess.CalledProcessError) -> RuntimeError:
    """Translate a safe marker without exposing remote output."""
    stderr = exc.stderr
    if isinstance(stderr, str):
        for line in stderr.splitlines():
            if line.startswith(_REMOTE_FAILURE_PREFIX):
                code = line.removeprefix(_REMOTE_FAILURE_PREFIX)
                message = _REMOTE_FAILURE_MESSAGES.get(code)
                if message is not None:
                    return RuntimeError(message)
    return RuntimeError(
        'RunPod vLLM startup command failed without a diagnostic code. '
        'Verify the selected runtime image is compatible, then retry llm-up.'
    )


@dataclass(frozen=True)
class RuntimeDependencies:
    """Explicit side-effect dependencies for lifecycle orchestration."""

    run: CommandRunner = run_command
    monotonic: Clock = time.monotonic
    sleep: Sleeper = time.sleep
    systemd: SystemdController | None = None

    def systemd_controller(self) -> SystemdController:
        return self.systemd or Systemd(self.run)


def _asset_text(*parts: str) -> str:
    relative = '/'.join(parts)
    if len(parts) != 2:
        raise RuntimeError(f'Invalid packaged resource path: {relative!r}')
    try:
        return importlib.resources.read_text(
            f'llm_coding.assets.{parts[0]}', parts[1], encoding='utf-8'
        )
    except (FileNotFoundError, OSError) as exc:
        raise RuntimeError(
            f'Required packaged resource {relative!r} is missing; reinstall llm-coding'  # noqa: E501
        ) from exc


def _startup_timeout_seconds(config: Settings) -> int:
    return config.startup_timeout_seconds


def _lock_timeout_seconds(config: Settings) -> int:
    """Allow lightweight compatibility settings used by external callers."""
    return getattr(config, 'lifecycle_lock_timeout_seconds', 30)


def _pod_endpoint_or_raise(
    client: PodProvider, pod_id: str, *, timeout: float
) -> RunPodEndpoint | None:
    """Return a pending endpoint unless the Pod has stopped permanently."""
    try:
        return client.get_pod_endpoint(pod_id, timeout=min(120, timeout))
    except RunPodPodStoppedError as exc:
        raise RuntimeError(
            f'{exc}. Inspect the Pod activity in the RunPod console, then '
            'retry llm-up.'
        ) from None


def install_systemd(config: Settings | None = None) -> None:
    systemd_install(config or ConfigManager().load_settings())


def ensure_socket(config: Settings) -> None:
    systemd_ensure_socket(config)


def install(dependencies: RuntimeDependencies | None = None) -> None:
    deps = dependencies or RuntimeDependencies()
    manager = ConfigManager()
    manager.ensure_directories()
    with lifecycle_lock(
        manager.state_dir, 'install', 30, deps.monotonic, deps.sleep
    ):
        for destination, template in (
            (manager.config_file, 'config.env.example'),
            (manager.secrets_file, 'secrets.env.example'),
        ):
            if destination.exists():
                continue
            try:
                atomic_write_private(
                    destination,
                    _asset_text('config', template),
                    create_only=True,
                )
            except FileExistsError:
                if not destination.exists():
                    raise RuntimeError(
                        f'{destination} has an unavailable target. '
                        'Restore the target and run llm-install again.'
                    ) from None
        config = manager.load_settings()
        key = config.runpod_ssh_key
        public_key = public_key_path(key)
        if not key.exists():
            key.parent.mkdir(parents=True, exist_ok=True)
            deps.run(
                [
                    'ssh-keygen',
                    '-q',
                    '-t',
                    'ed25519',
                    '-f',
                    str(key),
                    '-N',
                    '',
                    '-C',
                    'runpod-llm-coding',
                ]
            )
            if not public_key.is_file():
                raise RuntimeError(
                    f'SSH public key was not generated: {public_key}'
                )
        ensure_installed(config, deps.run)
        ensure_acp_registration(config)
        systemd_install(config, deps.systemd_controller())


def _start_pod_or_raise(
    client: PodProvider, pod_id: str, config: Settings
) -> None:
    try:
        client.start_pod(pod_id)
    except RuntimeError as exc:
        if not _is_capacity_error(exc):
            raise
        storage = (
            'This pod uses a detachable network volume, so it can be recreated without losing the volume contents.'  # noqa: E501
            if config.runpod_network_volume_id
            else 'This pod uses pod-local storage (RUNPOD_NETWORK_VOLUME_ID is empty); deleting it can discard the cached model and files in /workspace.'  # noqa: E501
        )
        raise RuntimeError(
            f'RunPod cannot resume pod {pod_id}: its assigned host has no free GPU. '  # noqa: E501
            'Retry llm-up later. If capacity does not return, select an available '  # noqa: E501
            'GPU in RunPod and deliberately replace the persisted pod. '
            + storage
        ) from None


def _is_capacity_error(exc: Exception) -> bool:
    """Return whether a provider failure specifically reports GPU capacity."""
    message = str(exc).lower()
    return (
        'no instances currently available' in message
        or 'not enough free gpus on the host machine' in message
    )


def _unresolved_create(path: Path) -> RuntimeError:
    return RuntimeError(pending_pod_create_detail(path))


def _finish_pod_selection(
    state: RuntimeState,
    pending: Path,
    pod_id: str,
    fingerprint: str,
    replacing: str | None,
    run: CommandRunner,
) -> None:
    if replacing is not None:
        forget_endpoint_for_replacement(state.directory, replacing, run)
    state.write_pod_id(pod_id)
    state.write_pod_spec(fingerprint)
    if state.read_pod_id() != pod_id or state.read_pod_spec() != fingerprint:
        raise _unresolved_create(pending)
    pending.unlink()


def _recover_pod_selection(
    state: RuntimeState,
    client: PodProvider,
    pending: Path,
    run: CommandRunner,
    *,
    shutdown_errors: list[str] | None = None,
) -> dict[str, Any]:
    try:
        intent = json.loads(pending.read_text(encoding='utf-8'))
    except (ValueError, OSError) as exc:
        raise _unresolved_create(pending) from exc
    if not isinstance(intent, dict) or 'replacing' not in intent:
        raise _unresolved_create(pending)
    pod_id = intent.get('pod_id')
    fingerprint = intent.get('fingerprint')
    replacing = intent['replacing']
    if (
        not isinstance(pod_id, str)
        or not pod_id
        or not isinstance(fingerprint, str)
        or not fingerprint
        or (replacing is not None and not isinstance(replacing, str))
        or state.read_pod_id() not in (replacing, pod_id)
    ):
        raise _unresolved_create(pending)
    bound_id = endpoint_pod_id(state.directory)
    if bound_id is not None and bound_id != replacing:
        raise _unresolved_create(pending)
    try:
        pod = client.get_pod(pod_id)
    except (
        RunPodAPIError,
        RunPodProtocolError,
        requests.RequestException,
    ) as exc:
        raise _unresolved_create(pending) from exc
    if pod['id'] != pod_id or pod['name'] != intent.get('name'):
        raise _unresolved_create(pending)
    try:
        _finish_pod_selection(
            state, pending, pod_id, fingerprint, replacing, run
        )
    except (OSError, RuntimeError, ValueError) as exc:
        if shutdown_errors is None:
            raise
        # Shutdown can stop a verified Pod despite local repair. See ADR 0014.
        shutdown_errors.append(
            f'could not repair local selection for RunPod Pod {pod_id} '
            f'({exc}). Retry recovery with {pending}.'
        )
    return pod


def _create_and_select_pod(
    state: FileStateStore,
    client: PodProvider,
    body: dict[str, Any],
    fingerprint: str,
    run: CommandRunner,
    *,
    replacing: str | None = None,
) -> str:
    pending = state.directory / PENDING_POD_CREATE_FILE
    intent = {
        'name': body['name'],
        'replacing': replacing,
        'fingerprint': fingerprint,
    }
    try:
        atomic_write_private(pending, json.dumps(intent), create_only=True)
    except FileExistsError:
        raise _unresolved_create(pending) from None
    try:
        pod_id = client.create_pod(body)
    except RunPodAPIError as exc:
        if exc.status_code in {400, 401, 403, 404, 422, 429}:
            pending.unlink()
            raise
        if _is_capacity_error(exc):
            raise RuntimeError(
                f'{_unresolved_create(pending)} RunPod reported no capacity. '
                'Check availability for RUNPOD_GPU_TYPE and '
                'RUNPOD_CLOUD_TYPE after recovery.'
            ) from None
        raise _unresolved_create(pending) from exc
    except (RunPodProtocolError, requests.RequestException) as exc:
        raise _unresolved_create(pending) from exc
    # Record the confirmed ID before altering the selection. See ADR 0012.
    atomic_write_private(pending, json.dumps({**intent, 'pod_id': pod_id}))
    _finish_pod_selection(state, pending, pod_id, fingerprint, replacing, run)
    return pod_id


def _pod_spec_fingerprint(config: Settings, public_key: str) -> str:
    """Hash every setting that makes an existing Pod unsafe to reuse."""
    value = {
        'cloud_type': config.runpod_cloud_type,
        'container_disk_gb': config.runpod_container_disk_gb,
        'gpu_count': config.runpod_gpu_count,
        'gpu_type': config.runpod_gpu_type,
        'allowed_cuda_versions': config.runpod_allowed_cuda_versions,
        'image': config.runpod_image,
        'min_ram_per_gpu': config.runpod_min_ram_per_gpu,
        'min_vcpu_per_gpu': config.runpod_min_vcpu_per_gpu,
        'model': config.model,
        'model_id': config.model_id,
        'model_revision': config.model_revision,
        'network_volume_id': config.runpod_network_volume_id,
        'ssh_public_key': hashlib.sha256(public_key.encode()).hexdigest(),
        'tensor_parallel_size': config.vllm_tensor_parallel_size,
        'tool_call_parser': config.vllm_tool_call_parser,
        'vllm_cuda_version': config.vllm_cuda_version,
        'vllm_gpu_memory_utilization': config.vllm_gpu_memory_utilization,
        'vllm_version': config.vllm_version,
        'volume_gb': config.runpod_volume_gb,
        'volume_mount_path': str(config.runpod_volume_mount_path),
    }
    if config.runpod_min_cuda_version:
        value['min_cuda_version'] = config.runpod_min_cuda_version
    encoded = json.dumps(value, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _stop_selected_pod(client: PodProvider, pod: dict[str, Any]) -> None:
    if pod['status'] in {'EXITED', 'TERMINATED'}:
        return
    pod_id = str(pod['id'])
    actions = pod.get('actions')
    if not isinstance(actions, list) or 'stop' not in actions:
        raise RuntimeError(
            f'RunPod Pod {pod_id} ({pod["status"]}) does not advertise stop '
            'and may remain allocated. Check RunPod or retry when stop '
            'becomes available.'
        )
    client.stop_pod(pod_id)


def _replace_pod(
    state: FileStateStore,
    client: PodProvider,
    pod: dict[str, Any],
    config: Settings,
    public_key: str,
    run: CommandRunner,
) -> str:
    """Stop an incompatible Pod and select a replacement after creation."""
    body = pod_create_body(config, public_key)
    fingerprint = _pod_spec_fingerprint(config, public_key)
    _stop_selected_pod(client, pod)
    return _create_and_select_pod(
        state, client, body, fingerprint, run, replacing=str(pod['id'])
    )


def _select_pod(
    state: RuntimeState,
    client: PodProvider,
    name: str,
    run: CommandRunner = run_command,
    *,
    shutdown_errors: list[str] | None = None,
) -> dict[str, Any] | None:
    if (pending := pending_pod_create(state.directory)) is not None:
        return _recover_pod_selection(
            state, client, pending, run, shutdown_errors=shutdown_errors
        )
    persisted_id = state.read_pod_id()
    bound_id = endpoint_pod_id(state.directory)
    if bound_id is not None and bound_id != persisted_id:
        raise RuntimeError(
            'Saved SSH endpoint belongs to a different Pod selection. '
            'Verify local Pod identity and SSH trust using '
            'the Pod recovery procedure in docs/configuration.md.'
        )
    if persisted_id:
        try:
            return client.get_pod(persisted_id)
        except RunPodAPIError as exc:
            if exc.status_code != 404:
                raise
            raise RuntimeError(
                f'Saved RunPod Pod {persisted_id} is missing or inaccessible. '
                'Verify the RunPod account and Pod ID before recovering '
                'the local selection. See docs/configuration.md.'
            ) from exc
    pod = client.find_pod_by_name(name)
    if pod is not None:
        state.write_pod_id(str(pod['id']))
    return pod


def _remote_vllm_arguments(config: Settings) -> tuple[str, ...]:
    """Serialize validated settings for the packaged remote launcher."""
    return (
        config.vllm_version,
        config.vllm_cuda_version,
        config.model_id,
        config.model_revision,
        config.served_model_name,
        str(config.context_size),
        str(config.vllm_gpu_memory_utilization),
        str(config.vllm_tensor_parallel_size),
        config.vllm_kv_cache_dtype,
        str(config.vllm_enforce_eager).lower(),
        str(config.vllm_language_model_only).lower(),
        str(config.vllm_max_num_seqs),
        config.vllm_reasoning_parser,
        config.vllm_tool_call_parser,
        str(config.remote_vllm_port),
        str(config.vllm_start_timeout_seconds),
    )


def up(
    dependencies: RuntimeDependencies | None = None,
    provider: PodProvider | None = None,
) -> None:
    deps = dependencies or RuntimeDependencies()
    manager = ConfigManager()
    config = manager.load_settings()
    state = FileStateStore(manager.state_dir)
    with lifecycle_lock(
        manager.state_dir,
        'startup',
        _lock_timeout_seconds(config),
        deps.monotonic,
        deps.sleep,
        state.record_activation_failure,
    ):
        ensure_acp_registration(config)
        public_key_pathname = public_key_path(config.runpod_ssh_key)
        if not public_key_pathname.is_file():
            raise RuntimeError(
                f'SSH public key not found: {public_key_pathname}'
            )
        public_key = public_key_pathname.read_text().strip()
        if not public_key:
            raise RuntimeError(
                f'SSH public key is empty: {public_key_pathname}'
            )
        state.set_activation_status('Checking the RunPod pod')
        client = provider or RunPodClient(config.runpod_api_key)
        pod = _select_pod(state, client, config.runpod_pod_name, deps.run)
        if pod is None:
            state.set_activation_status('Creating a RunPod pod')
            pod_id = _create_and_select_pod(
                state,
                client,
                pod_create_body(config, public_key),
                _pod_spec_fingerprint(config, public_key),
                deps.run,
            )
        else:
            pod_id = str(pod['id'])
            expected_spec = _pod_spec_fingerprint(config, public_key)
            saved_spec = state.read_pod_spec()
            if saved_spec is None:
                raise RuntimeError(
                    f'RunPod pod {pod_id} has no saved specification. '
                    'Verify its configuration in RunPod before adopting or '
                    'replacing it; llm-up will not replace it automatically.'
                )
            if saved_spec != expected_spec:
                state.set_activation_status(
                    'Replacing an incompatible RunPod pod for the selected '
                    'model'
                )
                pod_id = _replace_pod(
                    state, client, pod, config, public_key, deps.run
                )
                pod = None
            if pod is not None and pod.get('status') == 'TERMINATED':
                raise RuntimeError(
                    f'RunPod {pod_id} is TERMINATED; delete it or change RUNPOD_POD_NAME'  # noqa: E501
                )
            if pod is not None and pod.get('status') in {'EXITED', 'ERROR'}:
                state.set_activation_status('Starting the stopped RunPod pod')
                _start_pod_or_raise(client, pod_id, config)
        deadline = deps.monotonic() + config.runpod_start_timeout_seconds
        host: str | None = None
        port: int | None = None
        state.set_activation_status('Waiting for RunPod to expose SSH')
        while (remaining := deadline - deps.monotonic()) > 0:
            pod_endpoint = _pod_endpoint_or_raise(
                client, pod_id, timeout=remaining
            )
            if pod_endpoint is not None and deps.monotonic() < deadline:
                host, port = pod_endpoint.host, pod_endpoint.port
                break
            deps.sleep(max(0, min(5, deadline - deps.monotonic())))
        if not host or not port:
            raise RuntimeError('RunPod did not expose SSH before timeout')
        prepare_endpoint(
            manager.state_dir,
            pod_id,
            host,
            port,
            deps.run,
            state.set_activation_status,
        )
        ssh = ssh_command(config, manager.state_dir, host, port)
        state.set_activation_status('Waiting for the RunPod SSH service')
        while (remaining := deadline - deps.monotonic()) > 0:
            try:
                probe = deps.run(
                    [*ssh, 'true'],
                    check=False,
                    capture_output=True,
                    timeout=remaining,
                )
            except subprocess.TimeoutExpired:
                raise RuntimeError(
                    'SSH did not become available before timeout'
                ) from None
            if probe.returncode == 0 and deps.monotonic() < deadline:
                break
            if is_host_key_mismatch(probe.stderr):
                raise RuntimeError(
                    'SSH host key mismatch at unchanged endpoint '
                    f'[{host}]:{port}; refusing automatic recovery'
                )
            remaining = deadline - deps.monotonic()
            if remaining <= 0:
                continue
            pod_endpoint = _pod_endpoint_or_raise(
                client, pod_id, timeout=remaining
            )
            if pod_endpoint is not None and (
                pod_endpoint.host,
                pod_endpoint.port,
            ) != (host, port):
                new_host, new_port = pod_endpoint.host, pod_endpoint.port
                prepare_endpoint(
                    manager.state_dir,
                    pod_id,
                    new_host,
                    new_port,
                    deps.run,
                    state.set_activation_status,
                )
                host, port = new_host, new_port
                ssh = ssh_command(config, manager.state_dir, host, port)
            deps.sleep(max(0, min(5, deadline - deps.monotonic())))
        else:
            raise RuntimeError('SSH did not become available before timeout')
        state.set_activation_status(
            'Preparing vLLM on RunPod (first start can take several minutes)'
        )
        try:
            deps.run(
                [
                    *ssh,
                    'bash',
                    '-s',
                    '--',
                    *_remote_vllm_arguments(config),
                ],
                capture_output=True,
                input=_asset_text('remote', 'ensure-vllm.sh'),
            )
        except subprocess.CalledProcessError as exc:
            raise _remote_startup_error(exc) from None
        (manager.state_dir / 'runtime.env').write_text(
            f'SSH_HOST={host}\nSSH_PORT={port}\nSSH_KEY={config.runpod_ssh_key}\n'
        )
        state.set_activation_status('Starting the local SSH tunnel')
        deps.systemd_controller().run('restart', 'llm-coding-tunnel.service')
        deadline = deps.monotonic() + 60
        endpoint = f'http://127.0.0.1:{config.local_tunnel_port}/v1/models'
        state.set_activation_status('Verifying vLLM through the SSH tunnel')
        response_error: VLLMProtocolError | VLLMStatusError | None = None
        while deps.monotonic() < deadline:
            try:
                response = requests.get(endpoint, timeout=2)
                model_ids = response_model_ids(response)
                response_error = None
                if config.served_model_name in model_ids:
                    state.set_activation_status('Runtime ready')
                    state.clear_activation_failure()
                    return
            except (VLLMProtocolError, VLLMStatusError) as exc:
                # vLLM can briefly return an incomplete response while it is
                # becoming ready. Retry, but preserve the last response error
                # across later transport failures for the timeout diagnostic.
                response_error = exc
            except requests.RequestException:
                pass
            deps.sleep(2)
        if response_error is not None:
            error_kind = (
                'unsuccessful'
                if isinstance(response_error, VLLMStatusError)
                else 'malformed'
            )
            raise RuntimeError(
                f'SSH tunnel returned {error_kind} vLLM responses: '
                f'{response_error}'
            ) from None
        raise RuntimeError('SSH tunnel did not become healthy')


def down(
    dependencies: RuntimeDependencies | None = None,
    provider: PodProvider | None = None,
) -> None:
    deps = dependencies or RuntimeDependencies()
    manager = ConfigManager()
    config = manager.load_settings()
    state = FileStateStore(manager.state_dir)
    errors: list[str] = []
    with lifecycle_lock(
        manager.state_dir,
        'shutdown',
        _lock_timeout_seconds(config),
        deps.monotonic,
        deps.sleep,
    ):
        try:
            result = deps.systemd_controller().run(
                'stop', 'llm-coding-tunnel.service', check=False
            )
            if result.returncode:
                detail = (
                    (result.stderr or result.stdout or 'unknown systemd error')
                    .strip()
                    .splitlines()[-1]
                )
                errors.append(f'could not stop the SSH tunnel ({detail})')
        except OSError as exc:
            errors.append(f'could not stop the SSH tunnel ({exc})')
        try:
            client = provider or RunPodClient(config.runpod_api_key)
            pod = _select_pod(
                state,
                client,
                config.runpod_pod_name,
                deps.run,
                shutdown_errors=errors,
            )
            if pod is not None:
                _stop_selected_pod(client, pod)
        except (
            OSError,
            requests.RequestException,
            RuntimeError,
            ValueError,
        ) as exc:
            errors.append(
                f'could not stop RunPod pod {config.runpod_pod_name} ({exc})'
            )
        for name in (
            'runtime.env',
            ACTIVATION_FAILURE_FILE,
            ACTIVATION_STATUS_FILE,
        ):
            try:
                (manager.state_dir / name).unlink(missing_ok=True)
            except OSError as exc:
                errors.append(
                    f'could not remove {manager.state_dir / name} ({exc})'
                )
    if errors:
        raise RuntimeError('Shutdown incomplete: ' + '; '.join(errors))


def remove_integration(
    dependencies: RuntimeDependencies | None = None,
) -> None:
    deps = dependencies or RuntimeDependencies()
    manager = ConfigManager()
    config = manager.load_settings()
    errors: list[str] = []
    with lifecycle_lock(
        manager.state_dir,
        'uninstall',
        _lock_timeout_seconds(config),
        deps.monotonic,
        deps.sleep,
    ):
        try:
            (manager.state_dir / 'opencode.json').unlink(missing_ok=True)
        except OSError as exc:
            errors.append(f'could not remove OpenCode configuration ({exc})')
        try:
            remove_acp_registration(config)
        except RuntimeError as exc:
            errors.append(str(exc))
    if errors:
        raise RuntimeError(
            'Integration removal incomplete: ' + '; '.join(errors)
        )


def tunnel(dependencies: RuntimeDependencies | None = None) -> None:
    manager = ConfigManager()
    values = dict(
        line.split('=', 1)
        for line in (manager.state_dir / 'runtime.env')
        .read_text()
        .splitlines()
        if '=' in line
    )
    exec_tunnel(
        manager.load_settings(),
        manager.state_dir,
        values['SSH_HOST'],
        int(values['SSH_PORT']),
    )


def main() -> None:
    commands: dict[str, Callable[[], None]] = {
        'up': up,
        'down': down,
        'tunnel': tunnel,
        'install': install,
        'remove-integration': remove_integration,
    }
    if len(sys.argv) == 2 and sys.argv[1] in {'-h', '--help'}:
        print(f'Usage: {Path(sys.argv[0]).name} {{{", ".join(commands)}}}')
        return
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        raise SystemExit(
            f'Usage: {Path(sys.argv[0]).name} {{{", ".join(commands)}}}'
        )
    try:
        commands[sys.argv[1]]()
    except (OSError, RuntimeError, requests.RequestException) as exc:
        raise SystemExit(f'{Path(sys.argv[0]).name}: {exc}') from None


if __name__ == '__main__':
    main()

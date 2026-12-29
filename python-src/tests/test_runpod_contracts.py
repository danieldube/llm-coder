"""Contract and persisted-identity tests for the RunPod runtime."""

# ruff: noqa: PT009, PT027

import stat
import tempfile
import unittest
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch

import requests
from llm_coding import runtime
from llm_coding.config import Settings
from llm_coding.runpod import (
    RunPodAPIError,
    RunPodClient,
    RunPodProtocolError,
    pod_create_body,
)
from llm_coding.ssh import prepare_endpoint
from llm_coding.state import FileStateStore


def _pod(pod_id: str = 'pod-1', name: str = 'model') -> dict[str, str]:
    return {'id': pod_id, 'name': name, 'status': 'RUNNING'}


def _settings(root: Path) -> Settings:
    return Settings(
        runpod_api_key='key',
        runpod_ssh_key=root / 'id_ed25519',
        runpod_pod_name='model',
        runpod_image='image',
        runpod_gpu_type='gpu',
    )


def _response(payload: object, status: int = 200) -> MagicMock:
    response = MagicMock()
    response.status_code = status
    response.json.return_value = payload
    if status >= 400:
        response.raise_for_status.side_effect = requests.HTTPError(str(status))
    return response


def _page(
    *pods: dict[str, str], cursor: str | None = None
) -> dict[str, object]:
    return {
        'pods': list(pods),
        'pagination': {
            'nextCursor': cursor,
            'hasNextPage': cursor is not None,
        },
    }


class TestRunPodContracts(unittest.TestCase):
    def setUp(self) -> None:
        self.transport = MagicMock()
        self.client = RunPodClient('test-token', transport=self.transport)

    def test_create_sends_v2_request_with_explicit_storage(self) -> None:
        settings = replace(
            _settings(Path('/tmp')),
            runpod_container_registry_auth_id='registry-1',
            runpod_allowed_cuda_versions=('12.9', '13.0'),
        )
        expected: dict[str, object] = {
            'name': 'model',
            'image': 'image',
            'cloud': 'SECURE',
            'gpu': {
                'id': 'gpu',
                'count': 1,
                'allowedCudaVersions': ['12.9', '13.0'],
                'minRamPerGpu': 48,
                'minVcpuCountPerGpu': 8,
            },
            'disk': 40,
            'mounts': {'persistent': {'size': 100, 'path': '/workspace'}},
            'ports': ['22/tcp'],
            'env': {'PUBLIC_KEY': 'ssh-ed25519 public'},
            'registry': 'registry-1',
        }
        for volume_id in ('', 'volume-1'):
            with self.subTest(volume_id=volume_id):
                config = replace(settings, runpod_network_volume_id=volume_id)
                if volume_id:
                    expected['mounts'] = {
                        'network': [
                            {'volumeId': volume_id, 'path': '/workspace'}
                        ]
                    }
                self.transport.return_value = _response(
                    {**_pod(), 'status': 'PROVISIONING'}, 201
                )
                pod_id = self.client.create_pod(
                    pod_create_body(config, 'ssh-ed25519 public')
                )
                self.assertEqual(pod_id, 'pod-1')
                args, kwargs = self.transport.call_args
                self.assertEqual(
                    args, ('POST', 'https://api.runpod.io/v2/pods')
                )
                self.assertEqual(kwargs['json'], expected)
                self.assertEqual(
                    kwargs['headers']['Authorization'], 'Bearer test-token'
                )

    def test_v2_volume_minimum_applies_only_to_local_disk_creation(
        self,
    ) -> None:
        config = replace(_settings(Path('/tmp')), runpod_volume_gb=9)
        with self.assertRaisesRegex(ValueError, 'RUNPOD_VOLUME_GB'):
            pod_create_body(config, 'ssh-ed25519 public')

    def test_pagination_checks_every_page_for_exact_name(self) -> None:
        self.transport.side_effect = [
            _response(_page(_pod('other', 'model-old'), cursor='a+/=&')),
            _response(_page(_pod())),
        ]
        self.assertEqual(self.client.find_pod_by_name('model'), _pod())
        self.assertEqual(
            self.transport.call_args.args,
            ('GET', 'https://api.runpod.io/v2/pods?cursor=a%2B%2F%3D%26'),
        )
        self.assertEqual(self.transport.call_count, 2)

    def test_duplicate_names_on_different_pages_fail_closed(self) -> None:
        self.transport.side_effect = [
            _response(_page(_pod(), cursor='next')),
            _response(_page(_pod('pod-2'))),
        ]
        with self.assertRaisesRegex(ValueError, 'More than one'):
            self.client.find_pod_by_name('model')

    def test_list_rejects_malformed_pages_and_repeated_cursors(self) -> None:
        cases = (
            [_response([])],
            [_response({'pods': []})],
            [_response({**_page(), 'pods': [{'id': 'pod-1'}]})],
            [_response({**_page(), 'pagination': {'hasNextPage': True}})],
            [_response(_page(cursor='repeat'))] * 2,
        )
        for responses in cases:
            with self.subTest(responses=responses):
                self.transport.side_effect = responses
                with self.assertRaises(RunPodProtocolError):
                    self.client.get_pods()

    def test_empty_page_is_valid(self) -> None:
        self.transport.return_value = _response(_page())
        self.assertEqual(self.client.get_pods(), [])

    def test_invalid_json_is_not_translated_to_an_empty_result(self) -> None:
        response = _response(None)
        response.json.side_effect = ValueError('bad JSON')
        self.transport.return_value = response
        with self.assertRaisesRegex(RunPodProtocolError, 'invalid JSON'):
            self.client.get_pods()

    def test_problem_status_and_redacted_detail_are_reported(self) -> None:
        for status in (401, 403, 404, 422, 503):
            with self.subTest(status=status):
                self.transport.return_value = _response(
                    {
                        'title': 'Error',
                        'status': status,
                        'detail': 'Unavailable: test-token',
                    },
                    status,
                )
                with self.assertRaises(RunPodAPIError) as raised:
                    self.client.get_pod('pod-1')
                self.assertEqual(raised.exception.status_code, status)
                self.assertIn('Unavailable: [redacted]', str(raised.exception))

    def test_malformed_404_does_not_authorize_replacement(self) -> None:
        for payload in ('not found', {'title': 'Not Found', 'status': 404}):
            with self.subTest(payload=payload):
                self.transport.return_value = _response(payload, 404)
                with self.assertRaises(RunPodProtocolError):
                    self.client.get_pod('pod-1')

    def test_start_and_stop_use_action_endpoint(self) -> None:
        for action, method, status in (
            ('start', self.client.start_pod, 'STARTING'),
            ('stop', self.client.stop_pod, 'EXITED'),
        ):
            with self.subTest(action=action):
                self.transport.return_value = _response(
                    {**_pod(), 'status': status}
                )
                method('pod-1')
                args, kwargs = self.transport.call_args
                self.assertEqual(
                    args,
                    ('POST', 'https://api.runpod.io/v2/pods/pod-1/action'),
                )
                self.assertEqual(kwargs['json'], {'action': action})

    def test_object_endpoints_validate_their_specific_contracts(self) -> None:
        cases: tuple[tuple[Callable[[], object], object, int], ...] = (
            (lambda: self.client.create_pod({}), [], 201),
            (lambda: self.client.create_pod({}), _pod(), 202),
            (lambda: self.client.get_pod('pod-1'), _pod('another'), 200),
            (lambda: self.client.start_pod('pod-1'), {}, 200),
            (lambda: self.client.stop_pod('pod-1'), _pod('another'), 200),
            (lambda: self.client.stop_pod('pod-1'), None, 204),
        )
        for method, payload, status in cases:
            with self.subTest(method=method, payload=payload, status=status):
                self.transport.return_value = _response(payload, status)
                with self.assertRaises(RunPodProtocolError):
                    method()

    def test_waits_for_direct_ssh_even_after_running(self) -> None:
        proxy = {'host': 'ssh.runpod.io', 'port': 22}
        for ssh in (None, {}, {'proxy': proxy, 'direct': None}):
            with self.subTest(ssh=ssh):
                self.transport.return_value = _response({**_pod(), 'ssh': ssh})
                self.assertIsNone(self.client.get_pod_endpoint('pod-1'))

    def test_ssh_endpoint_uses_address_components_only(self) -> None:
        direct = {
            'host': '203.0.113.1',
            'port': 22022,
            'username': 'root',
            'command': 'ssh -o StrictHostKeyChecking=no root@203.0.113.1',
        }
        self.transport.return_value = _response(
            {**_pod(), 'ssh': {'direct': direct}}
        )
        endpoint = self.client.get_pod_endpoint('pod-1', timeout=1.5)
        assert endpoint is not None
        self.assertEqual(
            (endpoint.host, endpoint.port), ('203.0.113.1', 22022)
        )
        self.assertEqual(self.transport.call_args.kwargs['timeout'], 1.5)

    def test_ssh_endpoint_rejects_malformed_metadata(self) -> None:
        for ssh in (
            [],
            {'direct': []},
            {'direct': {}},
            *(
                {'direct': {'host': host, 'port': 22022}}
                for host in ('', [], True, '-options', 'host\nother')
            ),
            *(
                {'direct': {'host': '203.0.113.1', 'port': port}}
                for port in (None, '22022', True, 0, 65536, -1)
            ),
        ):
            with self.subTest(ssh=ssh):
                self.transport.return_value = _response({**_pod(), 'ssh': ssh})
                with self.assertRaises(RunPodProtocolError):
                    self.client.get_pod_endpoint('pod-1')

    def test_ssh_polling_fails_on_terminal_states(self) -> None:
        for status in ('EXITED', 'ERROR', 'TERMINATED'):
            with self.subTest(status=status):
                self.transport.return_value = _response(
                    {**_pod(), 'status': status}
                )
                with self.assertRaisesRegex(
                    RuntimeError,
                    'Inspect the Pod activity in the RunPod console',
                ):
                    runtime._pod_endpoint_or_raise(
                        self.client, 'pod-1', timeout=5
                    )


class TestPersistedPodIdentity(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.manager = MagicMock()
        self.manager.state_dir = Path(self.temporary.name)
        self.state = FileStateStore(self.manager.state_dir)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_repeated_selection_uses_id_without_name_lookup(self) -> None:
        client = MagicMock()
        client.find_pod_by_name.return_value = _pod()
        self.assertEqual(
            runtime._select_pod(self.state, client, 'model', MagicMock()),
            _pod(),
        )
        client.get_pod.return_value = _pod()
        self.assertEqual(
            runtime._select_pod(self.state, client, 'model', MagicMock()),
            _pod(),
        )
        client.find_pod_by_name.assert_called_once_with('model')
        self.assertEqual(client.get_pod.call_count, 1)
        state = self.manager.state_dir / 'runtime.pod-id'
        self.assertEqual(state.read_text(), 'pod-1\n')
        self.assertEqual(stat.S_IMODE(state.stat().st_mode), 0o600)

    def test_ambiguous_initial_adoption_fails_closed(self) -> None:
        client = MagicMock()
        client.find_pod_by_name.side_effect = ValueError('ambiguous')
        with self.assertRaisesRegex(ValueError, 'ambiguous'):
            runtime._select_pod(self.state, client, 'model', MagicMock())
        self.assertFalse((self.manager.state_dir / 'runtime.pod-id').exists())

    def test_failed_atomic_write_removes_temporary_state(self) -> None:
        with (
            patch(
                'llm_coding.state.os.replace',
                side_effect=OSError('disk error'),
            ),
            self.assertRaisesRegex(RuntimeError, 'Cannot persist'),
        ):
            self.state.write_pod_id('pod-1')

        self.assertEqual(
            list(self.manager.state_dir.glob('.runtime.pod-id.*.tmp')), []
        )

    def test_api_or_protocol_failure_does_not_fall_back_to_name(self) -> None:
        self.state.write_pod_id('pod-1')
        for error in (
            RunPodAPIError('unavailable', 503),
            RunPodProtocolError('wrong shape'),
        ):
            client = MagicMock()
            client.get_pod.side_effect = error
            with self.subTest(error=error), self.assertRaises(type(error)):
                runtime._select_pod(self.state, client, 'model', MagicMock())
            client.find_pod_by_name.assert_not_called()

    def test_missing_persisted_pod_allows_deliberate_replacement(self) -> None:
        self.state.write_pod_id('gone')
        self.state.write_pod_spec('old-specification')
        runner = MagicMock(return_value=SimpleNamespace(returncode=0))
        prepare_endpoint(
            self.manager.state_dir,
            'gone',
            'host-a',
            22,
            runner,
            MagicMock(),
        )
        replacement = _pod('replacement')
        client = MagicMock()
        client.get_pod.side_effect = RunPodAPIError('not found', 404)
        client.find_pod_by_name.return_value = replacement
        self.assertEqual(
            runtime._select_pod(self.state, client, 'model', runner),
            replacement,
        )
        self.assertEqual(
            (self.manager.state_dir / 'runtime.pod-id').read_text(),
            'replacement\n',
        )
        self.assertFalse(
            (self.manager.state_dir / 'runtime.ssh-endpoint.json').exists()
        )
        self.assertIsNone(self.state.read_pod_spec())

    def test_replacement_clears_stale_endpoint_after_old_pod_404(self) -> None:
        runner = MagicMock(return_value=SimpleNamespace(returncode=0))
        prepare_endpoint(
            self.manager.state_dir,
            'deleted-pod',
            'host-a',
            22,
            runner,
            MagicMock(),
        )
        client = MagicMock()
        client.get_pod.side_effect = RunPodAPIError('not found', 404)
        runtime._forget_endpoint_after_confirmed_replacement(
            self.state, client, 'replacement', runner
        )
        self.assertFalse(
            (self.manager.state_dir / 'runtime.ssh-endpoint.json').exists()
        )
        client.get_pod.assert_called_once_with('deleted-pod')

    def test_replacement_clears_chained_stale_pod_state(self) -> None:
        self.state.write_pod_id('first-deleted-pod')
        runner = MagicMock(return_value=SimpleNamespace(returncode=0))
        prepare_endpoint(
            self.manager.state_dir,
            'second-deleted-pod',
            'host-a',
            22,
            runner,
            MagicMock(),
        )
        client = MagicMock()
        client.get_pod.side_effect = [
            RunPodAPIError('not found', 404),
            RunPodAPIError('not found', 404),
        ]
        client.find_pod_by_name.return_value = _pod('replacement')
        self.assertEqual(
            runtime._select_pod(self.state, client, 'model', runner),
            _pod('replacement'),
        )
        self.assertEqual(
            (self.manager.state_dir / 'runtime.pod-id').read_text(),
            'replacement\n',
        )
        self.assertFalse(
            (self.manager.state_dir / 'runtime.ssh-endpoint.json').exists()
        )
        self.assertEqual(
            client.get_pod.call_args_list,
            [
                call('first-deleted-pod'),
                call('second-deleted-pod'),
            ],
        )

    def test_v2_resumes_saved_pod_and_stops_it_with_storage_intact(
        self,
    ) -> None:
        config = replace(
            _settings(self.manager.state_dir),
            runpod_network_volume_id='volume-1',
            served_model_name='test-model',
            runpod_start_timeout_seconds=8,
        )
        self.manager.load_settings.return_value = config
        (self.manager.state_dir / 'id_ed25519.pub').write_text(
            'ssh-ed25519 public\n'
        )
        self.state.write_pod_id('pod-1')
        legacy_fingerprint = (
            'a5f5ca1af67a7348606830601695be679a75b947153b190aba565373a4c8a9b0'
        )
        self.state.write_pod_spec(legacy_fingerprint)
        stopped = {
            **_pod(),
            'status': 'EXITED',
            'mounts': {
                'network': [{'volumeId': 'volume-1', 'path': '/workspace'}]
            },
            'ssh': {'direct': None},
        }
        pending = {**stopped, 'status': 'RUNNING'}
        running = {
            **pending,
            'ssh': {'direct': {'host': '203.0.113.1', 'port': 22022}},
        }
        transport = MagicMock(
            side_effect=[
                _response(stopped),
                _response({**stopped, 'status': 'STARTING'}),
                _response(pending),
                _response(running),
                _response(running),
                _response(stopped),
            ]
        )
        client = RunPodClient('test-token', transport=transport)
        runner = MagicMock(return_value=SimpleNamespace(returncode=0))
        systemctl = MagicMock(return_value=SimpleNamespace(returncode=0))
        elapsed = 0.0

        def monotonic() -> float:
            return elapsed

        def sleep(seconds: float) -> None:
            nonlocal elapsed
            elapsed += seconds

        deps = runtime.RuntimeDependencies(
            run=runner,
            systemd=SimpleNamespace(run=systemctl),
            monotonic=monotonic,
            sleep=sleep,
        )
        with (
            patch.object(runtime, 'ConfigManager', return_value=self.manager),
            patch.object(runtime, 'ensure_acp_registration'),
            patch(
                'llm_coding.runtime.requests.get',
                return_value=_response({'data': [{'id': 'test-model'}]}),
            ),
        ):
            runtime.up(deps, provider=client)
            runtime.down(deps, provider=client)

        self.assertEqual(self.state.read_pod_id(), 'pod-1')
        self.assertEqual(self.state.read_pod_spec(), legacy_fingerprint)
        base = 'https://api.runpod.io/v2/pods/pod-1'
        self.assertEqual(
            [request.args for request in transport.call_args_list],
            [
                ('GET', base),
                ('POST', base + '/action'),
                ('GET', base),
                ('GET', base),
                ('GET', base),
                ('POST', base + '/action'),
            ],
        )
        self.assertEqual(
            [request.kwargs['json'] for request in transport.call_args_list],
            [None, {'action': 'start'}, None, None, None, {'action': 'stop'}],
        )
        self.assertEqual(transport.call_args_list[3].kwargs['timeout'], 3)
        self.assertEqual(elapsed, 5)

    def test_down_stops_persisted_pod_and_retains_identity(self) -> None:
        self.state.write_pod_id('pod-1')
        self.manager.load_settings.return_value = _settings(
            self.manager.state_dir
        )
        client = MagicMock()
        client.get_pod.return_value = _pod()
        systemctl = MagicMock()
        systemctl.return_value.returncode = 0
        with (
            patch.object(runtime, 'ConfigManager', return_value=self.manager),
            patch.object(runtime, 'RunPodClient', return_value=client),
            patch(
                'llm_coding.runtime.Path.home',
                return_value=self.manager.state_dir / 'home',
            ),
        ):
            runtime.down(
                runtime.RuntimeDependencies(
                    systemd=SimpleNamespace(run=systemctl)
                ),
                provider=client,
            )
        client.get_pod.assert_called_once_with('pod-1')
        client.find_pod_by_name.assert_not_called()
        client.stop_pod.assert_called_once_with('pod-1')
        self.assertEqual(
            (self.manager.state_dir / 'runtime.pod-id').read_text(),
            'pod-1\n',
        )

    def test_incompatible_pod_is_stopped_and_replaced(self) -> None:
        config = _settings(self.manager.state_dir)
        client = MagicMock()
        client.create_pod.return_value = 'replacement'

        replacement = runtime._replace_pod(
            self.state,
            client,
            _pod('old'),
            config,
            'ssh-ed25519 public',
            MagicMock(),
        )

        self.assertEqual(replacement, 'replacement')
        client.stop_pod.assert_called_once_with('old')
        self.assertEqual(
            (self.manager.state_dir / 'runtime.pod-id').read_text(),
            'replacement\n',
        )
        self.assertIsNotNone(self.state.read_pod_spec())

    def test_host_filter_change_invalidates_pod_identity(self) -> None:
        config = _settings(self.manager.state_dir)
        filtered = replace(
            config, runpod_allowed_cuda_versions=('12.9', '13.0')
        )
        self.assertNotEqual(
            runtime._pod_spec_fingerprint(config, 'ssh-ed25519 public'),
            runtime._pod_spec_fingerprint(filtered, 'ssh-ed25519 public'),
        )

    def test_failed_create_adopts_pod_visible_after_response(self) -> None:
        config = _settings(self.manager.state_dir)
        client = MagicMock()
        client.create_pod.side_effect = RunPodAPIError(
            'no instances currently available', 500
        )
        client.find_pod_by_name.return_value = _pod('created')

        self.assertEqual(
            runtime._create_or_reconcile_pod(
                client, config, 'ssh-ed25519 public'
            ),
            'created',
        )
        client.find_pod_by_name.assert_called_once_with('model')

    def test_lost_create_response_reconciles_using_all_v2_pages(self) -> None:
        transport = MagicMock(
            side_effect=[
                requests.ConnectionError('connection reset'),
                _response(_page(_pod('other', 'model-old'), cursor='next')),
                _response(_page(_pod('created'))),
            ]
        )
        pod_id = runtime._create_or_reconcile_pod(
            RunPodClient('test-token', transport=transport),
            _settings(self.manager.state_dir),
            'ssh-ed25519 public',
        )
        self.assertEqual(pod_id, 'created')
        self.assertEqual(
            [request.args[0] for request in transport.call_args_list],
            ['POST', 'GET', 'GET'],
        )

    def test_failed_create_without_pod_preserves_capacity_error(self) -> None:
        client = MagicMock()
        client.create_pod.side_effect = RunPodAPIError(
            'no instances currently available', 500
        )
        client.find_pod_by_name.return_value = None

        with self.assertRaisesRegex(RuntimeError, 'Retry llm-up later'):
            runtime._create_or_reconcile_pod(
                client,
                _settings(self.manager.state_dir),
                'ssh-ed25519 public',
            )

    def test_failed_create_with_duplicate_names_fails_closed(self) -> None:
        client = MagicMock()
        client.create_pod.side_effect = RunPodAPIError('failed', 500)
        client.find_pod_by_name.side_effect = ValueError('ambiguous')

        with self.assertRaisesRegex(ValueError, 'ambiguous'):
            runtime._create_or_reconcile_pod(
                client,
                _settings(self.manager.state_dir),
                'ssh-ed25519 public',
            )

    def test_adopted_pod_without_spec_is_not_replaced(self) -> None:
        config = _settings(self.manager.state_dir)
        (self.manager.state_dir / 'id_ed25519.pub').write_text(
            'ssh-ed25519 public\n'
        )
        self.manager.load_settings.return_value = config
        client = MagicMock()
        client.find_pod_by_name.return_value = _pod('existing')

        with (
            patch.object(runtime, 'ConfigManager', return_value=self.manager),
            patch('llm_coding.runtime.ensure_acp_registration'),
            self.assertRaisesRegex(RuntimeError, 'no saved specification'),
        ):
            runtime.up(provider=client)

        client.stop_pod.assert_not_called()
        client.create_pod.assert_not_called()
        self.assertEqual(self.state.read_pod_id(), 'existing')


if __name__ == '__main__':
    unittest.main()

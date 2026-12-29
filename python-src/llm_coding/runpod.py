"""Typed RunPod provider requests and response validation."""

import re
from dataclasses import dataclass
from ipaddress import ip_address
from typing import Any
from urllib.parse import urlencode

import requests

from .config import Settings
from .interfaces import HTTPTransport

POD_STATUSES = {
    'PROVISIONING',
    'STARTING',
    'RUNNING',
    'EXITED',
    'ERROR',
    'TERMINATED',
}


class RunPodProtocolError(RuntimeError):
    """Raised when RunPod returns JSON that violates an endpoint contract."""


class RunPodAPIError(RuntimeError):
    """Raised when RunPod returns an unsuccessful HTTP response."""

    def __init__(self, message: str, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


class RunPodPodStoppedError(RuntimeError):
    """Raised when a Pod stops before its requested SSH endpoint exists."""


@dataclass(frozen=True)
class RunPodEndpoint:
    """A validated public endpoint exposed by a RunPod pod."""

    host: str
    port: int


class RunPodClient:
    """Validate all interactions with the RunPod REST API."""

    def __init__(
        self, api_key: str, transport: HTTPTransport | None = None
    ) -> None:
        self.api_key = api_key
        self.base_url = 'https://api.runpod.io/v2'
        self._transport = transport

    def _make_request(
        self,
        method: str,
        path: str,
        data: dict[str, Any] | None = None,
        *,
        expected_status: int = 200,
        timeout: float = 120,
    ) -> dict[str, Any]:
        transport = self._transport or requests.request
        response = transport(
            method,
            f'{self.base_url}{path}',
            headers={
                'Authorization': f'Bearer {self.api_key}',
                'Content-Type': 'application/json',
            },
            json=data,
            timeout=timeout,
        )
        try:
            response.raise_for_status()
        except requests.HTTPError as exc:
            try:
                problem = response.json()
            except ValueError:
                problem = None
            if (
                isinstance(problem, dict)
                and problem.get('status') == response.status_code
                and isinstance(problem.get('title'), str)
                and isinstance(problem.get('detail'), str)
            ):
                detail = problem['detail'] or problem['title']
                if self.api_key:
                    detail = detail.replace(self.api_key, '[redacted]')
            else:
                if response.status_code == 404:
                    raise RunPodProtocolError(
                        f'RunPod API {method} {path} returned an invalid '
                        '404 problem response'
                    ) from exc
                detail = ''
            suffix = f': {detail}' if detail else ''
            raise RunPodAPIError(
                f'RunPod API {method} {path} failed with HTTP '
                f'{response.status_code}{suffix}',
                response.status_code,
            ) from exc
        if response.status_code != expected_status:
            raise RunPodProtocolError(
                f'RunPod API {method} {path} returned HTTP '
                f'{response.status_code}; expected HTTP {expected_status}'
            )
        try:
            result = response.json()
        except ValueError as exc:
            raise RunPodProtocolError(
                f'RunPod API {method} {path} returned invalid JSON'
            ) from exc
        if not isinstance(result, dict):
            raise RunPodProtocolError(
                f'RunPod API {method} {path} returned '
                f'{type(result).__name__}; expected an object'
            )
        return result

    @staticmethod
    def _validate_pod(value: Any, endpoint: str) -> dict[str, Any]:
        if not isinstance(value, dict):
            raise RunPodProtocolError(
                f'RunPod API {endpoint} returned a pod that is not an object'
            )
        for field in ('id', 'name'):
            if (
                not isinstance(value.get(field), str)
                or not value[field].strip()
            ):
                raise RunPodProtocolError(
                    f'RunPod API {endpoint} returned a pod without a valid '
                    f'{field}'
                )
        status = value.get('status')
        if not isinstance(status, str) or status not in POD_STATUSES:
            raise RunPodProtocolError(
                f'RunPod API {endpoint} returned an invalid pod status'
            )
        return value

    def get_pods(self) -> list[dict[str, Any]]:
        pods: list[dict[str, Any]] = []
        path = '/pods'
        seen_cursors: set[str] = set()
        while True:
            payload = self._make_request('GET', path)
            items = payload.get('pods')
            page = payload.get('pagination')
            if not isinstance(items, list) or not isinstance(page, dict):
                raise RunPodProtocolError(
                    'RunPod API GET /pods returned an invalid page'
                )
            pods.extend(self._validate_pod(pod, 'GET /pods') for pod in items)
            has_next = page.get('hasNextPage')
            cursor = page.get('nextCursor')
            if has_next is False and 'nextCursor' in page and cursor is None:
                return pods
            if (
                has_next is not True
                or not isinstance(cursor, str)
                or not cursor.strip()
                or cursor in seen_cursors
            ):
                raise RunPodProtocolError(
                    'RunPod API GET /pods returned invalid pagination'
                )
            seen_cursors.add(cursor)
            path = '/pods?' + urlencode({'cursor': cursor})

    def find_pod_by_name(self, name: str) -> dict[str, Any] | None:
        matches = [pod for pod in self.get_pods() if pod['name'] == name]
        if len(matches) > 1:
            raise ValueError(f"More than one RunPod named '{name}' exists.")
        return matches[0] if matches else None

    def create_pod(self, pod_config: dict[str, Any]) -> str:
        response = self._make_request(
            'POST', '/pods', pod_config, expected_status=201
        )
        pod = self._validate_pod(response, 'POST /pods')
        return str(pod['id'])

    def start_pod(self, pod_id: str) -> None:
        self._validate_action_response('start', pod_id)

    def stop_pod(self, pod_id: str) -> None:
        self._validate_action_response('stop', pod_id)

    def _validate_action_response(self, action: str, pod_id: str) -> None:
        endpoint = f'/pods/{pod_id}/action'
        response = self._make_request('POST', endpoint, {'action': action})
        pod = self._validate_pod(response, f'POST {endpoint}')
        if pod['id'] != pod_id:
            raise RunPodProtocolError(
                f'RunPod API POST {endpoint} returned a different pod id'
            )

    def get_pod(self, pod_id: str, *, timeout: float = 120) -> dict[str, Any]:
        endpoint = f'/pods/{pod_id}'
        pod = self._validate_pod(
            self._make_request('GET', endpoint, timeout=timeout),
            f'GET {endpoint}',
        )
        if pod['id'] != pod_id:
            raise RunPodProtocolError(
                f'RunPod API GET {endpoint} returned a different pod id'
            )
        return pod

    def get_pod_endpoint(
        self, pod_id: str, *, timeout: float = 120
    ) -> RunPodEndpoint | None:
        """Return the validated direct SSH endpoint, or None while pending."""
        pod = self.get_pod(pod_id, timeout=timeout)
        status = pod['status']
        if status in {'EXITED', 'ERROR', 'TERMINATED'}:
            raise RunPodPodStoppedError(
                f'RunPod pod {pod_id} {status.lower()} before it exposed SSH'
            )
        if status != 'RUNNING':
            return None
        ssh = pod.get('ssh')
        if ssh is None:
            return None
        if not isinstance(ssh, dict):
            raise RunPodProtocolError('RunPod returned an invalid ssh block')
        direct = ssh.get('direct')
        if direct is None:
            return None
        if not isinstance(direct, dict):
            raise RunPodProtocolError(
                'RunPod returned invalid direct SSH data'
            )
        host, port = direct.get('host'), direct.get('port')
        if not isinstance(host, str) or not _is_ssh_host(host):
            raise RunPodProtocolError('RunPod returned an invalid SSH host')
        if type(port) is not int or not 1 <= port <= 65535:
            raise RunPodProtocolError('RunPod returned an invalid SSH port')
        return RunPodEndpoint(host, port)


def _is_ssh_host(host: str) -> bool:
    if ':' in host and '%' not in host:
        try:
            ip_address(host)
        except ValueError:
            return False
        return True
    return len(host) <= 253 and all(
        re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?', label)
        for label in host.removesuffix('.').split('.')
    )


def pod_create_body(config: Settings, public_key: str) -> dict[str, Any]:
    """Build the provider create request without credential leakage."""
    volume_id = config.runpod_network_volume_id
    path = str(config.runpod_volume_mount_path)
    mounts: dict[str, Any]
    if volume_id:
        mounts = {'network': [{'volumeId': volume_id, 'path': path}]}
    else:
        if config.runpod_volume_gb < 10:
            raise ValueError(
                'RunPod v2 requires RUNPOD_VOLUME_GB of at least 10'
            )
        mounts = {
            'persistent': {'size': config.runpod_volume_gb, 'path': path}
        }
    gpu: dict[str, Any] = {
        'id': config.runpod_gpu_type,
        'count': config.runpod_gpu_count,
        'minRamPerGpu': config.runpod_min_ram_per_gpu,
        'minVcpuCountPerGpu': config.runpod_min_vcpu_per_gpu,
    }
    if config.runpod_min_cuda_version:
        gpu['minCudaVersion'] = config.runpod_min_cuda_version
    else:
        gpu['allowedCudaVersions'] = list(config.runpod_allowed_cuda_versions)
    body: dict[str, Any] = {
        'name': config.runpod_pod_name,
        'image': config.runpod_image,
        'cloud': config.runpod_cloud_type,
        'gpu': gpu,
        'disk': config.runpod_container_disk_gb,
        'mounts': mounts,
        'ports': ['22/tcp'],
        'env': {'PUBLIC_KEY': public_key},
    }
    if config.runpod_container_registry_auth_id:
        body['registry'] = config.runpod_container_registry_auth_id
    return body

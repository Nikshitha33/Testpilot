from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit

from app.config import ALLOW_LOCALHOST_TARGETS
from app.models import Environment


class TargetRejected(ValueError):
    pass


def validate_environment(environment: Environment) -> None:
    parsed = urlsplit(environment.base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise TargetRejected("Environment URL must be an absolute HTTP or HTTPS URL")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise TargetRejected("Environment URL cannot contain credentials, query parameters, or fragments")

    hostname = parsed.hostname.rstrip(".").lower()
    allowed = {host.rstrip(".").lower() for host in (environment.allowed_hosts or [])}
    if hostname not in allowed:
        raise TargetRejected("Environment host is not in this project's authorized host list")

    is_local_name = hostname in {"localhost", "127.0.0.1", "::1"}
    if is_local_name and (not ALLOW_LOCALHOST_TARGETS or environment.project_id is None):
        raise TargetRejected("Local targets require TESTPILOT_ALLOW_LOCALHOST=true in development")

    try:
        addresses = {entry[4][0] for entry in socket.getaddrinfo(hostname, parsed.port or (443 if parsed.scheme == "https" else 80))}
    except socket.gaierror as exc:
        raise TargetRejected("Environment host could not be resolved") from exc
    if not addresses:
        raise TargetRejected("Environment host did not resolve to an address")

    for address in addresses:
        ip = ipaddress.ip_address(address)
        local_exception = is_local_name and ip.is_loopback and ALLOW_LOCALHOST_TARGETS
        if not ip.is_global and not local_exception:
            raise TargetRejected(f"Environment resolves to a prohibited address: {ip}")

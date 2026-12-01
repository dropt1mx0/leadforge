import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import httpx


class SSRFBlockedError(Exception):
    pass


BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
    "metadata.google.internal",
    "metadata.goog",
    "169.254.169.254",
    "100.100.100.200",
}

BLOCKED_HOST_SUFFIXES = (".local", ".internal", ".localhost", ".arpa", ".lan", ".home")
ALLOWED_PORTS = {80, 443}
CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")


def _is_ip_public_and_safe(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped:
        ip_obj = ip_obj.ipv4_mapped
    if (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    ):
        return False
    if isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in CGNAT_NET:
        return False
    if not ip_obj.is_global:
        return False
    return True


def validate_public_url(url: str, resolve_dns: bool = True) -> tuple[str, list[str]]:
    if not url or not isinstance(url, str):
        raise SSRFBlockedError("Empty URL")

    parsed = urlparse(url.strip())
    scheme = (parsed.scheme or "").lower()
    if scheme not in {"http", "https"}:
        raise SSRFBlockedError(f"Unsupported URL scheme '{scheme}'")
    if parsed.username or parsed.password:
        raise SSRFBlockedError("Credentials in URL are forbidden")

    hostname = (parsed.hostname or "").lower().rstrip(".")
    if not hostname:
        raise SSRFBlockedError("URL has no hostname")
    if hostname in BLOCKED_HOSTNAMES or any(hostname.endswith(sfx) for sfx in BLOCKED_HOST_SUFFIXES):
        raise SSRFBlockedError(f"Blocked internal/local hostname '{hostname}'")

    port = parsed.port
    if port is not None and port not in ALLOWED_PORTS:
        raise SSRFBlockedError(f"Port {port} is blocked for outbound website scanning")

    # Reject raw IP literals unless strictly public
    literal_ip: ipaddress.IPv4Address | ipaddress.IPv6Address | None = None
    try:
        literal_ip = ipaddress.ip_address(hostname)
    except ValueError:
        literal_ip = None

    if literal_ip is not None:
        if not _is_ip_public_and_safe(literal_ip):
            raise SSRFBlockedError(f"Blocked non-public IP address '{hostname}'")
        return url.strip(), [str(literal_ip)]

    resolved_ips: list[str] = []
    if resolve_dns:
        target_port = port or (443 if scheme == "https" else 80)
        try:
            addr_info = socket.getaddrinfo(hostname, target_port, type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            raise SSRFBlockedError(f"DNS resolution failed for '{hostname}': {exc}") from exc

        for entry in addr_info:
            ip_str = entry[4][0].split("%")[0]
            try:
                ip_obj = ipaddress.ip_address(ip_str)
            except ValueError as exc:
                raise SSRFBlockedError(f"Invalid resolved IP '{ip_str}'") from exc
            if not _is_ip_public_and_safe(ip_obj):
                raise SSRFBlockedError(f"Host '{hostname}' resolves to forbidden non-public IP '{ip_str}'")
            if ip_str not in resolved_ips:
                resolved_ips.append(ip_str)

        if not resolved_ips:
            raise SSRFBlockedError(f"No public IPs resolved for '{hostname}'")

    return url.strip(), resolved_ips


@dataclass
class SafeFetchResponse:
    requested_url: str
    final_url: str
    status_code: int
    headers: dict[str, str]
    text: str
    redirect_chain: list[dict[str, object]]
    cross_domain_redirect: bool


def safe_fetch_url(
    url: str,
    client: httpx.Client | None = None,
    timeout_seconds: float = 12.0,
    max_redirects: int = 5,
    max_bytes: int = 2_097_152,
    user_agent: str = "ParsLeadBot/1.0 (+https://parslead.example/bot)",
    resolve_dns: bool = True,
) -> SafeFetchResponse:
    current_url, _ = validate_public_url(url, resolve_dns=resolve_dns)
    initial_host = (urlparse(current_url).hostname or "").lower().removeprefix("www.")

    own_client = client is None
    http_client = client or httpx.Client(
        timeout=timeout_seconds,
        follow_redirects=False,
        headers={"User-Agent": user_agent, "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.8"},
    )
    redirect_chain: list[dict[str, object]] = []

    try:
        for _hop in range(max_redirects + 1):
            validate_public_url(current_url, resolve_dns=resolve_dns)
            with http_client.stream("GET", current_url, follow_redirects=False) as resp:
                status = resp.status_code
                if status in {301, 302, 303, 307, 308}:
                    location = resp.headers.get("Location")
                    if not location:
                        break
                    next_url = urljoin(current_url, location)
                    redirect_chain.append({"from": current_url, "to": next_url, "status": status})
                    current_url = next_url
                    continue

                chunks: list[bytes] = []
                total = 0
                for chunk in resp.iter_bytes():
                    if total + len(chunk) > max_bytes:
                        remaining = max_bytes - total
                        if remaining > 0:
                            chunks.append(chunk[:remaining])
                        break
                    chunks.append(chunk)
                    total += len(chunk)

                raw_bytes = b"".join(chunks)
                encoding = resp.encoding or "utf-8"
                text = raw_bytes.decode(encoding, errors="replace")
                final_host = (urlparse(current_url).hostname or "").lower().removeprefix("www.")
                cross_domain = bool(initial_host and final_host and initial_host != final_host)

                return SafeFetchResponse(
                    requested_url=url,
                    final_url=current_url,
                    status_code=status,
                    headers={k.lower(): v for k, v in resp.headers.items()},
                    text=text,
                    redirect_chain=redirect_chain,
                    cross_domain_redirect=cross_domain,
                )

        raise SSRFBlockedError(f"Exceeded max redirects ({max_redirects}) fetching '{url}'")
    finally:
        if own_client:
            http_client.close()

import ipaddress
import socket
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

MAX_RESPONSE_BYTES = 2 * 1024 * 1024  # 2MB
MAX_REDIRECTS = 3
FETCH_TIMEOUT_SECONDS = 10.0


class UrlFetchError(Exception):
    """Raised for any condition that should surface as a clean 400 to the
    route layer — invalid URL, blocked target, network failure, non-2xx
    response, or an oversized response. Never let a raw exception (a bare
    httpx error, a socket error) escape this module."""


def _resolve_and_check_public(hostname: str) -> None:
    """Resolves `hostname` and raises UrlFetchError if any resolved
    address is private/loopback/link-local/reserved. Resolving (not just
    string-matching the hostname) is what defeats DNS rebinding — a
    public-looking hostname that resolves to a private IP at request
    time, not just literal "localhost"/"127.0.0.1" strings."""
    try:
        addrinfo = socket.getaddrinfo(hostname, None)
    except socket.gaierror:
        raise UrlFetchError(f"Could not resolve host: {hostname}")
    for _family, _type, _proto, _canonname, sockaddr in addrinfo:
        ip = ipaddress.ip_address(sockaddr[0])
        if not ip.is_global:
            raise UrlFetchError("That URL points to a non-public address and can't be fetched")


def _validate_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise UrlFetchError("Only http:// and https:// URLs are supported")
    if not parsed.hostname:
        raise UrlFetchError("That doesn't look like a valid URL")
    _resolve_and_check_public(parsed.hostname)


async def fetch_and_extract_text(
    url: str, *, http_client: httpx.AsyncClient | None = None
) -> tuple[str, str | None]:
    """Fetches `url` (SSRF-guarded) and returns (extracted_text, page_title).
    Raises UrlFetchError on any failure. `http_client` is injectable for
    tests (via httpx.MockTransport) — production callers omit it and get a
    real client with redirect-following and a hard timeout."""
    _validate_url(url)

    client = http_client or httpx.AsyncClient(
        follow_redirects=True, max_redirects=MAX_REDIRECTS, timeout=FETCH_TIMEOUT_SECONDS
    )
    owns_client = http_client is None
    try:
        try:
            response = await client.get(url)
        except httpx.HTTPError as exc:
            raise UrlFetchError(f"Could not fetch that URL: {exc}")

        # Re-validate the FINAL url's host after redirects — a redirect
        # chain can land on a private address even when the original host
        # was public.
        final_host = urlparse(str(response.url)).hostname
        if final_host:
            _resolve_and_check_public(final_host)

        if response.status_code >= 400:
            raise UrlFetchError(f"That URL returned an error ({response.status_code})")

        if len(response.content) > MAX_RESPONSE_BYTES:
            raise UrlFetchError("That page is too large to import")

        soup = BeautifulSoup(response.text, "html.parser")
        for tag in soup(["script", "style", "nav", "header", "footer"]):
            tag.decompose()
        text = soup.get_text(separator="\n", strip=True)
        title = soup.title.string.strip() if soup.title and soup.title.string else None
        return text, title
    finally:
        if owns_client:
            await client.aclose()

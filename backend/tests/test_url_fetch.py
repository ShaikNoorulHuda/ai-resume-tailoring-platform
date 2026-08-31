import httpx
import pytest

from app.core.url_fetch import UrlFetchError, _resolve_and_check_public, _validate_url, fetch_and_extract_text


def test_validate_url_rejects_non_http_scheme():
    with pytest.raises(UrlFetchError, match="http"):
        _validate_url("ftp://example.com/file")


def test_resolve_and_check_public_blocks_loopback(monkeypatch):
    def fake_getaddrinfo(hostname, port):
        return [(2, 1, 6, "", ("127.0.0.1", 0))]

    monkeypatch.setattr("socket.getaddrinfo", fake_getaddrinfo)
    with pytest.raises(UrlFetchError, match="non-public"):
        _resolve_and_check_public("localhost")


def test_resolve_and_check_public_blocks_link_local_metadata_address(monkeypatch):
    # 169.254.169.254 — the AWS/GCP/Azure cloud-metadata endpoint; a classic
    # SSRF target for exfiltrating instance credentials.
    def fake_getaddrinfo(hostname, port):
        return [(2, 1, 6, "", ("169.254.169.254", 0))]

    monkeypatch.setattr("socket.getaddrinfo", fake_getaddrinfo)
    with pytest.raises(UrlFetchError, match="non-public"):
        _resolve_and_check_public("metadata.internal")


def test_resolve_and_check_public_allows_public_address(monkeypatch):
    def fake_getaddrinfo(hostname, port):
        return [(2, 1, 6, "", ("93.184.216.34", 0))]  # a public IP

    monkeypatch.setattr("socket.getaddrinfo", fake_getaddrinfo)
    _resolve_and_check_public("example.com")  # must not raise


def test_resolve_and_check_public_raises_on_dns_failure(monkeypatch):
    import socket

    def fake_getaddrinfo(hostname, port):
        raise socket.gaierror("nope")

    monkeypatch.setattr("socket.getaddrinfo", fake_getaddrinfo)
    with pytest.raises(UrlFetchError, match="resolve"):
        _resolve_and_check_public("no-such-host.invalid")


@pytest.mark.asyncio
async def test_fetch_and_extract_text_happy_path(monkeypatch):
    html = "<html><head><title>Senior Engineer</title></head><body><script>ignored()</script><p>Build things.</p></body></html>"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=html)

    monkeypatch.setattr("app.core.url_fetch._resolve_and_check_public", lambda hostname: None)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    text, title = await fetch_and_extract_text("https://example.com/job", http_client=client)
    await client.aclose()

    assert "Build things." in text
    assert "ignored()" not in text
    assert title == "Senior Engineer"


@pytest.mark.asyncio
async def test_fetch_and_extract_text_raises_on_4xx(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, text="not found")

    monkeypatch.setattr("app.core.url_fetch._resolve_and_check_public", lambda hostname: None)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    with pytest.raises(UrlFetchError, match="404"):
        await fetch_and_extract_text("https://example.com/gone", http_client=client)
    await client.aclose()


@pytest.mark.asyncio
async def test_fetch_and_extract_text_raises_on_oversized_response(monkeypatch):
    big_html = "<html><body>" + ("x" * (2 * 1024 * 1024 + 1)) + "</body></html>"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=big_html)

    monkeypatch.setattr("app.core.url_fetch._resolve_and_check_public", lambda hostname: None)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    with pytest.raises(UrlFetchError, match="too large"):
        await fetch_and_extract_text("https://example.com/huge", http_client=client)
    await client.aclose()

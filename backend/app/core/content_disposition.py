from urllib.parse import quote


def _content_disposition(kind: str, filename: str) -> str:
    ascii_only = filename.encode("ascii", "ignore").decode("ascii")
    safe_ascii = ascii_only.replace("\\", "\\\\").replace('"', '\\"') or "download"
    header = f'{kind}; filename="{safe_ascii}"'
    if ascii_only != filename:
        header += f"; filename*=UTF-8''{quote(filename, safe='')}"
    return header


def content_disposition_attachment(filename: str) -> str:
    """Builds a `Content-Disposition: attachment` header value safe to hand
    to Starlette's Response(headers=...) -- HTTP header values must be
    latin-1 encodable, so a filename containing anything outside that range
    (an em dash, an accented letter, a non-Latin script) previously crashed
    the whole request with a raw UnicodeEncodeError/500 the moment the
    response tried to send it verbatim.

    The ASCII-only `filename=` parameter is a safe fallback every client
    understands (backslash/quote escaped per RFC 2616's quoted-string
    rules, same as before this existed); `filename*=UTF-8''` (RFC 5987/6266)
    carries the exact original text losslessly for the modern browsers that
    support it -- effectively all of them -- and is only added when the
    filename actually has a non-ASCII character, so a plain ASCII filename's
    header is byte-for-byte unchanged from before this function existed."""
    return _content_disposition("attachment", filename)


def content_disposition_inline(filename: str) -> str:
    """Same encoding rules as the attachment variant, but tells the browser
    to display the file (the in-app PDF preview iframe) instead of saving it."""
    return _content_disposition("inline", filename)

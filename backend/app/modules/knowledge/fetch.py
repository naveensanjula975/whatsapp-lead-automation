"""Website import with protection against server-side request forgery (SSRF).

The hostname is resolved once, every address is checked, and the connection goes to the checked
address. That closes the gap where DNS could change between the check and the request.
"""

import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

from app.core.errors import InvalidInput, RetryableError

MAX_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 3
_ALLOWED_TYPES = ("text/html", "text/plain")


def resolve_public(host: str) -> str:
    """Return one public address, or refuse if any address is not public."""
    try:
        records = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as exc:
        raise InvalidInput("The website address could not be found") from exc
    addresses = [str(r[4][0]) for r in records]
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%")[0])
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            raise InvalidInput("This website address is not allowed")
    if not addresses:
        raise InvalidInput("The website address could not be found")
    return addresses[0]


def check_url(url: str) -> tuple[str, str]:
    """Validate the URL and return (hostname, path with query)."""
    parts = urlsplit(url)
    try:
        port = parts.port
    except ValueError as exc:
        raise InvalidInput("Enter a valid website address") from exc
    if parts.scheme != "https" or not parts.hostname:
        raise InvalidInput("Enter an address that starts with https://")
    if parts.username or parts.password or port not in (None, 443):
        raise InvalidInput("This website address is not allowed")
    path = parts.path or "/"
    return parts.hostname, f"{path}?{parts.query}" if parts.query else path


def fetch_page(url: str, client: httpx.Client | None = None) -> tuple[str, str]:
    """Fetch one page and return (title, readable text)."""
    http = client or httpx.Client(timeout=httpx.Timeout(10, connect=5), follow_redirects=False, trust_env=False)
    for _ in range(MAX_REDIRECTS + 1):
        host, path = check_url(url)
        address = resolve_public(host)
        netloc = f"[{address}]" if ":" in address else address
        request = http.build_request(
            "GET", f"https://{netloc}{path}",
            headers={"Host": host, "User-Agent": "LeadFlow-Importer/1.0", "Accept": "text/html,text/plain"},
            # TLS is still verified against the real hostname, not the address.
            extensions={"sni_hostname": host},
        )
        try:
            response = http.send(request, stream=True)
        except httpx.TransportError as exc:
            raise RetryableError("website_unreachable") from exc
        try:
            if response.is_redirect:
                url = urljoin(url, response.headers["location"])
                continue
            if response.is_error:
                raise InvalidInput(f"The website answered with status {response.status_code}")
            content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
            if content_type not in _ALLOWED_TYPES:
                raise InvalidInput("Only web pages can be imported")
            body = b""
            for chunk in response.iter_bytes():
                body += chunk
                if len(body) > MAX_BYTES:
                    raise InvalidInput("The page is too large to import")
            text = body.decode(response.encoding or "utf-8", errors="replace")
        finally:
            response.close()
        return extract_html(text) if content_type == "text/html" else (host, text)
    raise InvalidInput("The website redirects too many times")


def extract_html(html: str) -> tuple[str, str]:
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(strip=True) if soup.title else ""
    for tag in soup(["script", "style", "noscript", "template", "svg", "nav", "footer", "form"]):
        tag.decompose()
    lines = (line.strip() for line in soup.get_text("\n").splitlines())
    return title, "\n".join(line for line in lines if line)

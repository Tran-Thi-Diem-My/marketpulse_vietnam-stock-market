"""Bounded, DNS-pinned HTTP for untrusted publisher links. No proxy or cookies."""
from dataclasses import dataclass
import http.client
import ipaddress
import socket
import time
from urllib.parse import quote, urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

AGENT = 'VietPulseNews/1.1'


def checked_url(url, hosts):
    parsed = urlsplit(url)
    host = (parsed.hostname or '').lower()
    if parsed.scheme not in ('http', 'https') or host not in hosts:
        raise ValueError('URL_NOT_ALLOWED')
    if parsed.username or parsed.password or parsed.port not in (None, 80 if parsed.scheme == 'http' else 443):
        raise ValueError('URL_CREDENTIALS_OR_PORT')
    if any(ord(c) < 32 or ord(c) == 127 or c == '\\' for c in url):
        raise ValueError('INVALID_URL')
    return urlunsplit((parsed.scheme, host, quote(parsed.path or '/', safe="/%:@!$&'()*+,;=-._~"),
        quote(parsed.query, safe="=&%:@!$'()*+,;/?-._~"), ''))


def public_addresses(host, port):
    addresses = list(dict.fromkeys(row[4][0] for row in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)))
    if not addresses or any(not ipaddress.ip_address(address).is_global or ipaddress.ip_address(address).is_multicast
                            or ipaddress.ip_address(address).is_reserved for address in addresses):
        raise ValueError('NON_PUBLIC_ADDRESS')
    return addresses


@dataclass
class HttpResult:
    status: int
    headers: dict
    body: bytes
    url: str


class SafeHttp:
    def __init__(self, hosts, timeout=7, redirects=2):
        self.hosts, self.timeout, self.redirects = set(hosts), timeout, redirects
        self.robots = {}
        self.requests = 0
        self.deadline = float('inf')

    def _once(self, url, method, limit, headers):
        url = checked_url(url, self.hosts)
        parsed = urlsplit(url)
        port = 443 if parsed.scheme == 'https' else 80
        address = public_addresses(parsed.hostname, port)[0]
        cls = http.client.HTTPSConnection if parsed.scheme == 'https' else http.client.HTTPConnection
        timeout = min(self.timeout, self.deadline - time.monotonic())
        if timeout <= 0:
            raise TimeoutError('JOB_DEADLINE')
        connection = cls(parsed.hostname, port, timeout=timeout)
        # Connect to the already validated IP; TLS SNI and certificate checks keep the original hostname.
        connection._create_connection = lambda _address, timeout, source_address=None, **kwargs: socket.create_connection((address, port), timeout, source_address)
        started = time.monotonic()
        try:
            self.requests += 1
            connection.request(method, urlunsplit(('', '', parsed.path or '/', parsed.query, '')),
                headers={'User-Agent': AGENT, 'Accept-Encoding': 'identity', **(headers or {})})
            response = connection.getresponse()
            values = {key.lower(): value for key, value in response.getheaders()}
            content = bytearray()
            # Never follow a redirect or download its body until its destination is validated.
            if method != 'HEAD' and response.status not in (301, 302, 303, 307, 308):
                if values.get('content-encoding', 'identity') != 'identity':
                    raise ValueError('UNSUPPORTED_CONTENT_ENCODING')
                length = values.get('content-length')
                if length and int(length) > limit:
                    raise ValueError('RESPONSE_TOO_LARGE')
                while True:
                    remaining = min(timeout - (time.monotonic() - started), self.deadline - time.monotonic())
                    if remaining <= 0:
                        raise TimeoutError('RESPONSE_DEADLINE')
                    if connection.sock:
                        connection.sock.settimeout(remaining)
                    part = response.read(min(65536, limit + 1 - len(content)))
                    if not part:
                        break
                    content.extend(part)
                    if len(content) > limit:
                        raise ValueError('RESPONSE_TOO_LARGE')
            return HttpResult(response.status, values, bytes(content), url)
        finally:
            connection.close()

    def can_fetch(self, url):
        url = checked_url(url, self.hosts)
        parsed = urlsplit(url)
        origin = f'{parsed.scheme}://{parsed.hostname}'
        if origin not in self.robots:
            try:
                result = self.fetch(origin + '/robots.txt', limit=65536, robots=False)
                parser = RobotFileParser()
                if result.status in (404, 410):
                    parser.parse(['User-agent: *', 'Allow: /'])
                elif result.status == 200 and 'html' not in result.headers.get('content-type', '').lower():
                    parser.parse(result.body.decode('utf-8', errors='replace').splitlines())
                else:
                    parser.parse(['User-agent: *', 'Disallow: /'])
                self.robots[origin] = parser
            except (OSError, ValueError, http.client.HTTPException):
                self.robots[origin] = None
        parser = self.robots[origin]
        return parser is not None and parser.can_fetch(AGENT, url)

    def fetch(self, url, method='GET', limit=2097152, headers=None, robots=True):
        for hop in range(self.redirects + 1):
            if time.monotonic() >= self.deadline:
                raise TimeoutError('JOB_DEADLINE')
            url = checked_url(url, self.hosts)
            if robots and not self.can_fetch(url):
                raise ValueError('ROBOTS_DENIED_OR_UNAVAILABLE')
            result = self._once(url, method, limit, headers)
            if result.status not in (301, 302, 303, 307, 308):
                return result
            if hop == self.redirects or not result.headers.get('location'):
                raise ValueError('REDIRECT_LIMIT_OR_MISSING_LOCATION')
            url = checked_url(urljoin(url, result.headers['location']), self.hosts)
        raise ValueError('REDIRECT_LIMIT')

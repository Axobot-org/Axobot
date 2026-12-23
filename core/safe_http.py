import ipaddress
import socket
from typing import Any

import aiohttp

DEFAULT_MAX_SIZE = 10 * 1024 * 1024 # 10MB
_NAT64_NETWORK = ipaddress.IPv6Network("64:ff9b::/96")


class ForbiddenAddressError(OSError):
    "Raised when trying to connect to a non-public IP address"


class ResponseTooLargeError(aiohttp.ClientError):
    "Raised when a response body exceeds the allowed size"


def is_public_ip(raw_ip: str) -> bool:
    "Check if an IP address is publicly routable (ie. not a loopback, private, link-local... address)"
    try:
        ip = ipaddress.ip_address(raw_ip.split('%', maxsplit=1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        # check the IPv4 address embedded in the IPv6 one, if any
        embedded_ip = ip.ipv4_mapped or ip.sixtofour
        if embedded_ip is None and ip in _NAT64_NETWORK:
            embedded_ip = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        if embedded_ip is not None:
            return is_public_ip(str(embedded_ip))
    return ip.is_global and not ip.is_multicast


def _public_socket_factory(addr_info: tuple[Any, ...]) -> socket.socket:
    "Create a socket for the given address, only if it is a public one"
    family, type_, proto, _, address = addr_info
    if not is_public_ip(address[0]):
        raise ForbiddenAddressError(f"Connection to non-public address {address[0]} is forbidden")
    return socket.socket(family=family, type=type_, proto=proto)


def create_safe_session(**kwargs: Any) -> aiohttp.ClientSession:
    """Create an HTTP session which can only connect to public IP addresses

    To be used for any URL provided by a user. The address is checked when opening the socket, after the DNS resolution,
    so this also covers redirections and domains pointing to internal addresses."""
    return aiohttp.ClientSession(connector=aiohttp.TCPConnector(socket_factory=_public_socket_factory), **kwargs)


async def read_limited(response: aiohttp.ClientResponse, max_size: int = DEFAULT_MAX_SIZE) -> bytes:
    "Read a response body, or raise ResponseTooLargeError if it is too large"
    body = bytearray()
    async for chunk in response.content.iter_chunked(64 * 1024):
        body += chunk
        if len(body) > max_size:
            response.close()
            raise ResponseTooLargeError(f"Response body is larger than {max_size} bytes")
    return bytes(body)

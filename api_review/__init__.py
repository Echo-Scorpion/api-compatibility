"""Offline checks for individual OpenAPI examples."""

from typing import TYPE_CHECKING

from .packet import Packet, PacketError, assess, deployment, read_packet

if TYPE_CHECKING:
    from .reports import review
    from .evidence import collect
    from .captures import observe_client


def __getattr__(name):
    """Keep provider, reporting and process setup out of the packet-only CLI."""
    if name == "review":
        from .reports import review

        return review
    if name == "collect":
        from .evidence import collect

        return collect
    if name == "observe_client":
        from .captures import observe_client

        return observe_client
    raise AttributeError(name)


__all__ = [
    "Packet",
    "PacketError",
    "assess",
    "deployment",
    "read_packet",
    "review",
    "collect",
    "observe_client",
]
__version__ = "0.1.0"

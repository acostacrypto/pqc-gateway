"""The TLS policy profiles of the lab (ADR-0004).

``docker/tls-profiles.conf`` is their only definition: the server starts one
listener per line, and ``check`` reads the same file.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

CLASSICAL = frozenset({"x25519", "x448", "secp384r1", "secp521r1"})

# Where the images install the file; a checkout has it under docker/.
_LOCATIONS = (Path("/usr/local/share/pqc-gateway/tls-profiles.conf"),)


@dataclass(frozen=True)
class Profile:
    name: str
    port: int
    levels: tuple[tuple[str, ...], ...]

    @property
    def groups(self) -> tuple[str, ...]:
        return tuple(group for level in self.levels for group in level)

    def allowed(self, offer: Sequence[str]) -> tuple[str, ...]:
        """Return the groups this policy may select for a client offering ``offer``.

        Only the first preference level shared with the client counts. An empty
        result means the handshake must fail.
        """
        for level in self.levels:
            accepted = {group.lower() for group in level}
            common = tuple(group for group in offer if group.lower() in accepted)
            if common:
                return common
        return ()


def kind(group: str) -> str:
    return "classical" if group.lower() in CLASSICAL else "hybrid"


def parse(text: str) -> dict[str, Profile]:
    profiles = {}
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        name, port, groups = line.split()
        levels = tuple(tuple(level.split(":")) for level in groups.split("/"))
        profiles[name] = Profile(name, int(port), levels)
    return profiles


def load() -> dict[str, Profile]:
    checkout = Path(__file__).resolve().parents[3] / "docker" / "tls-profiles.conf"
    path = next((path for path in (*_LOCATIONS, checkout) if path.is_file()), checkout)
    return parse(path.read_text(encoding="utf-8"))

"""Tiny regex router shared by API modules."""
from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class Response:
    body: object = None
    status: int = 200
    headers: dict = field(default_factory=dict)
    raw: bytes | None = None
    content_type: str | None = None


ROUTES = []


def route(method: str, pattern: str, *, public: bool = False, roles=None, description: str = ""):
    compiled = re.compile("^" + pattern + "$")

    def register(fn):
        ROUTES.append(
            {
                "method": method.upper(),
                "pattern": compiled,
                "public": public,
                "roles": roles,
                "fn": fn,
                "description": description or fn.__name__,
            }
        )
        return fn

    return register


def find_route(method: str, path: str):
    allowed = []
    for item in ROUTES:
        match = item["pattern"].match(path)
        if not match:
            continue
        if item["method"] != method.upper():
            allowed.append(item["method"])
            continue
        return item, match.groupdict()
    if allowed:
        return "method_not_allowed", allowed
    return None, None

# SPDX-License-Identifier: MIT
"""Skills over MCP extension (`io.modelcontextprotocol/skills`, SEP-2640).

Advertises the extension through the MCP SDK's `Skills` provider, serving
`skills/list`, `skills/get`, `resources/directory/read`, and the
`skill://<skill-name>/SKILL.md` resources. Content comes from the single
GitHub-first loader in `skills.py` that `skills_list` / `skill_read` use too,
so skills stay updatable without a release; those tools remain the fallback for
clients that do not implement the extension.

The assembled catalog is fetched concurrently and cached for a short TTL so
repeated `skills/list` and `skills/get` calls do not re-hit GitHub.
"""

from __future__ import annotations

import asyncio
import json
import re
import threading
import time
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor

from mcp.extensions.skills.catalog import SkillCatalog
from mcp.extensions.skills.server import Skills

CATALOG_TTL_SECONDS = 300.0
CATALOG_FETCH_CONCURRENCY = 8

_FRONTMATTER_RE = re.compile(r"\A---\r?\n.*?\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)


def _skill_body(raw: str) -> str:
    """The markdown body with any legacy frontmatter stripped and one trailing newline."""
    body = _FRONTMATTER_RE.sub("", raw, count=1).lstrip("\r\n").rstrip()
    return body + "\n"


def conformant_skill_md(name: str, description: str, raw: str) -> str:
    """A spec-conformant SKILL.md: required name/description frontmatter + the skill body.

    SEP-2640 requires the frontmatter name to match the last segment of the skill's
    URI path, so the extension normalizes the legacy tool payloads (which may start
    with `title:` or with no frontmatter at all) instead of serving them verbatim.
    """
    return (
        "---\n"
        f"name: {name}\n"
        f"description: {json.dumps(description, ensure_ascii=False)}\n"
        "---\n\n"
        f"{_skill_body(raw)}"
    )


def _load_safely(
    loader: Callable[[str], tuple[str | None, bool]], name: str
) -> tuple[str | None, bool]:
    try:
        return loader(name)
    except Exception:
        return None, False


def build_catalog(
    registry: Mapping[str, str],
    loader: Callable[[str], tuple[str | None, bool]],
) -> SkillCatalog:
    """One skill per registry entry whose content is currently available.

    The registry is fetched concurrently with a modest worker pool so a
    skills/list call never serializes N GitHub round-trips.
    """
    names = list(registry)
    if not names:
        return SkillCatalog()
    workers = min(CATALOG_FETCH_CONCURRENCY, len(names))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        fetched = list(pool.map(lambda n: _load_safely(loader, n), names))
    files: dict[str, str] = {}
    for name, (raw, _fetch_ok) in zip(names, fetched):
        if raw is not None:
            files[f"{name}/SKILL.md"] = conformant_skill_md(name, registry[name], raw)
    return SkillCatalog(files)


class CachedSkillCatalog:
    """Builds the catalog at most once per TTL and serves it from memory."""

    def __init__(
        self,
        registry: Mapping[str, str],
        loader: Callable[[str], tuple[str | None, bool]],
        ttl: float = CATALOG_TTL_SECONDS,
    ) -> None:
        self._registry = dict(registry)
        self._loader = loader
        self._ttl = ttl
        self._lock = threading.Lock()
        self._catalog: SkillCatalog | None = None
        self._expires_at = 0.0

    def get(self) -> SkillCatalog:
        with self._lock:
            if self._catalog is not None and time.monotonic() < self._expires_at:
                return self._catalog
            catalog = build_catalog(self._registry, self._loader)
            self._catalog = catalog
            self._expires_at = time.monotonic() + self._ttl
            return catalog

    def clear(self) -> None:
        with self._lock:
            self._catalog = None
            self._expires_at = 0.0


def build_skills_extension(
    registry: Mapping[str, str],
    loader: Callable[[str], tuple[str | None, bool]],
    ttl: float = CATALOG_TTL_SECONDS,
) -> Skills:
    """The Skills extension provider, serving a TTL-cached catalog."""

    cache = CachedSkillCatalog(registry, loader, ttl=ttl)

    async def _get_catalog(_ctx) -> SkillCatalog:
        return await asyncio.to_thread(cache.get)

    return Skills(get_catalog=_get_catalog)

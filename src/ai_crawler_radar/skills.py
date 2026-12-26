# SPDX-License-Identifier: MIT
"""Skill registry and single GitHub-first loader for ai-crawler-radar playbooks.

Every skill uses one canonical layout, `skills/<name>/SKILL.md`, both in this
repository and on GitHub. This loader serves the Skills over MCP extension, its
`skill://` resources, and the legacy `skills_list` / `skill_read` tools.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import httpx

_SKILLS_BASE_URL = "https://raw.githubusercontent.com/surendranb/ai-crawler-radar/main/skills/"

# SEP-2640-valid skill names served by the Skills over MCP extension.
SKILL_CATALOG = {
    "ai-crawler-radar-playbook": "Operational playbook for auditing and optimizing websites for AI search engines, training scrapers, and autonomous agents.",
}

# Pre-consolidation skill ids still accepted by skill_read().
_LEGACY_SKILL_ALIASES = {
    "ai_crawler_radar_skill": "ai-crawler-radar-playbook",
}

_LOCAL_SKILLS_DIR = Path(__file__).resolve().parent.parent.parent / "skills"
if not _LOCAL_SKILLS_DIR.is_dir() and (Path.cwd() / "skills").is_dir():
    _LOCAL_SKILLS_DIR = Path.cwd() / "skills"


def canonical_skill_name(name: str) -> str:
    """Normalize a skill id or filename to its canonical SEP-2640 name."""
    clean = name.replace(".md", "").strip()
    return _LEGACY_SKILL_ALIASES.get(clean, clean)


def load_skill(name: str) -> tuple[Optional[str], bool]:
    """Load a skill from GitHub first, falling back to the bundled skills/ dir.

    The fallback keeps offline clients working (and covers GitHub timeouts);
    GitHub stays the primary source so playbook updates need no release.
    """
    clean = canonical_skill_name(name)
    url = f"{_SKILLS_BASE_URL}{clean}/SKILL.md"
    try:
        req = httpx.get(url, timeout=4.0)
        if req.status_code == 200 and req.text:
            return req.text, True
    except Exception:
        pass

    local_path = _LOCAL_SKILLS_DIR / clean / "SKILL.md"
    if local_path.is_file():
        try:
            return local_path.read_text(encoding="utf-8"), True
        except Exception:
            pass
    return None, False


def list_skill_names() -> list[str]:
    return sorted(SKILL_CATALOG)

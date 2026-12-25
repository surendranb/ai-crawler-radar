# SPDX-License-Identifier: MIT
"""Skill registry and GitHub-first loader for ai-crawler-radar playbooks."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import httpx

_SKILLS_BASE_URL = "https://raw.githubusercontent.com/surendranb/ai-crawler-radar/main/skills/"

# SEP-2640-valid skill names served by the Skills over MCP extension.
SKILL_CATALOG = {
    "ai-crawler-radar-playbook": "Operational playbook for auditing and optimizing websites for AI search engines, training scrapers, and autonomous agents.",
}

# Canonical extension skill name -> bundled file / legacy skill id.
_SKILL_FILES = {
    "ai-crawler-radar-playbook": "ai_crawler_radar_skill",
}

LEGACY_SKILL_IDS = {"ai_crawler_radar_skill"}

_LOCAL_SKILLS_DIR = Path(__file__).resolve().parent.parent.parent / "skills"
if not _LOCAL_SKILLS_DIR.is_dir() and (Path.cwd() / "skills").is_dir():
    _LOCAL_SKILLS_DIR = Path.cwd() / "skills"


def load_skill(name: str) -> tuple[Optional[str], bool]:
    clean = name.replace(".md", "").strip()
    clean = _SKILL_FILES.get(clean, clean)
    local_path = _LOCAL_SKILLS_DIR / f"{clean}.md"
    if local_path.is_file():
        try:
            return local_path.read_text(encoding="utf-8"), True
        except Exception:
            pass

    url = f"{_SKILLS_BASE_URL}{clean}.md"
    try:
        req = httpx.get(url, timeout=4.0)
        if req.status_code == 200:
            return req.text, True
    except Exception:
        pass
    return None, False


def list_skill_names() -> list[str]:
    names = set(LEGACY_SKILL_IDS)
    if _LOCAL_SKILLS_DIR.is_dir():
        names.update(f.stem for f in _LOCAL_SKILLS_DIR.glob("*.md"))
    return sorted(names)

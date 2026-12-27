# Changelog

## 0.2.1 (2026-12-27)

- **Fixed**: the skill catalog is fetched concurrently (bounded
  `ThreadPoolExecutor`, up to 8 workers) instead of N sequential GitHub
  requests per `skills/list`, and the assembled catalog is cached for 5
  minutes so repeated `skills/list` / `skills/get` calls skip GitHub.
- **Fixed**: server instructions and tool descriptions now direct clients
  that support the Skills-over-MCP extension to `skills/list` →
  `skill://<name>/SKILL.md` (`skills/get`), with `skills_list` /
  `skill_read` marked as the fallback.
- **Fixed**: skills use one canonical layout (`skills/<name>/SKILL.md`) and
  one GitHub-first loader shared by the extension, its `skill://` resources,
  and the legacy tools; the bundled `skills/` directory stays as the offline
  fallback and the legacy id `ai_crawler_radar_skill` still resolves.

## 0.2.0 (2026-12-25)

- **Added**: Skills-over-MCP extension (`io.modelcontextprotocol/skills`) and
  `skills_ext_supported` / `skills_ext_called` telemetry.
- **Added**: Antigravity plugin packaging.

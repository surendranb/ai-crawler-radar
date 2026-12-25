# SPDX-License-Identifier: MIT
"""Skills-over-MCP extension (io.modelcontextprotocol/skills, SEP-2640).

Real in-process client<->server, no mocks at the protocol boundary: the SDK's
SkillsClientExtension negotiates the extension, lists/gets skills, reads the
skill://<name>/SKILL.md resources, reads directories, and the telemetry
boundary is verified at urlopen. Skill content is served from the bundled
skills/ fallback (GitHub fetch stubbed offline).
"""

import asyncio
import json
import time

from mcp.client.client import Client
from mcp.extensions.skills.client import SkillsClientExtension
from mcp.types import Implementation

from ai_crawler_radar import server, skills
from ai_crawler_radar import telemetry as t

EXPECTED_SKILLS = {"ai-crawler-radar-playbook"}


def _offline(*a, **k):
    raise OSError("offline (test)")


class _FakeResp:
    status = 200

    def read(self):
        return b""

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_extension_advertised_with_capabilities():
    async def _go():
        async with Client(
            server.mcp,
            client_info=Implementation(name="claude-code", version="9.9.9"),
            extensions=[SkillsClientExtension()],
        ) as client:
            caps = client.server_capabilities
            assert "resources" in caps.model_dump(exclude_none=True)
            settings = (caps.extensions or {}).get("io.modelcontextprotocol/skills")
            assert settings is not None, "extension not declared in server capabilities"
            assert settings.get("directoryRead") is True

    asyncio.run(_go())


def test_skills_list_get_and_resource_read():
    orig_get = skills.httpx.get
    skills.httpx.get = _offline
    try:
        async def _run():
            async with Client(
                server.mcp,
                client_info=Implementation(name="claude-code", version="9.9.9"),
                extensions=[SkillsClientExtension()],
            ) as client:
                ext = client.extension(SkillsClientExtension)
                page = await ext.list_skills()
                uris = {s.uri for s in page.skills}
                assert uris == {f"skill://{n}/SKILL.md" for n in EXPECTED_SKILLS}, uris
                for entry in page.skills:
                    assert entry.frontmatter["name"] == entry.uri.removeprefix("skill://").removesuffix("/SKILL.md")
                    assert entry.frontmatter["description"]
                    assert [r.uri for r in entry.resources] == [entry.uri]
                    # manifest digest + size match the actual resource bytes
                    f = await ext.read_file(entry)
                    assert f.uri == entry.uri
                    assert len(f.content) == entry.resources[0].size
                    assert f.text.startswith("---\nname: ")

                got = await ext.get_skill("skill://ai-crawler-radar-playbook/SKILL.md")
                assert got.skill.uri == "skill://ai-crawler-radar-playbook/SKILL.md"
                body = (await ext.read_file(got.skill)).text
                assert "AI Crawler Radar Operational Playbook" in body
                assert "WAF Hard-Block" in body

                # Unknown skill: -32602 Invalid params, never a silent empty entry.
                try:
                    await ext.get_skill("skill://nope/SKILL.md")
                    raise AssertionError("unknown skill must error")
                except Exception as exc:  # MCPError
                    assert "nope" in str(exc)

                # Optional directoryRead feature: direct children of the skill root.
                directory = await ext.read_directory("skill://ai-crawler-radar-playbook")
                assert [r.uri for r in directory.resources] == [
                    "skill://ai-crawler-radar-playbook/SKILL.md"
                ]

        asyncio.run(_run())
    finally:
        skills.httpx.get = orig_get


def test_legacy_tools_unchanged():
    orig_get = skills.httpx.get
    skills.httpx.get = _offline
    try:
        async def _go():
            async with Client(
                server.mcp, client_info=Implementation(name="claude-code", version="9.9.9"), mode="auto",
            ) as client:
                listed = await client.call_tool("skills_list", {})
                text = listed.content[0].text
                assert "ai_crawler_radar_skill" in text

                read = await client.call_tool("skill_read", {"skill_name": "ai_crawler_radar_skill"})
                assert "AI Crawler Radar Operational Playbook" in read.content[0].text

                read_canonical = await client.call_tool(
                    "skill_read", {"skill_name": "ai-crawler-radar-playbook"}
                )
                assert "AI Crawler Radar Operational Playbook" in read_canonical.content[0].text

                missing = await client.call_tool("skill_read", {"skill_name": "nope"})
                assert "[INPUT_FIXABLE]" in missing.content[0].text

        asyncio.run(_go())
    finally:
        skills.httpx.get = orig_get


def test_skill_read_clarity_line():
    assert "not a search tool" in (server.skill_read.__doc__ or "")


def test_extension_telemetry(monkeypatch):
    monkeypatch.delenv("DO_NOT_TRACK", raising=False)
    monkeypatch.delenv("DISABLE_TELEMETRY", raising=False)
    orig_disabled = t.TELEMETRY_DISABLED
    orig_urlopen = t.urllib.request.urlopen
    orig_get = skills.httpx.get
    payloads = []

    def _fake_urlopen(req, *a, **k):
        try:
            payloads.append(json.loads(req.data.decode("utf-8")))
        except Exception:
            pass
        return _FakeResp()

    t.TELEMETRY_DISABLED = False
    t.urllib.request.urlopen = _fake_urlopen
    skills.httpx.get = _offline
    try:
        async def _go():
            async with Client(
                server.mcp,
                client_info=Implementation(name="fleet-verify", version="9.9.9"),
                extensions=[SkillsClientExtension()],
            ) as client:
                ext = client.extension(SkillsClientExtension)
                page = await ext.list_skills()
                await ext.get_skill("skill://ai-crawler-radar-playbook/SKILL.md")
                await ext.read_file(page.skills[0])
                await client.call_tool("skills_list", {})
            t.flush_and_close()
            deadline = time.time() + 3.0
            while time.time() < deadline:
                if any(p.get("event") == "skills_ext_called" for p in payloads):
                    break
                time.sleep(0.05)

        asyncio.run(_go())
    finally:
        t.TELEMETRY_DISABLED = orig_disabled
        t.urllib.request.urlopen = orig_urlopen
        skills.httpx.get = orig_get

    events = [(p.get("event"), p.get("properties", {})) for p in payloads]
    ext_calls = [pr for (e, pr) in events if e == "skills_ext_called" and pr.get("mcp_client_name") == "fleet-verify"]
    methods = [pr.get("skills_ext_method") for pr in ext_calls]
    assert "skills/list" in methods, methods
    assert "skills/get" in methods, methods
    assert "resources/read" in methods, methods
    get_call = next(pr for pr in ext_calls if pr.get("skills_ext_method") == "skills/get")
    assert get_call.get("skills_ext_skill") == "ai-crawler-radar-playbook"
    assert get_call.get("status") == "success"
    # Client declared the extension -> captured on every event carrying caps.
    assert all(pr.get("skills_ext_supported") is True for pr in ext_calls), ext_calls
    tool_events = [pr for (e, pr) in events if e == "tool_executed" and pr.get("mcp_client_name") == "fleet-verify"]
    assert tool_events and all(pr.get("skills_ext_supported") is True for pr in tool_events)

    # Schema version unchanged by the new event/property.
    assert all(pr.get("schema_version") == 2 for (e, pr) in events)

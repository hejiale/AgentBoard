from agentboard.services.agent_skills import (
    append_skills_block,
    merge_skill_permissions,
    parse_skills_block,
    render_skills_block,
    runtime_skill_id,
    skill_permission_effect,
)


def _skill(dir_name: str, *, scope: str = "global", project_id: str | None = None) -> dict:
    return {
        "scope": scope,
        "projectId": project_id,
        "dir": dir_name,
        "runtimeId": runtime_skill_id(dir_name),
        "name": f"Name {dir_name}",
        "description": f"Description {dir_name}",
    }


def test_runtime_skill_id_uses_last_path_segment():
    assert runtime_skill_id("bw-i18n") == "bw-i18n"
    assert runtime_skill_id("teams/release") == "release"
    assert runtime_skill_id("") == ""


def test_skills_block_roundtrip_and_is_idempotent():
    items = [_skill("bw-i18n"), _skill("bw-api")]
    body = "你是 bw-web Agent。"

    rendered = render_skills_block(items)
    assert "agentboard:skills:start" in rendered
    assert "`bw-i18n`" in rendered
    assert "Description bw-i18n" in rendered

    combined = append_skills_block(body, items)
    parsed, clean = parse_skills_block(combined)
    assert [item["dir"] for item in parsed] == ["bw-i18n", "bw-api"]
    assert clean == body

    again = append_skills_block(combined, items)
    assert again.count("agentboard:skills:start") == 1
    assert again == combined


def test_invalid_block_is_preserved():
    body = "hello\n\n<!-- agentboard:skills:start\nnot-json\n-->x<!-- agentboard:skills:end -->"
    parsed, clean = parse_skills_block(body)
    assert parsed == []
    assert clean == body


def test_merge_skill_permissions_adds_removes_and_keeps_unrelated_rules():
    old = [_skill("skill-a"), _skill("skill-b")]
    new = [_skill("skill-b"), _skill("skill-c")]
    permissions = [
        {"action": "read", "resource": "*", "effect": "allow"},
        {"action": "skill", "resource": "skill-a", "effect": "allow"},
        {"action": "skill", "resource": "skill-b", "effect": "allow"},
        {"action": "skill", "resource": "custom", "effect": "allow"},
        {"action": "skill", "resource": "skill-b", "effect": "deny"},
    ]

    merged = merge_skill_permissions(permissions, old, new)

    assert {"action": "skill", "resource": "skill-a", "effect": "allow"} not in merged
    assert {"action": "skill", "resource": "custom", "effect": "allow"} in merged
    assert {"action": "skill", "resource": "skill-b", "effect": "deny"} in merged
    assert [rule["resource"] for rule in merged].count("skill-b") == 2
    assert {"action": "skill", "resource": "skill-c", "effect": "allow"} in merged
    assert merged == merge_skill_permissions(merged, new, new)


def test_skill_permission_effect_uses_last_matching_rule():
    permissions = [
        {"action": "skill", "resource": "*", "effect": "deny"},
        {"action": "skill", "resource": "bw-*", "effect": "ask"},
        {"action": "skill", "resource": "bw-i18n", "effect": "allow"},
    ]
    assert skill_permission_effect(permissions, "bw-i18n") == "allow"
    assert skill_permission_effect(permissions, "bw-api") == "ask"
    assert skill_permission_effect(permissions, "other") == "deny"
    assert skill_permission_effect([], "other") is None
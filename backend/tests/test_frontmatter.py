from agentboard.services.frontmatter import (
    agent_meta,
    dump_agent_markdown,
    split_frontmatter,
)


def test_roundtrip_preserves_body_and_permissions():
    payload = {
        "description": "bw-web 前端开发",
        "mode": "primary",
        "model": "anthropic/claude-sonnet-5-5#high",
        "color": "#1f6f5c",
        "steps": 12,
        "hidden": False,
        "permissions": [
            {"action": "edit", "resource": "*", "effect": "allow"},
            {"action": "shell", "resource": "git push *", "effect": "ask"},
        ],
    }
    body = "# 角色\n\n你是 bw-web 前端开发 Agent。\n"
    text = dump_agent_markdown(agent_meta(payload), body)
    meta, parsed_body, had = split_frontmatter(text)

    assert had is True
    assert meta["description"] == payload["description"]
    assert meta["model"] == payload["model"]
    assert meta["permissions"][1] == payload["permissions"][1]
    assert parsed_body.strip() == body.strip()
    assert "hidden" not in meta


def test_missing_frontmatter_is_tolerated():
    meta, body, had = split_frontmatter("just a prompt")
    assert had is False
    assert meta == {}
    assert body == "just a prompt"


def test_unicode_description_is_not_escaped():
    text = dump_agent_markdown({"description": "中文说明", "mode": "primary"}, "hello")
    assert "中文说明" in text
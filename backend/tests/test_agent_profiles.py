from agentboard.services.agent_profiles import (
    build_route_table,
    default_profile,
    detect_route_conflicts,
    normalize_profile,
    prompt_warnings,
    read_route_log,
    read_route_log_with_warning,
    route_preview,
    validate_profile,
)


def _profile(**overrides):
    data = default_profile()
    data.update(overrides)
    return normalize_profile(data)


def test_build_route_table_orders_by_capability():
    agents = [
        {
            "id": "bw-ui",
            "description": "ui",
            "profile": _profile(
                capabilities=["ui"],
                triggers=["UI图"],
                allowPaths=["src/pages/**"],
            ),
        },
        {
            "id": "bw-api",
            "description": "api",
            "profile": _profile(
                capabilities=["api"],
                triggers=["swagger"],
                allowPaths=["src/api/**"],
            ),
        },
        {
            "id": "api-doctor",
            "description": "debug",
            "profile": _profile(capabilities=["debug"], triggers=["报错"]),
        },
    ]

    routes = build_route_table(agents)

    assert [item["agent"] for item in routes] == ["bw-api", "bw-ui", "api-doctor"]
    assert routes[1]["blockedBy"]


def test_route_priority_overrides_capability_rank():
    agents = [
        {
            "id": "bw-api",
            "description": "api",
            "profile": _profile(
                capabilities=["api"],
                triggers=["swagger"],
                allowPaths=["src/api/**"],
            ),
        },
        {
            "id": "api-doctor",
            "description": "debug",
            "profile": _profile(
                capabilities=["debug"],
                triggers=["swagger"],
                routePriority=50,
            ),
        },
    ]

    routes = build_route_table(agents)
    result = route_preview("swagger 生成 api", agents)

    assert [item["agent"] for item in routes] == ["api-doctor", "bw-api"]
    assert result["matched"]["agent"] == "api-doctor"


def test_permission_boundary_errors_block_wildcards():
    from agentboard.services.agent_profiles import permission_boundary_errors

    errors = permission_boundary_errors(
        [
            {"action": "shell", "resource": "*", "effect": "allow"},
            {"action": "edit", "resource": "*", "effect": "allow"},
            {"action": "edit", "resource": "apps/*/src/**", "effect": "allow"},
            {"action": "shell", "resource": "*", "effect": "ask"},
        ]
    )

    assert len(errors) == 2
    assert any("shell" in item for item in errors)
    assert any("edit" in item for item in errors)


def test_subagent_is_not_routed():
    agents = [
        {
            "id": "bw-fe-review",
            "description": "review",
            "mode": "subagent",
            "profile": _profile(capabilities=["review"], triggers=["审查"]),
        }
    ]

    assert build_route_table(agents) == []
    result = route_preview("代码审查", agents)
    assert result["matched"] is None
    assert result["candidates"][0]["available"] is False


def test_route_preview_prefers_api_doctor_for_ui_error():
    agents = [
        {
            "id": "bw-ui",
            "description": "ui",
            "profile": _profile(capabilities=["ui"], triggers=["UI图"]),
        },
        {
            "id": "api-doctor",
            "description": "debug",
            "profile": _profile(capabilities=["debug"], triggers=["报错"]),
        },
    ]

    result = route_preview("UI图实现页面，接口报错 500", agents)

    assert result["matched"]["agent"] == "api-doctor"
    ui = next(item for item in result["candidates"] if item["agent"] == "bw-ui")
    assert ui["blocked"] is True


def test_detect_route_conflicts():
    agents = [
        {
            "id": "bw-ui",
            "description": "ui",
            "profile": _profile(capabilities=["ui"], triggers=["页面"]),
        },
        {
            "id": "bw-ui-2",
            "description": "ui2",
            "profile": _profile(capabilities=["ui"], triggers=["页面"]),
        },
    ]

    conflicts = detect_route_conflicts(agents, samples=["按页面实现 UI"])

    assert conflicts
    assert "bw-ui" in conflicts[0]["agents"]
    assert "bw-ui-2" in conflicts[0]["agents"]


def test_read_route_log_returns_latest_first(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "agent-routes.jsonl").write_text(
        "\n".join(
            [
                '{"at":"1","text":"a","agent":null,"reason":"no-route","image":false}',
                '{"at":"2","text":"b","agent":"bw-ui","reason":"matched","image":false}',
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    items = read_route_log(tmp_path, limit=1)

    assert len(items) == 1
    assert items[0]["agent"] == "bw-ui"


def test_read_route_log_handles_binary_stream(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "agent-routes.jsonl").write_bytes(b"\x88\x00\x01\x02not-utf8")

    items, warning = read_route_log_with_warning(tmp_path)

    assert items == []
    assert warning and "白名单" in warning


def test_profile_validation_and_prompt_warnings():
    profile = _profile(capabilities=["ui"], triggers=[], owner="", version="")

    warnings = validate_profile("bw-ui", profile)
    assert any("triggers" in item for item in warnings)
    assert any("allowPaths" in item for item in warnings)
    assert any("owner" in item for item in warnings)

    prompt = "x" * 20_001 + " password=abc123456"
    prompt_issues = prompt_warnings(prompt)
    assert any("过长" in item for item in prompt_issues)
    assert any("敏感信息" in item for item in prompt_issues)
from agentboard.services.browser import BrowserManager
from agentboard.services.browser_urls import (
    is_skippable_link_text,
    normalize_url,
    origin_key,
    scan_candidate,
)


def test_normalize_url_handles_relative_paths_and_routes():
    assert normalize_url("/orders/", "http://127.0.0.1:3010/app") == (
        "http://127.0.0.1:3010/orders"
    )
    # Keep SPA hash routes, drop decorative anchors.
    assert normalize_url("http://localhost:3010/#/users") == "http://localhost:3010/#/users"
    assert normalize_url("http://localhost:3010/guide#install") == "http://localhost:3010/guide"
    # Drop default ports and normalize host casing.
    assert normalize_url("HTTP://Example.COM:80/A/") == "http://example.com/A"


def test_scan_candidate_stays_on_same_origin_and_skips_noise():
    origin = origin_key("http://127.0.0.1:3010/")

    assert scan_candidate("/dashboard", "http://127.0.0.1:3010/", origin) == (
        "http://127.0.0.1:3010/dashboard"
    )
    assert scan_candidate("https://example.com/", "http://127.0.0.1:3010/", origin) is None
    assert scan_candidate("/assets/app.js", "http://127.0.0.1:3010/", origin) is None
    assert scan_candidate("/logout", "http://127.0.0.1:3010/", origin) is None
    assert scan_candidate("/orders/delete/42", "http://127.0.0.1:3010/", origin) is None
    assert scan_candidate("mailto:test@example.com", "http://127.0.0.1:3010/", origin) is None


def test_skippable_link_text_matches_session_actions():
    assert is_skippable_link_text("退出登录")
    assert is_skippable_link_text("Sign out")
    assert not is_skippable_link_text("订单管理")


def test_login_url_helpers():
    assert BrowserManager._looks_like_login_url("http://localhost:3010/login")
    assert BrowserManager._looks_like_login_url("http://localhost:3010/auth/sign-in")
    assert not BrowserManager._looks_like_login_url("http://localhost:3010/home")
    assert BrowserManager._login_url_candidates("http://localhost:3010/app") == [
        "http://localhost:3010/app/login",
        "http://localhost:3010/login",
    ]
    assert BrowserManager._login_succeeded({"attempted": True, "ok": True})
    assert not BrowserManager._login_succeeded({"attempted": False, "ok": False})
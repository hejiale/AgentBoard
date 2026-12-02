from agentboard.services.opencode import _prepare_cli_prompt, run_cli
from agentboard.services.text_clean import looks_corrupted, strip_control_chars


def test_strip_control_chars_removes_nul_but_keeps_whitespace():
    text = "第一行\x00\n第二行\t结束\r\n"
    assert strip_control_chars(text) == "第一行\n第二行\t结束\r\n"


def test_strip_control_chars_is_noop_for_empty_text():
    assert strip_control_chars("") == ""


def test_looks_corrupted_detects_replacement_heavy_body():
    assert looks_corrupted("你是 Agent。\x00" * 3 + "\ufffd" * 40)
    assert not looks_corrupted("你是 OpenCode Agent 提示词编写助手。")


def test_prepare_cli_prompt_flattens_and_drops_nul():
    prompt = "第一行\x00\n\n第二行\r\n& | < > ^ % \"结束\""
    prepared = _prepare_cli_prompt(prompt)

    assert "\x00" not in prepared
    assert "\n" not in prepared
    assert prepared == "第一行；第二行；＆ ｜ ＜ ＞ ＾ ％ “结束“"


def test_run_cli_never_passes_nul_to_subprocess(monkeypatch):
    captured: dict[str, list[str]] = {}
    monkeypatch.setattr("shutil.which", lambda name: "C:/bin/opencode.exe")

    class FakeProc:
        returncode = 0
        stdout = ""
        stderr = ""

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        return FakeProc()

    monkeypatch.setattr("subprocess.run", fake_run)

    run_cli(["run", "有\x00空字节的提示词"])

    assert all("\x00" not in arg for arg in captured["cmd"])
    assert captured["cmd"][-1] == "有空字节的提示词"

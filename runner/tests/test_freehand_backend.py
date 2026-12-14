"""The freehand base (microsoft/FreeHand, PyPI `freehand-ai`), pinned at 0.1.5.

Two kinds of evidence, kept apart:

  * MEASURED (2026-12-14, 0.1.5 from the hashed lock, against a scripted stand-in for a
    chat-completions provider): the streams under fixtures/freehand/ are FreeHand's own output,
    unchanged, and the tests named `..._captured...` read them. Also measured there and pinned
    here: the stored working directory a resumed session runs in, the PATH a command loses in
    FreeHand's login shell, the result line a command ends with, and what a refused key says.
  * READ IN THE SOURCE, not captured: the events the remaining normaliser tests build by hand
    (statuses other than done/replied/error, a schema other than 1, calls that overlap). No run
    has produced those yet. No turn with a real model has run at all.

Each test pins one thing that would otherwise fail silently:

  * the prompt and the connection's key, neither of which may reach the command line or the CLI's
    environment
  * the workspace marked trusted, without which FreeHand leaves the instruction file and the
    skills out and says so only on stderr
  * a resumed session pointed at this turn's relay, because FreeHand ignores the address flags on
    a resume and keeps the one it stored
  * an event schema other than the one this was written for, refused rather than read
"""
import json
import pathlib
import sys
import tempfile

import pytest
from fastapi import HTTPException

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import server  # noqa: E402
from server import (Auth, BACKENDS, CHECKPOINT_EXCLUDE, FREEHAND_BIN,  # noqa: E402
                    _BRIDGED_TRANSPORTS, _PINNED_INSTRUCTIONS, _agent_doc_path,
                    _build_freehand, _freehand_eof, _freehand_home, _freehand_to_claude,
                    _resume_lost, _write_skills)

UP = "https://up.example/v1"
SID = "20261213-101500-a1b2c3"


def _ws() -> str:
    return tempfile.mkdtemp(prefix="fh-")


def _build(ws, env=None, key="", **kw):
    env = {} if env is None else env
    argv = _build_freehand("openai-api", Auth(base_url=UP, api_key=key), "gpt-6.2-sol",
                           kw.pop("prompt", "hi"), ws, env, **kw)
    return argv, env


def _settings(ws, env) -> dict:
    return json.loads((_freehand_home(env, ws) / "config.json").read_text(encoding="utf-8"))


def _stored(ws, env, sid=SID, **cfg) -> pathlib.Path:
    d = _freehand_home(env, ws) / "sessions" / sid
    d.mkdir(parents=True)
    (d / "config.json").write_text(json.dumps({"provider": "openai-chat", "model": "gpt-6.2-sol",
                                                "api_base": "http://127.0.0.1:1/v1",
                                                "api_key_env": "OLD", **cfg}), encoding="utf-8")
    return d


def _norm(lines, model="gpt-6.2-sol"):
    state: dict = {"model": model, "final": ""}
    out = []
    for ln in lines:
        out += _freehand_to_claude(ln, state)
    return out, state


def _blocks(events, kind):
    return [b for ev in events for b in ((ev.get("message") or {}).get("content") or [])
            if b.get("type") == kind]


SESSION = {"type": "session", "schema": 1, "id": SID, "path": f"/x/sessions/{SID}",
           "version": "0.1.5", "resumed": False}
USAGE = {"model_calls": 2, "tool_calls": 1, "input_tokens": 900, "cached_tokens": 0,
         "cache_write_tokens": 0, "output_tokens": 40, "cost_usd": 0.01}


# ── registration ─────────────────────────────────────────────────────────────

def test_the_base_is_registered():
    assert BACKENDS["freehand"]["providers"]
    assert BACKENDS["freehand"]["normalize"] is _freehand_to_claude
    assert getattr(_freehand_to_claude, "eof", None) is _freehand_eof


def test_the_instruction_file_is_agents_md():
    assert _agent_doc_path("/w", "freehand").name == "AGENTS.md"


def test_a_resumed_conversation_is_handed_an_edited_instruction_file():
    # FreeHand sends its instructions once, in a session's first message
    assert "freehand" in _PINNED_INSTRUCTIONS


def test_an_sse_server_is_bridged_because_freehand_has_no_sse_client():
    assert _BRIDGED_TRANSPORTS["freehand"] == ("sse",)


def test_the_settings_file_never_rides_a_checkpoint_and_the_sessions_do():
    assert "./.harness/home/.freehand/config.json" in CHECKPOINT_EXCLUDE
    assert not any(x.rstrip("/").endswith(".freehand") or "/.freehand/sessions" in x
                   for x in CHECKPOINT_EXCLUDE)


def test_skills_land_in_freehands_own_root_outside_the_workspace_the_person_collects():
    ws = _ws()
    _write_skills(ws, [{"name": "probe", "description": "d", "content": "# probe\nbody"}], "freehand")
    assert (pathlib.Path(ws) / ".harness" / "home" / ".freehand" / "skills" / "probe" / "SKILL.md").is_file()


# ── the command ──────────────────────────────────────────────────────────────

def test_the_prompt_is_read_from_standard_input_and_is_not_on_the_command_line():
    argv, _ = _build(_ws(), prompt="SECRET-PROMPT-TOKEN")
    assert argv[0] == FREEHAND_BIN
    assert argv[-2:] == ["-p", "-"]
    assert "--json" in argv
    assert not any("SECRET-PROMPT-TOKEN" in part for part in argv)


def test_a_new_session_names_the_wire_the_address_and_the_key_variable():
    argv, env = _build(_ws())
    assert argv[argv.index("--provider") + 1] == "openai-chat"
    assert argv[argv.index("--api-base") + 1] == UP
    name = argv[argv.index("--api-key-env") + 1]
    assert name in env
    assert argv[argv.index("--model") + 1] == "gpt-6.2-sol"
    assert "--resume" not in argv


def test_a_keyed_turn_gets_the_relays_placeholder_and_not_the_connections_key():
    argv, env = _build(_ws(), key="sk-the-real-key")
    assert argv[argv.index("--api-base") + 1].startswith("http://127.0.0.1:")
    assert "sk-the-real-key" not in json.dumps(env)
    assert not any("sk-the-real-key" in part for part in argv)


def test_freehand_keeps_everything_under_the_sessions_own_home():
    ws = _ws()
    env = {"HOME": str(pathlib.Path(ws) / ".harness" / "home")}
    _build(ws, env=env)
    assert env["FREEHAND_HOME"] == str(pathlib.Path(ws) / ".harness" / "home" / ".freehand")


def test_an_unknown_provider_is_refused():
    with pytest.raises(HTTPException):
        _build_freehand("nope", Auth(base_url=UP, api_key=""), "m", "hi", _ws(), {})


# ── the settings ─────────────────────────────────────────────────────────────

def test_the_workspace_is_marked_trusted_so_the_instruction_file_is_read():
    ws = _ws()
    _, env = _build(ws)
    assert _settings(ws, env)["projects"][str(pathlib.Path(ws).resolve())] == "trusted"


def test_a_repository_above_the_workspace_is_marked_trusted_too():
    root = pathlib.Path(_ws())
    (root / ".git").mkdir()
    ws = root / "task"
    ws.mkdir()
    _, env = _build(str(ws))
    projects = _settings(str(ws), env)["projects"]
    assert projects[str(root.resolve())] == "trusted" and projects[str(ws.resolve())] == "trusted"


def test_servers_are_written_in_freehands_two_shapes():
    ws = _ws()
    _, env = _build(ws, mcp_servers=[
        {"name": "files", "command": ["node", "srv.mjs"], "args": ["--x"], "env": {"A": "1"}},
        {"name": "docs", "url": "https://example.test/mcp", "headers": {"X-One": "v"}},
        {"name": "empty"}])
    assert _settings(ws, env)["mcp_servers"] == {
        "files": {"command": "node", "args": ["srv.mjs", "--x"], "env": {"A": "1"}},
        "docs": {"url": "https://example.test/mcp", "headers": {"X-One": "v"}}}


def test_a_turn_with_no_servers_writes_none_and_drops_last_turns():
    ws = _ws()
    _, env = _build(ws, mcp_servers=[{"name": "docs", "url": "https://example.test/mcp"}])
    _build(ws, env=env)
    assert "mcp_servers" not in _settings(ws, env)


# ── resume ───────────────────────────────────────────────────────────────────

def test_the_session_is_resumed_only_when_the_store_has_it():
    ws = _ws()
    argv, env = _build(ws, resume_session_id=SID)
    assert "--resume" not in argv
    assert _resume_lost("freehand", argv, SID, ws) == SID
    _stored(ws, env)
    argv, _ = _build(ws, env=env, resume_session_id=SID)
    assert argv[argv.index("--resume") + 1] == SID
    assert _resume_lost("freehand", argv, SID, ws) is None


def test_a_prefix_of_another_conversations_id_does_not_open_it():
    ws = _ws()
    _, env = _build(ws)
    _stored(ws, env)
    argv, _ = _build(ws, env=env, resume_session_id=SID[:10])
    assert "--resume" not in argv


@pytest.mark.parametrize("bad", ["../x", "..", "a/b", ".hidden"])
def test_an_id_that_is_a_path_is_never_looked_up(bad):
    argv, _ = _build(_ws(), resume_session_id=bad)
    assert "--resume" not in argv


def test_a_resumed_session_is_pointed_at_this_turns_relay():
    ws = _ws()
    _, env = _build(ws)
    d = _stored(ws, env, bash_timeout_s=77)
    argv, env = _build(ws, env=env, key="sk-the-real-key", resume_session_id=SID)
    cfg = json.loads((d / "config.json").read_text(encoding="utf-8"))
    assert cfg["api_base"].startswith("http://127.0.0.1:") and cfg["api_base"] != "http://127.0.0.1:1/v1"
    assert cfg["api_key_env"] in env and cfg["api_key_env"] != "OLD"
    assert cfg["bash_timeout_s"] == 77 and cfg["provider"] == "openai-chat"   # the rest is kept
    # the address flags are ignored on a resume and answered with a line on stderr, so none is sent
    assert not {"--provider", "--api-base", "--api-key-env"} & set(argv)
    assert argv[argv.index("--model") + 1] == "gpt-6.2-sol"


# ── the stream ───────────────────────────────────────────────────────────────

def test_a_turn_reports_the_session_the_text_the_call_and_the_answer():
    events, _ = _norm([
        SESSION,
        {"type": "model_call", "turn": 1},
        {"type": "reasoning", "delta": "thinking"},
        {"type": "text", "delta": "I will "},
        {"type": "text", "delta": "look."},
        {"type": "tool_start", "name": "bash", "args": {"command": "ls"}},
        {"type": "tool_end", "name": "bash", "result": "a.txt\n"},
        {"type": "model_call", "turn": 2},
        {"type": "text", "delta": "One file."},
        {"type": "result", "status": "done", "summary": "One file.", "session": "/x", "model": "m",
         "usage": USAGE}])
    assert events[0] == {"type": "system", "subtype": "init", "session_id": SID, "model": "gpt-6.2-sol"}
    assert [b["text"] for b in _blocks(events, "text")] == ["I will ", "look.", "One file."]
    (use,), (res,) = _blocks(events, "tool_use"), _blocks(events, "tool_result")
    assert use["name"] == "bash" and use["input"] == {"command": "ls"}
    assert res["tool_use_id"] == use["id"] and res["content"] == "a.txt\n"
    assert events[-1]["type"] == "result" and events[-1]["subtype"] == "success"
    assert events[-1]["result"] == "One file."


def test_the_results_running_totals_are_not_reported_as_this_turns_usage():
    events, _ = _norm([SESSION, {"type": "result", "status": "replied", "summary": "ok", "usage": USAGE}])
    assert events[-1]["usage"] == {}


def test_the_answer_is_the_last_messages_text_when_the_result_carries_none():
    events, _ = _norm([SESSION, {"type": "model_call", "turn": 1}, {"type": "text", "delta": "aside"},
                       {"type": "model_call", "turn": 2}, {"type": "text", "delta": "answer"},
                       {"type": "result", "status": "done", "summary": None}])
    assert events[-1]["result"] == "answer"


def test_two_open_calls_are_each_answered_once():
    events, _ = _norm([SESSION,
                       {"type": "tool_start", "name": "bash", "args": {"command": "a"}},
                       {"type": "tool_start", "name": "bash", "args": {"command": "b"}},
                       {"type": "tool_end", "name": "bash", "result": "A"},
                       {"type": "tool_end", "name": "bash", "result": "B"}])
    uses, results = _blocks(events, "tool_use"), _blocks(events, "tool_result")
    assert [r["tool_use_id"] for r in results] == [u["id"] for u in uses]
    assert len({u["id"] for u in uses}) == 2


def test_arguments_that_are_not_an_object_are_kept_and_not_dropped():
    events, _ = _norm([SESSION, {"type": "tool_start", "name": "bash", "args": "ls -la"}])
    assert _blocks(events, "tool_use")[0]["input"] == {"arguments": "ls -la"}


@pytest.mark.parametrize("status,summary,expect", [
    ("error", "401 from the provider", "401 from the provider"),
    ("stopped_max_turns", "max_turns=1000 reached", "max_turns=1000 reached"),
    ("stopped_usage_limit", "", "the usage limit was reached"),
    ("interrupted", "", "the turn was stopped")])
def test_a_turn_that_did_not_end_with_a_reply_is_an_error_with_its_reason(status, summary, expect):
    events, _ = _norm([SESSION, {"type": "result", "status": status, "summary": summary}])
    assert events[-1]["is_error"] and events[-1]["result"] == expect


def test_a_credentials_problem_before_any_session_is_reported():
    # cli.py run_print prints this one line and exits 2 when the session has nothing to sign with
    events, state = _norm([{"type": "result", "status": "error", "summary": "No API key."}])
    assert events == [{"type": "result", "subtype": "error", "is_error": True, "usage": {},
                       "result": "No API key."}]
    assert _freehand_eof(state, 2) == []


def test_another_event_schema_is_refused_once_and_nothing_after_it_is_read():
    events, state = _norm([{**SESSION, "schema": 2}, {"type": "text", "delta": "x"},
                           {"type": "result", "status": "done", "summary": "x"}])
    assert len(events) == 1 and events[0]["is_error"] and "schema 2" in events[0]["result"]
    assert _freehand_eof(state, 0) == []


def test_a_run_killed_before_its_result_is_an_error_with_no_reason_of_ours():
    _, state = _norm([SESSION, {"type": "text", "delta": "half"}])
    assert _freehand_eof(state, 130) == [{"type": "result", "subtype": "error", "is_error": True,
                                          "result": "", "usage": {}}]


def test_a_stream_that_ended_cleanly_without_a_result_keeps_what_was_said():
    _, state = _norm([SESSION, {"type": "text", "delta": "said"}])
    assert _freehand_eof(state, 0)[0]["result"] == "said"


def test_a_disabled_tool_is_asked_off_in_the_instructions():
    """FreeHand has no setting that withholds a tool, so the gateway's catalog says "instruction"
    for it; that word is only true if the runner does the asking."""
    assert "freehand" in server._TOOLS_OFF_BY_REQUEST
    note = server._disabled_tools_note("freehand", ["mcp__probe__echo"])
    assert "mcp__probe__echo" in note and "Disabled tools" in note
    assert server._disabled_tools_note("freehand", []) == ""


# ── captured from 0.1.5 (fixtures/freehand/README.md) ────────────────────────────────────────
FIX = pathlib.Path(__file__).resolve().parent / "fixtures" / "freehand"


def _captured(name):
    return [json.loads(line) for line in (FIX / name).read_text(encoding="utf-8").splitlines() if line.strip()]


def test_a_captured_first_turn_reads_as_a_session_a_call_its_result_and_the_answer():
    events, state = _norm(_captured("first_turn.ndjson"))
    assert events[0]["type"] == "system" and events[0]["session_id"] == "20261214-043707-c83d0c"
    (use,) = _blocks(events, "tool_use")
    (res,) = _blocks(events, "tool_result")
    assert use["name"] == "bash" and use["input"] == {"command": "echo PROBE-FILE > made.txt && cat made.txt"}
    assert res["tool_use_id"] == use["id"] and res["is_error"] is False and res["content"].startswith("PROBE-FILE")
    assert "".join(b["text"] for b in _blocks(events, "text")) == "DONE-ONE"
    assert events[-1]["subtype"] == "success" and events[-1]["result"] == "DONE-ONE"


def test_a_captured_resumed_turns_running_totals_are_not_its_usage():
    lines = _captured("resumed_turn.ndjson")
    assert lines[-1]["status"] == "replied" and lines[-1]["usage"]["model_calls"] == 3   # one call this turn
    events, _ = _norm(lines)
    assert events[-1]["subtype"] == "success" and events[-1]["usage"] == {}


def test_a_captured_command_that_exits_non_zero_is_an_error_result():
    events, _ = _norm(_captured("failed_commands.ndjson"))
    results = _blocks(events, "tool_result")
    assert len(results) == 2 and all(r["is_error"] for r in results)
    assert all("[exit 127" in r["content"] for r in results)
    assert events[-1]["subtype"] == "success"       # the turn itself went on and answered


def test_a_captured_refused_key_keeps_the_providers_words_and_drops_freehands_advice():
    lines = _captured("refused_key.ndjson")
    assert "freehand login" in lines[-1]["summary"] and "$HR_FREEHAND_API_KEY" in lines[-1]["summary"]
    events, _ = _norm(lines)
    last = events[-1]
    assert last["subtype"] == "error" and last["is_error"] is True
    assert "HTTP 401" in last["result"] and "STAND-IN-401" in last["result"]
    assert "freehand login" not in last["result"] and "HR_FREEHAND_API_KEY" not in last["result"]


def test_a_captured_turn_stopped_in_a_command_ends_as_an_error_with_no_reason_of_ours():
    lines = _captured("stopped_in_a_command.ndjson")
    assert [x["type"] for x in lines] == ["session", "model_call", "tool_start"]
    events, state = _norm(lines)
    (end,) = server._freehand_eof(state, 130)
    assert end["subtype"] == "error" and end["result"] == ""


# ── measured on 0.1.5, 2026-12-14 ────────────────────────────────────────────────────────────
def test_a_resumed_session_runs_in_this_turns_workspace_and_not_the_one_it_stored():
    """A workspace restored at another path: FreeHand ran `pwd` in the stored path, which it had
    made again, empty."""
    ws = _ws()
    _, env = _build(ws)
    d = _stored(ws, env, workdir="/somewhere/else")
    _build(ws, env=env, resume_session_id=SID)
    assert json.loads((d / "config.json").read_text(encoding="utf-8"))["workdir"] == str(pathlib.Path(ws).resolve())


def test_the_turns_path_is_put_back_for_freehands_login_shell():
    """`bash -lc` reads /etc/profile, which sets PATH afresh; ~/.bash_profile is read after it."""
    ws = _ws()
    env = {"HOME": str(pathlib.Path(ws) / ".harness" / "home"), "PATH": "/data/agent-tools/bin:/an odd dir/bin:/usr/bin"}
    _build(ws, env)
    text = (pathlib.Path(env["HOME"]) / ".bash_profile").read_text()
    assert "export PATH='/data/agent-tools/bin:/an odd dir/bin:/usr/bin'" in text
    assert "./.harness/home/.bash_profile" in CHECKPOINT_EXCLUDE


def test_freehands_own_folder_is_not_put_on_the_path():
    """With `freehand` not on its PATH, FreeHand tells the model its own interpreter by full path
    (session.py own_command), which a login shell cannot lose. Putting the venv's bin on PATH
    would also hand the agent that venv's python as `python`."""
    ws, env = _ws(), {"PATH": "/usr/bin"}
    _build(ws, env)
    assert str(pathlib.Path(FREEHAND_BIN).parent) not in env["PATH"].split(":")

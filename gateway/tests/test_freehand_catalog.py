"""FreeHand in the gateway: what it is offered, and that nothing here says more than the runner does.

Nothing in this file is measured against a running FreeHand. It holds the gateway's tables to the
runner's, and to three facts read from FreeHand's source at v0.1.5:

  * the model has ONE tool, `bash`, and no setting withholds it, so the catalog offers no switch:
    a switch would report a tool as off while it is callable (UHP section 4.3);
  * the runner names FreeHand's `openai-chat` provider, so every connection is wired to a provider
    the runner's builder takes, and the base sits with the chat-completions bases;
  * no model has run on it, so it is still qualifying and starts with the chat bases' default and
    the model that default always sits beside (test_sonnet_5_5.py), nothing more.
"""
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "runner"))
os.environ.setdefault("HR_BACKING", "local")
import app as A  # noqa: E402
from server import BACKENDS, FREEHAND_DEFAULT_MODEL, FREEHAND_PROVIDERS  # noqa: E402


def test_the_catalog_offers_no_tool_switch_and_claims_no_hard_enforcement():
    entry = A._BASE_CATALOG["freehand"]
    assert entry["backend"] == "freehand"
    assert entry["tools"] == []
    assert entry["tool_enforcement"] == "instruction"


def test_every_connection_is_wired_to_a_provider_the_runner_takes():
    wired = {conn: prov for (conn, base), prov in A._INTEGRATION_WIRING.items() if base == "freehand"}
    assert wired, "freehand is wired to no connection"
    assert set(wired.values()) <= set(FREEHAND_PROVIDERS), (
        f"wired to a provider the runner's builder refuses: {set(wired.values()) - set(FREEHAND_PROVIDERS)}")
    assert set(BACKENDS["freehand"]["providers"]) == set(FREEHAND_PROVIDERS)


def test_it_starts_with_two_models_and_is_still_qualifying():
    cat = A._MODEL_CATALOG["freehand"]
    assert cat["default"] == A._CHAT_BASE_DEFAULT
    assert cat["models"] == [A._CHAT_BASE_DEFAULT, "claude-sonnet-5"]
    assert FREEHAND_DEFAULT_MODEL == cat["default"]
    assert "freehand" in A._STILL_QUALIFYING


def test_it_is_a_chat_completions_base():
    assert "freehand" in A.CHAT_ONLY_BACKENDS

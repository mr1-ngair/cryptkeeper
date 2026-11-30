import threading
import time
from types import SimpleNamespace

import guardians as guardians_module
from guardians import DynamicGuardian


def test_wrong_answers_escalate_stage_scale_mood_and_taunt():
    guardian = DynamicGuardian("LOW")
    guardian._api_key = None

    calm = guardian.state("folder_selected")
    assert (calm["stage"], calm["scale"], calm["intensity"], calm["mood"]) == (
        0,
        1.0,
        0.0,
        "idle",
    )

    states = [guardian.on_wrong_answer() for _ in range(3)]
    assert [state["stage"] for state in states] == [1, 2, 3]
    assert [state["scale"] for state in states] == [1.25, 1.55, 1.9]
    assert [state["mood"] for state in states] == [
        "suspicious",
        "angry",
        "lockdown",
    ]
    assert [state["expression"] for state in states] == [
        "scare",
        "scare",
        "lockdown",
    ]
    assert [state["intensity"] for state in states] == [0.3, 0.65, 1.0]
    assert [state["vignette_opacity"] for state in states] == [
        0.16,
        0.32,
        0.55,
    ]
    assert len(states[0]["dialogue"]) > len(states[1]["dialogue"]) > len(
        states[2]["dialogue"]
    )


def test_correct_answer_resets_escalation_and_unlocks():
    guardian = DynamicGuardian("LOW")
    guardian._api_key = None
    guardian.on_wrong_answer()
    guardian.on_wrong_answer()

    unlocked = guardian.on_correct_answer()

    assert unlocked["mood"] == "unlocked"
    assert unlocked["failed_attempts"] == 0
    assert unlocked["stage"] == 0
    assert unlocked["scale"] == 1.0
    assert unlocked["intensity"] == 0.0
    assert unlocked["expression"] == "smile"


def test_question_and_answer_states_include_exchange_context():
    guardian = DynamicGuardian("LOW")
    guardian._api_key = None

    asked = guardian.on_question_asked("Where is the lantern?", 1, 2)
    approved = guardian.on_correct_answer("What opens the gate?", 2, 2)

    assert asked["expression"] == "idle"
    assert asked["current_question"] == "Where is the lantern?"
    assert asked["step"] == 1
    assert asked["total_steps"] == 2
    assert approved["expression"] == "smile"
    assert approved["current_question"] == "What opens the gate?"
    assert approved["step"] == 2


def test_folder_switch_reset_clears_failed_attempts():
    guardian = DynamicGuardian("LOW")
    guardian._api_key = None
    guardian.on_wrong_answer()
    guardian.on_wrong_answer()

    guardian.reset_escalation()

    reset = guardian.state("folder_selected")
    assert reset["failed_attempts"] == 0
    assert reset["stage"] == 0
    assert reset["scale"] == 1.0
    assert reset["mood"] == "idle"


def test_symbol_effect_tracks_guardian_and_reaction():
    ambient = {
        "LOW": ["wisp", "cobweb", "moon"],
        "MEDIUM": ["rune", "potion", "sparkle"],
        "HIGH": ["bat", "ember", "claw"],
        "CRITICAL": ["skull", "mist", "scythe"],
    }
    for importance, symbols in ambient.items():
        guardian = DynamicGuardian(importance)
        guardian._api_key = None
        state = guardian.state("folder_selected")
        assert state["symbol_effect"] == {
            "effect": "idle",
            "symbols": symbols,
            "particle_count": 4,
            "stage": 0,
        }

    guardian = DynamicGuardian("LOW")
    guardian._api_key = None
    smile = guardian.on_correct_answer()["symbol_effect"]
    assert smile["effect"] == "smile"
    assert smile["symbols"] == [
        "skeleton_key",
        "crescent_moon",
        "magic_star",
        "broken_chain",
    ]
    assert smile["particle_count"] == 8

    scare_states = [guardian.on_wrong_answer()["symbol_effect"] for _ in range(3)]
    assert [state["effect"] for state in scare_states] == [
        "scare",
        "scare",
        "lockdown",
    ]
    assert [state["particle_count"] for state in scare_states] == [10, 18, 28]
    assert scare_states[0]["symbols"] == [
        "bat_swarm",
        "lightning",
        "spider",
        "red_skull",
        "claw_mark",
    ]
    assert scare_states[-1]["symbols"] == [
        "iron_chain",
        "flaming_skull",
        "crossed_scythes",
        "cursed_rune",
    ]


def test_gemini_dialogue_does_not_delay_guardian_reaction(monkeypatch):
    delivered = threading.Event()
    received = []

    def fake_openai(**_kwargs):
        def create(**_request):
            time.sleep(0.15)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="A spectral reply."))]
            )

        return SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=create)
            )
        )

    monkeypatch.setattr(guardians_module, "USE_LLM_DIALOGUE", True)
    monkeypatch.setattr(guardians_module, "OpenAI", fake_openai)
    guardian = DynamicGuardian("LOW")
    guardian._api_key = "test-key"
    guardian.set_dialogue_callback(
        lambda text: (received.append(text), delivered.set())
    )

    started = time.perf_counter()
    state = guardian.on_wrong_answer()
    elapsed = time.perf_counter() - started

    assert elapsed < 0.1
    assert state["dialogue"] == "A false answer. I am watching."
    assert delivered.wait(2)
    assert received == ["A spectral reply."]


def test_llm_dialogue_is_disabled_by_default(monkeypatch):
    monkeypatch.setattr(guardians_module, "USE_LLM_DIALOGUE", False)
    monkeypatch.setenv("GEMINI_API_KEY", "unused-test-key")

    guardian = DynamicGuardian("LOW")
    state = guardian.on_wrong_answer()

    assert guardian._api_key is None
    assert state["dialogue"] == "A false answer. I am watching."

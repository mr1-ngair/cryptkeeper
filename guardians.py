"""Dynamic, stateful Halloween guardian personas."""

from __future__ import annotations

import os
import time
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from dotenv import load_dotenv

USE_LLM_DIALOGUE = False

if USE_LLM_DIALOGUE:
    try:
        from openai import OpenAI
    except ImportError:
        OpenAI = None
else:
    OpenAI = None

_DIALOGUE_EXECUTOR = ThreadPoolExecutor(
    max_workers=1, thread_name_prefix="cryptkeeper-dialogue"
)


PERSONAS = {
    "LOW": {
        "name": "The Mischievous Ghost",
        "color": "#2dd4bf",
        "icon": "phantom",
        "questions": 1,
        "cooldown": 0,
        "attempt_limit": None,
    },
    "MEDIUM": {
        "name": "The Witch",
        "color": "#a855f7",
        "icon": "witch",
        "questions": 2,
        "cooldown": 30,
        "attempt_limit": None,
    },
    "HIGH": {
        "name": "The Gargoyle",
        "color": "#f59e0b",
        "icon": "gargoyle",
        "questions": 3,
        "cooldown": 300,
        "attempt_limit": None,
    },
    "CRITICAL": {
        "name": "The Grim Reaper",
        "color": "#ef4444",
        "icon": "reaper",
        "questions": 3,
        "cooldown": 0,
        "attempt_limit": 3,
    },
}

ESCALATION = {
    0: {"scale": 1.0, "intensity": 0.0, "vignette_opacity": 0.0, "mood": "idle"},
    1: {"scale": 1.25, "intensity": 0.3, "vignette_opacity": 0.16, "mood": "suspicious"},
    2: {"scale": 1.55, "intensity": 0.65, "vignette_opacity": 0.32, "mood": "angry"},
    3: {"scale": 1.9, "intensity": 1.0, "vignette_opacity": 0.55, "mood": "lockdown"},
}
TAUNTS = {
    1: "A false answer. I am watching.",
    2: "Again. The shadows close in.",
    3: "LOCKDOWN. Mine.",
}
IDLE_SYMBOLS = {
    "LOW": ["wisp", "cobweb", "moon"],
    "MEDIUM": ["rune", "potion", "sparkle"],
    "HIGH": ["bat", "ember", "claw"],
    "CRITICAL": ["skull", "mist", "scythe"],
}
REACTION_SYMBOLS = {
    "smile": ["skeleton_key", "crescent_moon", "magic_star", "broken_chain"],
    "scare": ["bat_swarm", "lightning", "spider", "red_skull", "claw_mark"],
    "lockdown": ["iron_chain", "flaming_skull", "crossed_scythes", "cursed_rune"],
}


class DynamicGuardian:
    def __init__(self, importance: str = "LOW") -> None:
        if USE_LLM_DIALOGUE:
            load_dotenv()
        self.importance = importance.upper()
        self.persona = PERSONAS.get(self.importance, PERSONAS["LOW"])
        self.mood = "idle"
        self.dialogue = "Choose carefully. The vault is listening."
        self.failed_attempts = 0
        self.locked_until = 0.0
        self.stage = 0
        self._api_key = os.getenv("GEMINI_API_KEY") if USE_LLM_DIALOGUE else None
        self._dialogue_callback = None
        self._dialogue_generation = 0
        self._dialogue_lock = threading.Lock()
        self._dialogue_future = None

    def set_dialogue_callback(self, callback) -> None:
        self._dialogue_callback = callback

    def assign_importance(self, importance: str) -> dict[str, Any]:
        self.importance = importance.upper()
        self.persona = PERSONAS.get(self.importance, PERSONAS["LOW"])
        self.reset_escalation()
        return self.react("folder_selected")

    def reset_escalation(self) -> None:
        with self._dialogue_lock:
            self._dialogue_generation += 1
        self.mood = "idle"
        self.dialogue = "Choose carefully. The vault is listening."
        self.failed_attempts = 0
        self.locked_until = 0.0
        self.stage = 0

    def is_cooling_down(self) -> bool:
        if time.time() < self.locked_until:
            return True
        if self.locked_until:
            self.locked_until = 0.0
        return False

    def cooldown_remaining(self) -> int:
        return max(0, int(self.locked_until - time.time()))

    def on_question_asked(
        self, current_question: str, step: int, total_steps: int
    ) -> dict[str, Any]:
        self.mood = "idle"
        self.dialogue = self._dialogue(
            "The question is before you. Speak your answer.",
            self.mood,
            self.stage,
        )
        return self.react("question_asked", current_question, step, total_steps)

    def on_wrong_answer(
        self,
        current_question: str = "",
        step: int = 0,
        total_steps: int = 0,
    ) -> dict[str, Any]:
        now = time.time()
        self.failed_attempts += 1
        self.stage = min(self.failed_attempts, 3)

        if self.stage == 3:
            self.mood = "lockdown"
            cooldown = max(self.persona["cooldown"], 60)
            self.locked_until = now + cooldown
            self.dialogue = self._dialogue(TAUNTS[3], "lockdown", self.stage)
        else:
            self.mood = ESCALATION[self.stage]["mood"]
            if self.persona["cooldown"] and not self.is_cooling_down():
                self.locked_until = now + self.persona["cooldown"]
            self.dialogue = self._dialogue(
                TAUNTS[self.stage], self.mood, self.stage
            )

        return self.react("wrong_answer", current_question, step, total_steps)

    def on_correct_answer(
        self,
        current_question: str = "",
        step: int = 0,
        total_steps: int = 0,
    ) -> dict[str, Any]:
        self.failed_attempts = 0
        self.locked_until = 0.0
        self.stage = 0
        self.mood = "unlocked"
        self.dialogue = self._dialogue(
            "Well answered. You have my approval.",
            "unlocked",
            0,
        )
        return self.react("correct_answer", current_question, step, total_steps)

    def react(
        self,
        event: str,
        current_question: str = "",
        step: int = 0,
        total_steps: int = 0,
    ) -> dict[str, Any]:
        return self.state(event, current_question, step, total_steps)

    def state(
        self,
        event: str,
        current_question: str = "",
        step: int = 0,
        total_steps: int = 0,
    ) -> dict[str, Any]:
        stage = 0 if self.mood == "unlocked" else min(self.failed_attempts, 3)
        self.stage = stage
        escalation = ESCALATION[stage]
        expression = {
            "unlocked": "smile",
            "suspicious": "scare",
            "angry": "scare",
            "lockdown": "lockdown",
        }.get(self.mood, "idle")
        effect = expression
        if effect in REACTION_SYMBOLS:
            symbols = REACTION_SYMBOLS[effect]
        else:
            symbols = IDLE_SYMBOLS[self.importance]
        if effect == "smile":
            particle_count = 8
        elif effect == "scare":
            particle_count = {1: 10, 2: 18, 3: 28}.get(stage, 10)
        elif effect == "lockdown":
            particle_count = 28
        else:
            particle_count = 4
        return {
            "event": event,
            "name": self.persona["name"],
            "color": self.persona["color"],
            "icon": self.persona["icon"],
            "importance": self.importance,
            "mood": self.mood,
            "expression": expression,
            "symbol_effect": {
                "effect": effect,
                "symbols": symbols,
                "particle_count": particle_count,
                "stage": stage,
            },
            "dialogue": self.dialogue,
            "current_question": current_question,
            "step": step,
            "total_steps": total_steps,
            "failed_attempts": self.failed_attempts,
            "attempt_limit": self.persona["attempt_limit"],
            "cooldown_remaining": self.cooldown_remaining(),
            "stage": stage,
            "scale": escalation["scale"],
            "intensity": escalation["intensity"],
            "vignette_opacity": escalation["vignette_opacity"],
        }

    def _dialogue(self, fallback: str, mood: str, stage: int) -> str:
        if not USE_LLM_DIALOGUE or not self._api_key or OpenAI is None:
            return fallback

        with self._dialogue_lock:
            self._dialogue_generation += 1
            generation = self._dialogue_generation

        def generate() -> str:
            client = OpenAI(
                api_key=self._api_key,
                base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
                timeout=2.0,
                max_retries=0,
            )
            response = client.chat.completions.create(
                model="gemini-2.5-flash",
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are the Halloween guardian named "
                            f"{self.persona['name']}. Mood: {mood}, escalation stage {stage}. "
                            "Give one in-character taunt. Make it shorter and more menacing "
                            "at higher stages. Never mention security implementation."
                        ),
                    },
                    {"role": "user", "content": fallback},
                ],
                max_tokens=max(16, 40 - stage * 8),
            )
            text = response.choices[0].message.content
            return text.strip() if text else fallback

        if self._dialogue_future is not None:
            self._dialogue_future.cancel()
        future = _DIALOGUE_EXECUTOR.submit(generate)
        self._dialogue_future = future

        def update_dialogue(completed) -> None:
            try:
                text = completed.result()
            except Exception:
                return
            with self._dialogue_lock:
                if generation != self._dialogue_generation:
                    return
                self.dialogue = text
            callback = self._dialogue_callback
            if callback is not None:
                try:
                    callback(text)
                except Exception:
                    return

        future.add_done_callback(update_dialogue)
        return fallback

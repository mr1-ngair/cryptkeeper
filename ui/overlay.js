const overlayState = {
  target: null,
  folder: null,
  answers: [],
  step: 0,
  busy: false,
};
let overlayAudio = null;
let cooldownTimer = null;
const overlayTaskResolvers = new Map();
const completedOverlayTasks = new Map();

window.onGrimVaultTaskCompleted = (taskId, result) => {
  completedOverlayTasks.set(taskId, result);
  const resolve = overlayTaskResolvers.get(taskId);
  if (resolve) {
    overlayTaskResolvers.delete(taskId);
    window.pywebview.api.poll_api_task(taskId).catch(() => {});
    resolve(result);
  }
};

async function awaitOverlayTask(result) {
  if (!result?.pending || !result.task_id) return result;
  if (completedOverlayTasks.has(result.task_id)) {
    const completed = completedOverlayTasks.get(result.task_id);
    completedOverlayTasks.delete(result.task_id);
    await window.pywebview.api.poll_api_task(result.task_id);
    return completed;
  }
  return new Promise((resolve, reject) => {
    const taskId = result.task_id;
    let polling = false;
    const finish = (value) => {
      window.clearInterval(timer);
      overlayTaskResolvers.delete(taskId);
      completedOverlayTasks.delete(taskId);
      resolve(value);
    };
    overlayTaskResolvers.set(taskId, finish);
    const timer = window.setInterval(async () => {
      if (polling) return;
      polling = true;
      try {
        const status = await window.pywebview.api.poll_api_task(taskId);
        if (status.done) finish(status.result);
        else if (status.error) {
          window.clearInterval(timer);
          overlayTaskResolvers.delete(taskId);
          reject(new Error(status.error));
        }
      } catch (error) {
        window.clearInterval(timer);
        overlayTaskResolvers.delete(taskId);
        reject(error);
      } finally {
        polling = false;
      }
    }, 300);
  });
}

const overlayAccents = {
  LOW: "#2dd4bf",
  MEDIUM: "#a855f7",
  HIGH: "#f59e0b",
  CRITICAL: "#ef4444",
};
const overlayScales = [1, 1.3, 1.65, 2];

function monsterSvg(icon) {
  const bodies = {
    phantom: `<path d="M75 303c12-24 2-48 1-76-5-94 24-164 80-164 60 0 91 69 83 165-2 29-11 53 5 77-20-4-31-18-45-17-16 1-20 19-40 18-19-1-26-18-42-17-15 0-23 13-42 14Z" fill="url(#skin)" stroke="#d7fff8" stroke-width="5"/>`,
    witch: `<path d="M73 315q11-74 70-89h52q58 23 68 89Z" fill="#30203c" stroke="#ad83cb" stroke-width="5"/><path d="M91 166q0-80 62-84 64-2 67 86l-8 84q-22 35-58 35-37 0-57-38Z" fill="url(#skin)" stroke="#edcff5" stroke-width="4"/><path d="m88 115 79-93 83 99q-78 12-162-6Z" fill="#422a58" stroke="#bf8ce6" stroke-width="5"/><path d="M84 124q79 17 166-1" fill="none" stroke="#f0c85c" stroke-width="8"/>`,
    gargoyle: `<path d="M56 317q12-78 112-98 102 20 113 98Z" fill="#41434b" stroke="#a3a29d" stroke-width="5"/><path d="m91 165-31-105q47 10 76 74l31-22 30 22q30-63 76-74l-30 106-2 86q-24 39-74 40-49 0-73-41Z" fill="url(#skin)" stroke="#c0bdb4" stroke-width="5" stroke-linejoin="round"/>`,
    reaper: `<path d="M52 321q6-98 74-126l-3-93q5-90 59-97 61 11 98 99l-8 102q62 39 69 115Z" fill="url(#cloak)" stroke="#8b7e91" stroke-width="5"/><path d="M111 185q0-91 70-99 66 8 68 102l-8 69q-22 31-58 31-40 0-63-33Z" fill="url(#skin)" stroke="#e0d8c9" stroke-width="4"/>`,
  };
  const iconDef = bodies[icon] ? icon : "phantom";
  const face = iconDef === "phantom" ? "#137b73" : iconDef === "witch" ? "#583762" : iconDef === "gargoyle" ? "#292a30" : "#6e6266";
  const extra = iconDef === "reaper"
    ? `<path d="M62 275q56-48 89-23m-87 20q-9-67 71-80-30 48-71 80Zm-7 5L283 34" fill="none" stroke="#d1d4db" stroke-width="6" stroke-linecap="round"/>`
    : iconDef === "gargoyle"
      ? `<path d="m40 226-24-107 65 51m211 56 24-107-64 51" fill="none" stroke="#c0a472" stroke-width="5" stroke-linejoin="round"/>`
      : "";
  return `<svg viewBox="0 0 340 350" role="img" aria-label="${iconDef} guardian">
    <defs>
      <linearGradient id="skin" x1="0" x2="1" y1="0" y2="1"><stop stop-color="#f8f2ed"/><stop offset="1" stop-color="${overlayAccents[overlayState.folder?.importance] || overlayAccents.LOW}"/></linearGradient>
      <linearGradient id="cloak" x1="0" x2="1"><stop stop-color="#504656"/><stop offset=".5" stop-color="#17151d"/><stop offset="1" stop-color="#39313e"/></linearGradient>
    </defs>
    <circle class="monster-aura" cx="172" cy="170" r="152"/>
    ${bodies[iconDef]}
    ${iconDef === "reaper" ? `<path d="M111 164q40-79 70-78 43 2 66 84l-24-18-25-10-19 18-20-18-26 13Z" fill="#17151d"/>` : ""}
    <g class="monster-brows" fill="none" stroke="${face}" stroke-width="8" stroke-linecap="round">
      <path class="idle" d="m102 143 43 3m39 0 43-3"/>
      <path class="smile" d="m102 141 43 10m39 0 43-10"/>
      <path class="scare" d="m100 157 45-18m39 0 45 18"/>
    </g>
    <g class="monster-eyes">
      <ellipse cx="126" cy="171" rx="23" ry="27" fill="#f8f5ed"/>
      <ellipse cx="205" cy="171" rx="23" ry="27" fill="#f8f5ed"/>
      <ellipse class="eye-glow" cx="130" cy="174" rx="10" ry="14" fill="${overlayAccents[overlayState.folder?.importance] || overlayAccents.LOW}"/>
      <ellipse class="eye-glow" cx="201" cy="174" rx="10" ry="14" fill="${overlayAccents[overlayState.folder?.importance] || overlayAccents.LOW}"/>
      <circle cx="133" cy="168" r="4" fill="white"/><circle cx="204" cy="168" r="4" fill="white"/>
    </g>
    <path d="m163 196 8 15-9 10" fill="none" stroke="${face}" stroke-width="6" stroke-linecap="round"/>
    <g class="monster-mouth" fill="none" stroke="${face}" stroke-width="7" stroke-linecap="round">
      <path class="idle" d="M137 238q28 13 57 0"/>
      <path class="smile" d="M127 232q39 43 78 0"/>
      <path class="scare" d="M128 231q38-19 77 0l-7 33q-32 19-64 0Z" fill="#351820"/>
      <path d="m140 234 9 20 9-17 10 18 10-19 9 19 9-20" fill="#f4eee4" stroke="#f4eee4" stroke-width="3"/>
    </g>
    ${extra}
  </svg>`;
}

function paintGuardian(guardian) {
  if (!guardian) return;
  const root = document.documentElement;
  const overlay = document.getElementById("overlay");
  const expression = guardian.expression || "idle";
  const stage = Math.max(0, Math.min(3, Number(guardian.stage) || 0));
  root.style.setProperty("--accent", guardian.color || overlayAccents[guardian.importance] || overlayAccents.LOW);
  root.style.setProperty("--reaction", expression === "smile" ? "#34d399" :
    ["scare", "lockdown"].includes(expression) ? "#ef4444" : root.style.getPropertyValue("--accent"));
  root.style.setProperty("--monster-scale", String(overlayScales[stage]));
  overlay.classList.remove("expression-idle", "expression-smile", "expression-scare", "expression-lockdown", "is-scare", "is-lockdown", "is-smile");
  overlay.classList.add(`expression-${expression}`);
  if (expression === "scare") overlay.classList.add("is-scare");
  if (expression === "lockdown") overlay.classList.add("is-lockdown");
  if (expression === "smile") overlay.classList.add("is-smile");
  document.getElementById("overlay-importance").textContent = guardian.importance || "LOW";
  document.getElementById("overlay-dialogue").textContent = guardian.dialogue || "";
  if (guardian.current_question) {
    document.getElementById("overlay-question").textContent = guardian.current_question;
  }

  window.setOverlayDialogue = (dialogue) => {
    document.getElementById("overlay-dialogue").textContent = dialogue;
  };
  document.getElementById("monster-stage-art").innerHTML = monsterSvg(guardian.icon);
  if (window.GrimVaultSymbols) {
    window.GrimVaultSymbols.render(
      document.getElementById("overlay-symbols"),
      guardian.symbol_effect
    );
  }
  const step = guardian.step || overlayState.step + 1;
  const total = guardian.total_steps || overlayState.folder?.questions?.length || 1;
  document.getElementById("overlay-step").textContent =
    `QUESTION ${step} OF ${total}`;
  const attempts = guardian.attempt_limit
    ? ` • ${Math.max(0, guardian.attempt_limit - guardian.failed_attempts)} attempts left`
    : "";
  document.getElementById("overlay-status").textContent =
    `Question ${step} of ${total}${attempts}`;
}

function playOverlayScare(intensity = 0.3) {
  try {
    const AudioContextType = window.AudioContext || window.webkitAudioContext;
    if (!AudioContextType) return;
    overlayAudio ||= new AudioContextType();
    if (overlayAudio.state === "suspended") overlayAudio.resume();
    const now = overlayAudio.currentTime;
    const oscillator = overlayAudio.createOscillator();
    const gain = overlayAudio.createGain();
    oscillator.type = "sawtooth";
    oscillator.frequency.setValueAtTime(190, now);
    oscillator.frequency.exponentialRampToValueAtTime(68, now + 0.18);
    gain.gain.setValueAtTime(.035 + .05 * intensity, now);
    gain.gain.exponentialRampToValueAtTime(.001, now + .22);
    oscillator.connect(gain);
    gain.connect(overlayAudio.destination);
    oscillator.start(now);
    oscillator.stop(now + .23);
  } catch {
    document.getElementById("overlay-status").textContent = "Audio cue unavailable";
  }
}

function setOverlayCooldown(seconds) {
  if (cooldownTimer) window.clearInterval(cooldownTimer);
  cooldownTimer = null;
  let remaining = Math.max(0, Number(seconds) || 0);
  const input = document.getElementById("overlay-answer");
  const submit = document.getElementById("submit-answer");
  const render = () => {
    if (remaining > 0) {
      input.disabled = true;
      submit.disabled = true;
      document.getElementById("overlay-status").textContent =
        `Sealed • try again in ${remaining}s`;
    } else {
      input.disabled = false;
      submit.disabled = overlayState.busy;
      if (cooldownTimer) {
        window.clearInterval(cooldownTimer);
        cooldownTimer = null;
      }
    }
  };
  render();
  if (remaining > 0) {
    cooldownTimer = window.setInterval(() => {
      remaining = Math.max(0, remaining - 1);
      render();
    }, 1000);
  }
}

async function openOverlay() {
  const api = window.pywebview && window.pywebview.api;
  if (!api || typeof api.get_overlay_state !== "function") return;
  const result = await api.get_overlay_state();
  if (!result.folder) {
    document.getElementById("overlay-question").textContent =
      result.error || "This vault is unavailable.";
    document.getElementById("overlay-status").textContent = "Guardian could not be summoned";
    document.getElementById("submit-answer").disabled = true;
    return;
  }
  overlayState.target = result.folder.path;
  overlayState.folder = result.folder;
  overlayState.step = 0;
  overlayState.answers = [];
  const guardian = {
    ...result.guardian,
    importance: result.level || result.guardian?.importance,
    current_question: result.current_question,
    step: result.step,
    total_steps: result.total_steps,
    dialogue: result.dialogue,
    expression: result.expression,
    scale: result.scale,
  };
  paintGuardian(guardian);
  document.getElementById("overlay-answer").focus();
}

async function submitOverlayAnswer(event) {
  event.preventDefault();
  if (overlayState.busy || !overlayState.target || !overlayState.folder) return;
  const input = document.getElementById("overlay-answer");
  const answer = input.value;
  if (!answer.trim()) return;

  overlayState.busy = true;
  const submitButton = document.getElementById("submit-answer");
  submitButton.disabled = true;
  submitButton.classList.add("is-loading");
  try {
    const result = await awaitOverlayTask(
      await window.pywebview.api.submit_answer(
        overlayState.target, answer, overlayState.step
      )
    );
    if (!result.success) {
      paintGuardian(result.guardian);
      playOverlayScare(result.guardian?.intensity);
      setOverlayCooldown(result.remaining);
      input.value = "";
      return;
    }

    overlayState.answers[overlayState.step] = answer;
    paintGuardian(result.guardian);
    input.value = "";
    await new Promise((resolve) => window.setTimeout(resolve, 650));

    if (result.complete) {
      document.getElementById("overlay-status").textContent = "The seal is breaking...";
      const unlocked = await awaitOverlayTask(
        await window.pywebview.api.finish_overlay_unlock(
          overlayState.target, overlayState.answers
        )
      );
      if (!unlocked.success) {
        paintGuardian(unlocked.guardian);
        document.getElementById("overlay-status").textContent =
          unlocked.error || unlocked.activity || "The final seal refused to open.";
        return;
      }
      document.getElementById("overlay-question").textContent = "The vault is yours.";
      document.getElementById("overlay-dialogue").textContent =
        unlocked.open_warning || "The seal is broken. Your folder is opening.";
      document.getElementById("overlay-status").textContent = "Vault unlocked";
      await new Promise((resolve) => window.setTimeout(resolve, 500));
      await window.pywebview.api.close_overlay();
      return;
    }

    overlayState.step += 1;
    const next = await window.pywebview.api.ask_question(
      overlayState.target, overlayState.step
    );
    if (next.success) {
      paintGuardian(next.guardian);
      input.focus();
    } else {
      document.getElementById("overlay-status").textContent =
        next.error || "The next question could not be summoned.";
    }
  } catch (error) {
    document.getElementById("overlay-status").textContent =
      `Could not verify answer: ${error.message || error}`;
  } finally {
    overlayState.busy = false;
    submitButton.classList.remove("is-loading");
    if (!input.disabled) document.getElementById("submit-answer").disabled = false;
  }
}

document.getElementById("answer-form").addEventListener("submit", submitOverlayAnswer);
document.getElementById("close-overlay").addEventListener("click", () => {
  window.pywebview.api.close_overlay();
});
document.getElementById("reveal-answer").addEventListener("click", (event) => {
  const input = document.getElementById("overlay-answer");
  const button = event.currentTarget;
  const revealed = input.type === "password";
  input.type = revealed ? "text" : "password";
  button.setAttribute("aria-pressed", String(revealed));
  button.setAttribute("aria-label", revealed ? "Hide answer" : "Reveal answer");
  button.title = revealed ? "Hide answer" : "Reveal answer";
});
let overlayInitializationStarted = false;
async function initializeOverlay() {
  if (overlayInitializationStarted) return;
  if (!window.pywebview || !window.pywebview.api) return;
  overlayInitializationStarted = true;
  try {
    await openOverlay();
  } catch (error) {
    document.getElementById("overlay-question").textContent =
      "The guardian could not read this vault.";
    document.getElementById("overlay-status").textContent =
      `Guardian could not be summoned: ${error.message || error}`;
    document.getElementById("submit-answer").disabled = true;
  }
}

// If app.py already pushed the initial state synchronously via the loaded
// event, consume it immediately so the question shows on first paint.
function _applyInitialState(result) {
  if (!result || !result.folder) return false;
  overlayState.target = result.folder.path;
  overlayState.folder = result.folder;
  overlayState.step = 0;
  overlayState.answers = [];
  const guardian = {
    ...result.guardian,
    importance: result.level || result.guardian?.importance,
    current_question: result.current_question,
    step: result.step,
    total_steps: result.total_steps,
    dialogue: result.dialogue,
    expression: result.expression,
    scale: result.scale,
  };
  paintGuardian(guardian);
  document.getElementById("overlay-answer").focus();
  return true;
}

// Called by app.py via evaluate_js after the loaded event fires.
window.__grimvaultReady = function () {
  if (window.__grimvaultInitialState) {
    const applied = _applyInitialState(window.__grimvaultInitialState);
    if (applied) {
      overlayInitializationStarted = true;
      return;
    }
  }
  initializeOverlay();
};

document.getElementById("monster-stage-art").innerHTML = monsterSvg("phantom");
window.addEventListener("pywebviewready", async () => {
  // If the initial state was already delivered via the loaded event and
  // __grimvaultReady was called, skip the extra round-trip.
  if (!overlayInitializationStarted) {
    await initializeOverlay();
  }
}, { once: true });
if (window.pywebview && window.pywebview.api) {
  initializeOverlay();
}
window.openOverlay = openOverlay;

// Close on Escape key.
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    if (window.pywebview && window.pywebview.api) {
      window.pywebview.api.close_overlay().catch(() => {});
    }
  }
});

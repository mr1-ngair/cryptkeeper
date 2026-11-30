const state = {
  selected: null,
  folderInfo: null,
  answeredStep: 0,
  answerValues: [],
  submitting: false,
  requestGeneration: 0,
};
let audioContext = null;
let soundsMuted = false;
let cooldownInterval = null;
let cooldownActive = false;
const taskResolvers = new Map();
const completedApiTasks = new Map();

window.onCryptKeeperTaskCompleted = (taskId, result) => {
  completedApiTasks.set(taskId, result);
  const resolve = taskResolvers.get(taskId);
  if (resolve) {
    taskResolvers.delete(taskId);
    window.pywebview.api.poll_api_task(taskId).catch(() => {});
    resolve(result);
  }
};

async function awaitApiTask(result) {
  if (!result?.pending || !result.task_id) return result;
  if (completedApiTasks.has(result.task_id)) {
    const completed = completedApiTasks.get(result.task_id);
    completedApiTasks.delete(result.task_id);
    await window.pywebview.api.poll_api_task(result.task_id);
    return completed;
  }
  return new Promise((resolve, reject) => {
    const taskId = result.task_id;
    let polling = false;
    const finish = (value) => {
      window.clearInterval(timer);
      taskResolvers.delete(taskId);
      completedApiTasks.delete(taskId);
      resolve(value);
    };
    taskResolvers.set(taskId, finish);
    const timer = window.setInterval(async () => {
      if (polling) return;
      polling = true;
      try {
        const status = await window.pywebview.api.poll_api_task(taskId);
        if (status.done) finish(status.result);
        else if (status.error) {
          window.clearInterval(timer);
          taskResolvers.delete(taskId);
          reject(new Error(status.error));
        }
      } catch (error) {
        window.clearInterval(timer);
        taskResolvers.delete(taskId);
        reject(error);
      } finally {
        polling = false;
      }
    }, 60);
  });
}

const emblems = {
  phantom: `<svg class="guardian-emblem emblem-ghost" viewBox="0 0 16 16" aria-hidden="true"><path d="M3 13V6a5 5 0 0 1 10 0v7l-2-1-2 1-2-1-2 1z" fill="currentColor"/><circle cx="6" cy="7" r=".8" fill="#111116"/><circle cx="10" cy="7" r=".8" fill="#111116"/></svg>`,
  witch: `<svg class="guardian-emblem emblem-witch" viewBox="0 0 16 16" aria-hidden="true"><path d="M1 11 7.5 1 15 11Q8 9 1 11ZM2 12q6 2 12 0l1 2H1z" fill="currentColor"/></svg>`,
  gargoyle: `<svg class="guardian-emblem emblem-gargoyle" viewBox="0 0 16 16" aria-hidden="true"><path d="M1 3 6 6 8 2l2 4 5-3-2 10H3z" fill="currentColor"/><path d="m5 10 3 2 3-2" fill="none" stroke="#111116" stroke-width="1"/></svg>`,
  reaper: `<svg class="guardian-emblem emblem-reaper" viewBox="0 0 16 16" aria-hidden="true"><path d="M8 1a6 6 0 0 0-6 6v2l2 1v3l4 2 4-2v-3l2-1V7a6 6 0 0 0-6-6Zm-3 6h2v2H5zm4 0h2v2H9zM6 12h4l-2 1z" fill="currentColor"/></svg>`,
};
const vaultIcon = `<svg class="vault-glyph" viewBox="0 0 32 32" aria-hidden="true"><path d="M7 3h18l4 5v21H3V8z" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="miter"/><path d="M7 3v26m18-26v26M3 9h26M3 24h26M11 13h10v7H11z" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M16 15v3m0-5v.2" stroke="currentColor" stroke-width="1.6"/><path d="m5 5 4 4m18-4-4 4m-18 17 4-4m18 4-4-4" stroke="currentColor" stroke-width="1.2"/></svg>`;
const templates = {
  phantom: "ghost-template",
  witch: "witch-template",
  gargoyle: "gargoyle-template",
  reaper: "reaper-template",
};
const accents = { LOW: "#2dd4bf", MEDIUM: "#a855f7", HIGH: "#f59e0b", CRITICAL: "#ef4444" };
const defaultQuestions = {
  LOW: ["Custom security question"],
  MEDIUM: ["Custom security question 1", "Custom security question 2"],
  HIGH: ["Custom security question 1", "Custom security question 2", "Custom security question 3"],
  CRITICAL: ["Custom security question 1", "Custom security question 2", "Custom security question 3"],
};

function setAccent(importance) {
  document.documentElement.style.setProperty("--accent", accents[importance] || accents.LOW);
}

function setGuardianMood(mood, expression = "idle") {
  document.getElementById("guardian-card").className = `guardian-card mood-${mood || "idle"}`;
  const classes = ["expression-idle", "expression-smile", "expression-scare", "expression-lockdown"];
  const art = document.querySelector(".monster-illustration");
  if (art) {
    art.classList.remove(...classes);
    art.classList.add(`expression-${expression}`);
  }
  document.body.classList.remove(...classes);
  void document.body.offsetWidth;
  document.body.classList.add(`expression-${expression}`);
}

function mountGuardian(icon) {
  const template = document.getElementById(templates[icon] || templates.phantom);
  document.getElementById("monster-art").replaceChildren(template.content.cloneNode(true));
}

function renderQuestion(question, step, total) {
  document.getElementById("current-question").textContent =
    `Question ${step} of ${total}: ${question}`;
  document.getElementById("question-label").textContent = "YOUR ANSWER";
  updateProgress();
}

function addExchange(speaker, message, result = "") {
  const feed = document.getElementById("exchange-feed");
  const entry = document.createElement("li");
  entry.className = `exchange-entry ${speaker === "YOU" ? "user-turn" : "monster-turn"} ${result}`;
  const name = document.createElement("span");
  name.className = "speaker";
  name.textContent = speaker;
  const text = document.createElement("span");
  text.textContent = message;
  entry.append(name, text);
  feed.appendChild(entry);
  while (feed.children.length > 6) feed.firstElementChild.remove();
  feed.scrollTop = feed.scrollHeight;
}

function activity(text) {
  document.getElementById("activity-log").textContent = text || "Ready";
}

function setVaultStatus(status) {
  const pill = document.getElementById("status-pill");
  const normalized = String(status || "LOCKED").toUpperCase();
  const temporary = normalized === "TEMP_OPEN";
  const unlocked = normalized === "UNLOCKED";
  pill.classList.toggle("is-unlocked", unlocked);
  pill.classList.toggle("is-temp-open", temporary);
  pill.dataset.status = temporary ? "temp-open" : unlocked ? "unlocked" : "locked";
  document.getElementById("status-text").textContent = status;
}

async function refreshFolders(folders) {
  const result = folders ? { folders } : await window.pywebview.api.get_folders();
  const list = document.getElementById("folder-list");
  list.innerHTML = "";
  result.folders.forEach((folder) => {
    const row = document.createElement("div");
    row.className = "folder-row";
    const personaIcon = { LOW: "phantom", MEDIUM: "witch", HIGH: "gargoyle", CRITICAL: "reaper" }[folder.importance];
    const item = document.createElement("button");
    item.className = "folder-item";
    item.style.setProperty("--folder-accent", accents[folder.importance] || accents.LOW);
    item.innerHTML = `<div class="folder-icon">${vaultIcon}</div><div class="folder-meta"><strong>${escapeHtml(folder.name)}</strong><span class="badge"><span class="badge-emblem">${emblems[personaIcon]}</span>${folder.importance}</span></div><span class="folder-state ${folder.status === "TEMP_OPEN" ? "temp-open" : ""}">${folder.status === "TEMP_OPEN" ? "TEMP OPEN" : "LOCKED"}</span>`;
    item.onclick = () => selectVault(folder);
    row.appendChild(item);
    if (folder.status === "TEMP_OPEN") {
      const reseal = document.createElement("button");
      reseal.type = "button";
      reseal.className = "reseal-button";
      reseal.textContent = "Re-Seal Now";
      reseal.title = `Re-seal ${folder.name}`;
      reseal.addEventListener("click", async (event) => {
        event.stopPropagation();
        reseal.disabled = true;
        reseal.classList.add("is-loading");
        try {
          const outcome = await awaitApiTask(
            await window.pywebview.api.relock_folder(folder.path)
          );
          if (outcome.folders) await refreshFolders(outcome.folders);
          activity(outcome.activity || outcome.error);
        } catch (error) {
          activity(`Could not re-seal vault: ${error.message || error}`);
        } finally {
          reseal.disabled = false;
          reseal.classList.remove("is-loading");
        }
      });
      row.appendChild(reseal);
    }
    list.appendChild(row);
  });
  if (state.selected) {
    const refreshed = result.folders.find(
      (folder) => normalizeTarget(folder.path) === normalizeTarget(state.selected)
    );
    if (refreshed) {
      const relocked = state.folderInfo?.status === "TEMP_OPEN" &&
        refreshed.status === "LOCKED";
      if (relocked) {
        await selectVault(refreshed);
      }
      state.folderInfo = refreshed;
      setVaultStatus(refreshed.status);
      document.getElementById("live-status").textContent = refreshed.status;
      refreshUnlockButton();
    }
  }
  document.getElementById("folder-count").textContent = result.folders.length;
  activity(result.activity);
}

function escapeHtml(value) {
  const node = document.createElement("span");
  node.textContent = value;
  return node.innerHTML;
}

async function selectVault(folder) {
  state.requestGeneration += 1;
  state.submitting = false;
  cooldownActive = false;
  state.selected = folder.path;
  state.folderInfo = folder;
  const permanentOption = document.getElementById("permanent-unlock");
  permanentOption.checked = false;
  permanentOption.disabled = folder.status !== "LOCKED";
  state.answeredStep = 0;
  state.answerValues = [];
  setAccent(folder.importance);
  setGuardianMood(folder.status === "UNLOCKED" ? "unlocked" : "idle");
  document.querySelectorAll(".folder-item").forEach((item) => item.classList.remove("active"));
  const selectedItem = [...document.querySelectorAll(".folder-item")].find((item) =>
    item.querySelector(".folder-meta strong").textContent === folder.name
  );
  if (selectedItem) selectedItem.classList.add("active");
  document.getElementById("folder-title").textContent = folder.name;
  setVaultStatus(folder.status);
  document.getElementById("live-status").textContent = folder.status;

  const persona = {
    LOW: ["The Mischievous Ghost", "phantom"],
    MEDIUM: ["The Witch", "witch"],
    HIGH: ["The Gargoyle", "gargoyle"],
    CRITICAL: ["The Grim Reaper", "reaper"],
  }[folder.importance];
  document.getElementById("guardian-name").textContent = persona[0];
  document.getElementById("guardian-importance").textContent = folder.importance;
  mountGuardian(persona[1]);
  document.getElementById("guardian-dialogue").textContent =
    folder.status === "UNLOCKED"
      ? "The seal has withdrawn. The vault remembers your name."
      : "Speak the truth, mortal. The questions are yours; the answers open the gate.";
  document.getElementById("exchange-feed").replaceChildren();
  const questions = folder.questions || [];
  renderQuestion(questions[0] || "No security question is configured.", 1, questions.length || 1);
  if (folder.status === "LOCKED" && questions[0]) {
    addExchange("MONSTER", questions[0]);
  }
  document.getElementById("answer-input").value = "";
  refreshUnlockButton();
  updateProgress();
  try {
    const result = await window.pywebview.api.get_vault(folder.path);
    if (state.selected !== folder.path) return;
    if (result.guardian) applyGuardian(result.guardian);
  } catch (exception) {
    activity(`Could not summon guardian: ${exception.message || exception}`);
  }
}

function updateProgress() {
  const total = (state.folderInfo?.questions || []).length || 1;
  document.getElementById("progress").textContent =
    `Step ${Math.min(state.answeredStep + 1, total)} of ${total} • ${state.folderInfo?.importance || "LOW"}`;
}

async function unlock() {
  if (!state.selected || !state.folderInfo || state.submitting || cooldownActive) return;
  const answer = document.getElementById("answer-input").value;
  if (!answer.trim()) {
    activity("A non-empty answer is required");
    return;
  }

  const target = state.selected;
  const requestId = ++state.requestGeneration;
  const isCurrentRequest = () => state.requestGeneration === requestId;
  const questions = state.folderInfo.questions || [];
  const total = questions.length;
  const step = state.answeredStep;
  state.submitting = true;
  document.getElementById("unlock-button").classList.add("is-loading");
  refreshUnlockButton();
  try {
    const result = await awaitApiTask(
      await window.pywebview.api.submit_answer(target, answer, step)
    );
    if (!isCurrentRequest()) return;
    if (!result.success) {
      if (result.guardian) {
        applyGuardian(result.guardian);
        addExchange("YOU", "••••••", "wrong-turn");
        addExchange("MONSTER", result.guardian.dialogue, "wrong-turn");
        playOminousThump(result.guardian.stage, result.guardian.intensity);
        playScareStinger(result.guardian.intensity);
      }
      activity(result.activity || result.error || "The answer was not accepted.");
      document.getElementById("answer-input").value = "";
      return;
    }

    state.answerValues[step] = answer;
    addExchange("YOU", "••••••", "correct-turn");
    addExchange("MONSTER", result.guardian?.dialogue || "Well answered.", "correct-turn");
    applyGuardian(result.guardian);
    playUnlockChime();
    document.getElementById("answer-input").value = "";
    activity("Answer accepted");
    await new Promise((resolve) => window.setTimeout(resolve, 700));
    if (!isCurrentRequest()) return;

    if (result.complete) {
      const permanently = document.getElementById("permanent-unlock").checked;
      const unlockRequest = permanently
        ? window.pywebview.api.permanent_unlock_folder(target, state.answerValues)
        : window.pywebview.api.temp_unlock_folder(target, state.answerValues);
      const unlocked = await awaitApiTask(await unlockRequest);
      if (!isCurrentRequest()) return;
      applyGuardian(unlocked.guardian);
      const cleanupWarnings = (unlocked.folder?.skin_cleanup_warnings || []).join(" ");
      const outcome = cleanupWarnings || unlocked.activity || unlocked.error;
      activity(outcome);
      if (unlocked.success) {
        const status = permanently ? "UNLOCKED" : "TEMP_OPEN";
        setVaultStatus(status);
        document.getElementById("live-status").textContent = status;
        state.folderInfo = { ...state.folderInfo, status };
        state.answerValues = [];
        document.getElementById("progress").textContent =
          permanently
            ? `All ${total} questions answered • Vault permanently unsealed`
            : `All ${total} questions answered • Folder opened once`;
        refreshUnlockButton();
        document.getElementById("permanent-unlock").disabled = true;
        await refreshFolders(unlocked.folders);
        activity(unlocked.open_warning || outcome);
      } else {
        state.answerValues.length = Math.max(0, total - 1);
        state.answeredStep = total - 1;
        if (unlocked.guardian?.event === "wrong_answer") {
          addExchange("MONSTER", unlocked.guardian.dialogue, "wrong-turn");
          playOminousThump(unlocked.guardian.stage, unlocked.guardian.intensity);
          playScareStinger(unlocked.guardian.intensity);
        }
        renderQuestion(questions[step], step + 1, total);
      }
      return;
    }

    state.answeredStep = step + 1;
    const nextQuestion = questions[state.answeredStep];
    renderQuestion(nextQuestion, state.answeredStep + 1, total);
    const next = await window.pywebview.api.ask_question(target, state.answeredStep);
    if (!isCurrentRequest()) return;
    if (next.success) {
      applyGuardian(next.guardian);
      addExchange("MONSTER", next.current_question);
    } else {
      activity(next.error || "Could not present the next question.");
    }
    document.getElementById("answer-input").focus();
  } catch (exception) {
    if (isCurrentRequest()) {
      activity(`Could not submit answer: ${exception.message || exception}`);
    }
  } finally {
    if (isCurrentRequest()) {
      state.submitting = false;
      document.getElementById("unlock-button").classList.remove("is-loading");
      refreshUnlockButton();
    }
  }
}

function applyGuardian(guardian) {
  if (!guardian) return;
  const stage = Math.max(0, Math.min(3, Number(guardian.stage) || 0));
  const root = document.documentElement;
  root.style.setProperty("--monster-scale", String(guardian.scale ?? 1));
  root.style.setProperty("--glow-intensity", String(guardian.intensity ?? 0));
  root.style.setProperty("--vignette-opacity", String(guardian.vignette_opacity ?? 0));
  root.style.setProperty(
    "--reaction-color",
    guardian.expression === "smile" ? "#34d399" :
      ["scare", "lockdown"].includes(guardian.expression) ? "#ef4444" :
        (guardian.color || accents[guardian.importance] || accents.LOW)
  );
  document.body.classList.remove("stage-0", "stage-1", "stage-2", "stage-3");
  document.body.classList.add(`stage-${stage}`);
  setAccent(guardian.importance);
  setGuardianMood(guardian.mood, guardian.expression || "idle");
  document.getElementById("guardian-name").textContent = guardian.name;
  document.getElementById("guardian-importance").textContent = guardian.importance;
  if (!document.querySelector(".monster-illustration") ||
      document.querySelector(".monster-illustration").getAttribute("aria-label") !== guardian.name) {
    mountGuardian(guardian.icon);
    setGuardianMood(guardian.mood, guardian.expression || "idle");
  }
  document.getElementById("guardian-dialogue").textContent = guardian.dialogue;
  if (window.CryptKeeperSymbols) {
    window.CryptKeeperSymbols.render(
      document.getElementById("dashboard-symbols"),
      guardian.symbol_effect
    );
  }
  setCooldownTimer(guardian.cooldown_remaining || 0, stage);
  if (guardian.attempt_limit) {
    document.getElementById("progress").textContent =
      `Step ${guardian.step || state.answeredStep + 1} of ${guardian.total_steps || 3} • ${Math.max(0, guardian.attempt_limit - guardian.failed_attempts)} Attempt(s) Left`;
  }
}

window.setGuardianDialogue = (dialogue) => {
  document.getElementById("guardian-dialogue").textContent = dialogue;
};

function setCooldownTimer(seconds, stage) {
  if (cooldownInterval) window.clearInterval(cooldownInterval);
  cooldownInterval = null;
  const unlockButton = document.getElementById("unlock-button");
  const timer = document.getElementById("lockdown-timer");
  let remaining = Math.max(0, Number(seconds) || 0);
  cooldownActive = remaining > 0;

  const render = () => {
    if (stage === 3) {
      timer.textContent = remaining > 0
        ? `The guardian has taken control. Retry in ${remaining}s.`
        : "The guardian waits. You may try again.";
    } else if (remaining > 0) {
      document.getElementById("progress").textContent = `Guardian cooldown • ${remaining}s`;
    }
    if (remaining === 0) {
      cooldownActive = false;
      if (stage !== 3) updateProgress();
    }
    refreshUnlockButton();
  };

  render();
  if (remaining > 0) {
    cooldownInterval = window.setInterval(() => {
      remaining = Math.max(0, remaining - 1);
      render();
      if (remaining === 0 && cooldownInterval) {
        window.clearInterval(cooldownInterval);
        cooldownInterval = null;
      }
    }, 1000);
  }
}

function refreshUnlockButton() {
  const button = document.getElementById("unlock-button");
  if (button) {
    button.disabled = state.submitting || cooldownActive ||
      !state.selected || state.folderInfo?.status !== "LOCKED";
  }
}

function getAudioContext() {
  if (soundsMuted) return null;
  const AudioContextType = window.AudioContext || window.webkitAudioContext;
  if (!AudioContextType) return null;
  audioContext ||= new AudioContextType();
  if (audioContext.state === "suspended") audioContext.resume();
  return audioContext;
}

function playOminousThump(stage, intensity) {
  try {
    const context = getAudioContext();
    if (!context) return;
    const frequencies = [82, 56, 38];
    const oscillator = context.createOscillator();
    const gain = context.createGain();
    const now = context.currentTime;
    const frequency = frequencies[Math.max(0, Math.min(2, stage - 1))];
    oscillator.type = "sine";
    oscillator.frequency.setValueAtTime(frequency, now);
    oscillator.frequency.exponentialRampToValueAtTime(Math.max(22, frequency * 0.48), now + 0.24);
    gain.gain.setValueAtTime(0.06 + 0.16 * intensity, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.34);
    oscillator.connect(gain);
    gain.connect(context.destination);
    oscillator.start(now);
    oscillator.stop(now + 0.35);
  } catch {
    activity("Audio cues are unavailable in this window");
  }
}

function playScareStinger(intensity) {
  try {
    const context = getAudioContext();
    if (!context) return;
    const oscillator = context.createOscillator();
    const gain = context.createGain();
    const now = context.currentTime;
    oscillator.type = "sawtooth";
    oscillator.frequency.setValueAtTime(190, now);
    oscillator.frequency.exponentialRampToValueAtTime(72, now + 0.16);
    gain.gain.setValueAtTime(0.035 + 0.055 * intensity, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.19);
    oscillator.connect(gain);
    gain.connect(context.destination);
    oscillator.start(now);
    oscillator.stop(now + 0.2);
  } catch {
    activity("Audio cues are unavailable in this window");
  }
}

function playUnlockChime() {
  try {
    const context = getAudioContext();
    if (!context) return;
    [523.25, 659.25, 783.99].forEach((frequency, index) => {
      const oscillator = context.createOscillator();
      const gain = context.createGain();
      const start = context.currentTime + index * 0.09;
      oscillator.type = "sine";
      oscillator.frequency.setValueAtTime(frequency, start);
      gain.gain.setValueAtTime(0.0001, start);
      gain.gain.exponentialRampToValueAtTime(0.08, start + 0.025);
      gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.28);
      oscillator.connect(gain);
      gain.connect(context.destination);
      oscillator.start(start);
      oscillator.stop(start + 0.3);
    });
  } catch {
    activity("Audio cues are unavailable in this window");
  }
}

function renderPreview(entries, truncated) {
  const list = document.getElementById("file-preview-list");
  list.replaceChildren();
  if (!entries || entries.length === 0) {
    const empty = document.createElement("li");
    empty.textContent = "No files or folders found.";
    list.appendChild(empty);
    return;
  }
  entries.forEach((entry) => {
    const item = document.createElement("li");
    item.textContent = `${entry.directory ? "Folder" : "File"}: ${entry.name}`;
    list.appendChild(item);
  });
  if (truncated) {
    const item = document.createElement("li");
    item.textContent = "Preview limited to first 50 entries.";
    list.appendChild(item);
  }
}

async function openLockDialog() {
  const addButton = document.getElementById("add-folder");
  addButton.disabled = true;
  addButton.classList.add("is-loading");
  let selected;
  try {
    selected = await awaitApiTask(await window.pywebview.api.select_folder());
  } catch (error) {
    activity(`Could not open folder picker: ${error.message || error}`);
    return;
  } finally {
    addButton.disabled = false;
    addButton.classList.remove("is-loading");
  }
  if (!selected.selected) {
    if (selected.error) activity(selected.error);
    return;
  }
  document.getElementById("selected-path").textContent = selected.path;
  document.getElementById("lock-dialog").dataset.path = selected.path;
  document.getElementById("lock-error").textContent = "";
  renderPreview(selected.preview, selected.preview_truncated);
  document.getElementById("lock-dialog").showModal();
  renderAnswerFields();
}

function renderAnswerFields() {
  const importance = document.getElementById("importance").value;
  const container = document.getElementById("answer-fields");
  container.replaceChildren();
  defaultQuestions[importance].forEach((placeholder, index) => {
    const questionLabel = document.createElement("label");
    questionLabel.textContent = `Security question ${index + 1}`;
    const question = document.createElement("input");
    question.type = "text";
    question.required = true;
    question.maxLength = 200;
    question.className = "custom-question";
    question.placeholder = placeholder;
    question.autocomplete = "off";
    questionLabel.appendChild(question);

    const answerLabel = document.createElement("label");
    answerLabel.textContent = `Answer ${index + 1}`;
    const answer = document.createElement("input");
    answer.type = "password";
    answer.required = true;
    answer.maxLength = 200;
    answer.className = "custom-answer";
    answer.autocomplete = "new-password";
    answerLabel.appendChild(answer);
    container.append(questionLabel, answerLabel);
  });
  const master = document.getElementById("master-passphrase");
  document.getElementById("master-field").hidden = importance !== "CRITICAL";
  master.required = importance === "CRITICAL";
  if (importance !== "CRITICAL") master.value = "";
}

async function openTarget(path) {
  await refreshFolders();
  const target = normalizeTarget(path);
  const result = await window.pywebview.api.get_folders();
  const folder = result.folders.find((item) =>
    normalizeTarget(item.path) === target
  );
  if (folder) {
    await selectVault(folder);
    activity(`Guardian summoned for ${folder.name}`);
    document.getElementById("answer-input").focus();
  } else {
    activity("Target is not a registered CryptKeeper vault");
  }
}

function normalizeTarget(path) {
  return path.replaceAll("/", "\\").replace(/\\+$/, "").toLowerCase();
}

window.openTarget = openTarget;

document.getElementById("importance").addEventListener("change", renderAnswerFields);
document.getElementById("add-folder").addEventListener("click", openLockDialog);
document.getElementById("cancel-lock").addEventListener("click", () =>
  document.getElementById("lock-dialog").close()
);
document.getElementById("unlock-button").addEventListener("click", unlock);
document.getElementById("reveal-answer").addEventListener("click", () => {
  const input = document.getElementById("answer-input");
  input.type = input.type === "password" ? "text" : "password";
  const button = document.getElementById("reveal-answer");
  const revealed = input.type === "text";
  button.setAttribute("aria-pressed", String(revealed));
  button.setAttribute("aria-label", revealed ? "Hide answer" : "Reveal answer");
  button.title = revealed ? "Hide answer" : "Reveal answer";
});
document.getElementById("mute-toggle").addEventListener("click", (event) => {
  soundsMuted = !soundsMuted;
  const button = event.currentTarget;
  button.setAttribute("aria-pressed", String(soundsMuted));
  button.setAttribute("aria-label", soundsMuted ? "Enable sound cues" : "Mute sound cues");
  button.title = soundsMuted ? "Enable sound cues" : "Mute sound cues";
});
document.getElementById("lock-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const dialog = document.getElementById("lock-dialog");
  const importance = document.getElementById("importance").value;
  const questions = [...document.querySelectorAll(".custom-question")].map((input) => input.value.trim());
  const answers = [...document.querySelectorAll(".custom-answer")].map((input) => input.value);
  const master = document.getElementById("master-passphrase").value;
  const error = document.getElementById("lock-error");
  error.textContent = "";
  const button = document.getElementById("confirm-lock");
  button.disabled = true;
  button.classList.add("is-loading");
  try {
    const result = await awaitApiTask(await window.pywebview.api.lock_folder(
      dialog.dataset.path, importance, questions, answers, master
    ));
    if (result.ok) {
      dialog.close();
      await refreshFolders(result.folders);
      activity(result.warning || result.activity);
    } else {
      error.textContent = result.error || "Could not seal this folder.";
    }
  } catch (exception) {
    error.textContent = `Could not seal this folder: ${exception.message || exception}`;
  } finally {
    button.disabled = false;
    button.classList.remove("is-loading");
  }
});

window.addEventListener("pywebviewready", async () => {
  await refreshFolders();
});

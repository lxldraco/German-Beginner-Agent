const SCHEMA_VERSION = 2;
const MODULES = { vocabulary: "Vocabulary", dialogue: "Dialog", grammar: "Grammar" };
const TITLES = { practice: "Practice", notebook: "Notebook", dashboard: "Dashboard", profile: "Profile" };
const THEME_KEYS = ["accent", "canvas", "surface", "field", "control", "segment", "text", "muted", "track", "success", "error"];

const percent = (value) => `${Math.min(100, Math.max(0, value))}%`;
const accuracyLabel = (value) => value === null ? "—" : percent(value);
const settingsDiffer = (left, right) => left.quantity !== right.quantity || left.newRatio !== right.newRatio;
const COMPARISON_STATUS = {
  supported: "Supported", partly_supported: "Partly supported",
  divergent: "Divergent", insufficient_evidence: "Insufficient evidence",
};

function makeElement(tag, value) {
  const element = document.createElement(tag);
  if (value !== undefined) element.textContent = value;
  return element;
}

function progressRow(name, value, label) {
  const row = makeElement("div");
  row.className = "progress-row";
  const progress = makeElement("span");
  progress.className = "progressbar";
  progress.setAttribute("role", "progressbar");
  progress.setAttribute("aria-label", `${name} ${label}`);
  progress.setAttribute("aria-valuenow", parseFloat(percent(value)));
  const fill = makeElement("span");
  fill.style.transform = `scaleX(${parseFloat(percent(value)) / 100})`;
  progress.append(fill);
  row.append(makeElement("span", name), progress);
  return row;
}

function initialize(root, initialModel) {
  const role = (name) => root.querySelector(`[data-role="${name}"]`);
  const action = (name) => root.querySelector(`[data-action="${name}"]`);
  const settingFields = [...root.querySelectorAll("[data-setting]")];
  const tabButtons = [...root.querySelectorAll("[data-module]")];
  const routeButtons = [...root.querySelectorAll("[data-route]")];
  const answer = role("answer");
  const check = role("check");
  const hint = root.querySelector("#practice-hint");
  const userSelect = role("user");
  const notice = role("model-notice");
  const analysisDialog = role("analysis-dialog");
  const resetDialog = role("reset-dialog");
  const waitNotice = role("model-wait");
  const drafts = new Map();
  let model = initialModel;
  let route = "practice";
  let mode = "vocabulary";
  let draftSettings = { ...model.settings.draft };
  let pending = null;
  let pollTimer;
  let draftTimer;
  let renderedKey;
  const current = () => model.modules[mode];
  const questionKey = () => JSON.stringify([model.activeUser, model.day, current().question?.id]);

  function send(name, payload = {}, forQuestion = false) {
    if (pending) return;
    clearTimeout(pollTimer);
    clearTimeout(draftTimer);
    const requestId = model.requestId + 1;
    const scope = forQuestion ? { module: mode, questionId: current().question.id } : {};
    const settings = settingsDiffer(draftSettings, model.settings.draft) ? { settingsDraft: draftSettings } : {};
    pending = { requestId, name, mode, route, key: questionKey() };
    renderControls();
    root.practiceEmit({ schemaVersion: SCHEMA_VERSION, requestId, name,
      payload: { userId: model.activeUser, day: model.day, ...scope, ...settings, ...payload } });
  }

  function schedulePoll() {
    clearTimeout(pollTimer);
    if (model.settings.resetOpen) return;
    const jobs = model.model;
    if (jobs.dayRunning || jobs.dialogRunning || jobs.analysisRunning) {
      pollTimer = setTimeout(() => {
        if (root.isConnected) send("poll_model");
      }, 450);
    }
  }

  for (const user of model.users) {
    const option = makeElement("option", user.name);
    option.value = user.id;
    userSelect.append(option);
  }

  function renderNavigation() {
    const isPractice = route === "practice";
    role("title").textContent = TITLES[route];
    role("level").hidden = !isPractice;
    root.querySelector(".module-tabs").hidden = !isPractice;
    role("module-content").hidden = !isPractice;
    role("placeholder").hidden = isPractice;
    role("placeholder-title").hidden = true;
    role("module-content").setAttribute("aria-labelledby", `practice-tab-${mode}`);
    for (const tab of tabButtons) {
      const active = tab.dataset.module === mode;
      tab.setAttribute("aria-selected", String(active));
      tab.tabIndex = active ? 0 : -1;
      tab.classList.toggle("button-active", active);
    }
    for (const button of routeButtons) {
      if (button.dataset.route === route) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    }
  }

  function setHint(open) {
    hint.hidden = !open;
    hint.textContent = open ? current().question.hint : "";
    action("hint").setAttribute("aria-expanded", String(open));
  }

  function renderExercise() {
    const { question, feedback, pendingAnswer, completed, quantity } = current();
    const name = MODULES[mode];
    const key = questionKey();
    role("level").textContent = model.user.level;
    role("exercise").setAttribute("aria-label", `${name} question`);
    role("module-level").textContent = `${name} · ${question?.level ?? model.user.level}`;
    role("progress").textContent = `Module progress: ${completed} / ${quantity}`;
    role("question").textContent = question?.prompt ?? `${name} practice complete`;
    role("topic").textContent = question
      ? [question.isNew ? "New" : "Review", question.topic].filter(Boolean).join(" · ") : "All questions for this day are complete.";
    role("answer-form").hidden = !question;
    if (key !== renderedKey) {
      answer.value = drafts.get(key) ?? "";
      setHint(false);
      renderedKey = key;
    }
    if (feedback) answer.value = feedback.answer;
    if (pendingAnswer) answer.value = pendingAnswer;
    check.textContent = feedback ? "Next Question" : "Check Answer";
    const status = role("feedback");
    const message = feedback?.correct ? "Correct." : "Correct answer:";
    if (feedback) {
      status.textContent = [`${message} ${feedback.reference}`, feedback.reason, feedback.explanation]
        .filter(Boolean).join(" · ");
    } else if (pendingAnswer) {
      status.textContent = model.model.dialogRunning ? "Checking your Dialog answer…"
        : model.model.dialogError || "Your answer is ready to retry.";
    } else {
      status.textContent = "";
    }
    status.classList.toggle("success", feedback?.correct === true);
    status.classList.toggle("error", feedback?.correct === false);
  }

  function renderProgress() {
    role("day").textContent = model.day;
    role("total-accuracy").textContent = accuracyLabel(model.totalAccuracy);
    role("completion").replaceChildren(...Object.entries(MODULES).map(([id, name]) => {
      const { completed, quantity } = model.modules[id];
      return progressRow(name, 100 * completed / quantity, "completion");
    }));
    role("session-accuracy").replaceChildren(...Object.entries(MODULES).map(([id, name]) => {
      const column = makeElement("div");
      column.append(makeElement("span", name), makeElement("strong", accuracyLabel(model.modules[id].accuracy)));
      return column;
    }));
    const checkpoint = current().checkpoint;
    role("checkpoint").hidden = !checkpoint;
    role("checkpoint").textContent = checkpoint
      ? `${MODULES[mode]} ${checkpoint.start}–${checkpoint.end} · ${accuracyLabel(checkpoint.accuracy)}` : "";
    role("plan").replaceChildren(...Object.entries(MODULES).map(([id, name]) =>
      progressRow(name, model.modules[id].review, "review share")));
  }

  function renderUser() {
    const user = model.user;
    userSelect.value = user.id;
    role("user-name").textContent = user.name;
    role("user-level").textContent = user.level;
    role("user-days").textContent = user.days;
    role("user-accuracy").replaceChildren(...Object.entries(MODULES).map(([id, name]) => {
      const row = makeElement("div");
      row.append(makeElement("dt", `${name} Accuracy`), makeElement("dd", accuracyLabel(user.accuracy[id])));
      return row;
    }));
  }

  function renderAnalysis() {
    const { analysis, preset, analysisRunning, analysisError } = model.model;
    const status = role("analysis-status");
    status.textContent = analysisRunning ? "Analyzing your recent practice…" : analysisError;
    status.hidden = !status.textContent;
    role("analysis-weakness").textContent = analysis ? analysis.weak_tag.join(", ") || "No recurring weakness" : "—";
    role("analysis-persona").textContent = analysis ? analysis.persona.replaceAll("**", "") : "—";
    role("preset-weakness").textContent = preset.weak_tag.join(", ") || "—";
    role("preset-persona").textContent = preset.persona || "—";
    role("analysis-comparison").hidden = !analysis;
    if (analysis) {
      role("comparison-title").textContent = `Comparison · ${COMPARISON_STATUS[analysis.overall_status]}`;
      role("comparison-findings").replaceChildren(...analysis.comparison.map((finding) => {
        const row = makeElement("li");
        row.append(makeElement("strong", `${finding.category} · ${COMPARISON_STATUS[finding.status]}`),
          document.createTextNode(` · ${finding.claim} — ${finding.evidence}`));
        return row;
      }));
      const recency = role("recency-note");
      recency.textContent = analysis.recency_note;
      recency.hidden = !analysis.recency_note;
    }
  }

  function showNotice(title, message, dialogActions = false) {
    role("notice-title").textContent = title;
    role("notice-message").textContent = message;
    action("notice-retry").hidden = !dialogActions;
    action("notice-skip").hidden = !dialogActions;
    if (!notice.open) notice.showModal();
  }

  function renderModelWait() {
    if (typeof waitNotice.showPopover !== "function") return;
    const jobs = model.model;
    const message = jobs.dayRunning ? "Preparing the next day…"
      : jobs.dialogRunning ? "Checking your Dialog answer…" : "";
    const open = waitNotice.matches(":popover-open");
    if (message && !resetDialog.open && !analysisDialog.open && !notice.open) {
      if (waitNotice.textContent !== message) waitNotice.textContent = message;
      if (!open) waitNotice.showPopover();
    } else if (open) {
      waitNotice.hidePopover();
    }
  }

  function settingIsLocked(field) {
    return field === "quantity" ? model.settings.quantityLocked : model.settings.ratioLocked;
  }

  function renderSettings() {
    for (const input of settingFields) {
      const field = input.dataset.setting;
      const value = draftSettings[field];
      if (field === "quantity" && model.settings.quantityLocked) {
        input.min = 1;
        input.max = 50;
        input.step = 1;
        for (const [label, bound] of [...input.parentElement.querySelectorAll("small")].entries()) {
          bound.textContent = label === 0 ? input.min : input.max;
        }
      } else if (field === "newRatio" && model.settings.ratioLocked) {
        input.step = 1;
      }
      input.value = value;
      input.style.setProperty("--fill", percent(100 * (value - Number(input.min)) / (Number(input.max) - Number(input.min))));
      role(`${field}-display`).textContent = field === "newRatio" ? percent(value) : value;
    }
    role("settings-draft-note").hidden = model.settings.resetOpen
      || !settingsDiffer(draftSettings, model.settings.confirmed);
  }

  function renderControls() {
    const { question, feedback, pendingAnswer } = current();
    const blocked = Boolean(pending || model.model.dayRunning);
    answer.readOnly = Boolean(feedback || pendingAnswer || blocked);
    check.hidden = Boolean(pendingAnswer && !model.model.dialogRunning);
    check.disabled = Boolean(blocked || pendingAnswer || !question || (!feedback && !answer.value.trim()));
    action("retry-dialog").hidden = !pendingAnswer || model.model.dialogRunning;
    action("retry-dialog").disabled = blocked;
    action("skip").disabled = Boolean(blocked || !question);
    action("hint").disabled = Boolean(blocked || !question);
    userSelect.disabled = Boolean(pending);
    for (const button of [action("confirm"), action("reset")]) button.disabled = Boolean(pending);
    for (const button of [action("confirm-reset"), action("cancel-reset")]) button.disabled = Boolean(pending);
    action("next-day").disabled = blocked;
    action("reanalyze-user").disabled = Boolean(pending || model.model.analysisRunning);
    action("analyze-user").disabled = Boolean(pending);
    for (const input of settingFields) input.disabled = Boolean(pending || settingIsLocked(input.dataset.setting));
  }

  function render() {
    renderNavigation();
    renderExercise();
    renderProgress();
    renderUser();
    renderAnalysis();
    renderSettings();
    renderControls();
    role("settings-status").textContent = model.model.dayRunning ? "Preparing the next day…" : model.status;
    if (model.settings.resetOpen && !resetDialog.open) resetDialog.showModal();
    if (!model.settings.resetOpen && resetDialog.open) resetDialog.close();
    renderModelWait();
    schedulePoll();
  }

  role("answer-form").addEventListener("submit", (event) => {
    event.preventDefault();
    const { question, feedback, pendingAnswer } = current();
    if (!question || pendingAnswer) return;
    if (feedback) send("next_question", {}, true);
    else if (answer.value.trim()) send("check_answer", { answer: answer.value }, true);
  });
  answer.addEventListener("input", () => {
    drafts.set(questionKey(), answer.value);
    renderControls();
  });
  action("skip").addEventListener("click", () => {
    send(current().feedback ? "next_question" : "skip_question", {}, true);
  });
  action("retry-dialog").addEventListener("click", () => send("retry_dialog", {}, true));
  action("close-notice").addEventListener("click", () => notice.close());
  action("notice-retry").addEventListener("click", () => {
    notice.close();
    send("retry_dialog", {}, true);
  });
  action("notice-skip").addEventListener("click", () => {
    notice.close();
    send("skip_question", {}, true);
  });
  action("analyze-user").addEventListener("click", () => {
    analysisDialog.showModal();
    if (!model.model.analysisRunning) send("analyze_user");
  });
  action("reanalyze-user").addEventListener("click", () => send("analyze_user"));
  action("close-analysis").addEventListener("click", () => analysisDialog.close());
  action("hint").addEventListener("click", () => {
    const opening = hint.hidden;
    setHint(opening);
    if (opening) send("show_hint", {}, true);
  });

  for (const button of routeButtons) {
    button.addEventListener("click", () => { route = button.dataset.route; renderNavigation(); });
  }
  for (const [index, tab] of tabButtons.entries()) {
    tab.addEventListener("click", () => { mode = tab.dataset.module; render(); });
    tab.addEventListener("keydown", (event) => {
      const targets = { ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: tabButtons.length - 1 };
      if (!Object.hasOwn(targets, event.key)) return;
      event.preventDefault();
      const next = tabButtons[(targets[event.key] + tabButtons.length) % tabButtons.length];
      next.click();
      next.focus();
    });
  }
  for (const input of settingFields) {
    input.addEventListener("input", () => {
      draftSettings[input.dataset.setting] = Number(input.value);
      renderSettings();
      role("settings-status").textContent = "";
    });
    input.addEventListener("change", () => {
      clearTimeout(draftTimer);
      draftTimer = setTimeout(() => {
        if (root.isConnected && settingsDiffer(draftSettings, model.settings.draft)) send("draft_settings");
      }, 200);
    });
  }
  action("confirm").addEventListener("click", () => send("confirm_settings", draftSettings));
  action("reset").addEventListener("click", () => send("reset_settings"));
  action("cancel-reset").addEventListener("click", () => send("cancel_reset_settings"));
  action("confirm-reset").addEventListener("click", () => send("confirm_reset_settings"));
  resetDialog.addEventListener("cancel", (event) => {
    event.preventDefault();
    send("cancel_reset_settings");
  });
  action("next-day").addEventListener("click", () => send("next_day"));
  userSelect.addEventListener("change", () => send("change_user", { targetUserId: userSelect.value }));

  render();
  return (updated) => {
    if (pending && updated.requestId < pending.requestId) return;
    const acknowledged = pending;
    const previous = model;
    const sameLearner = updated.activeUser === previous.activeUser;
    const advanced = sameLearner && updated.day !== previous.day;
    pending = null;
    model = updated;
    draftSettings = { ...model.settings.draft };
    if (["next_question", "skip_question"].includes(acknowledged?.name)) drafts.delete(acknowledged.key);
    if (advanced) {
      for (const key of drafts.keys()) {
        const [user, day] = JSON.parse(key);
        if (user === previous.activeUser && day === previous.day) drafts.delete(key);
      }
    }
    render();
    if (acknowledged?.name === "cancel_reset_settings" && previous.settings.resetOpen && !model.settings.resetOpen) {
      showNotice("Reset canceled", model.status);
    } else if (sameLearner && model.model.dayNotice && model.model.dayNotice !== previous.model.dayNotice
               && !resetDialog.open) {
      showNotice("Next Day", model.model.dayNotice);
    } else if (sameLearner && mode === "dialogue" && current().pendingAnswer && model.model.dialogError
               && model.model.dialogError !== previous.model.dialogError && !resetDialog.open) {
      showNotice("Dialog grading", `${model.model.dialogError} Your answer was saved. You can retry or skip.`, true);
    }
    if (route !== "practice" || acknowledged?.route !== route || acknowledged.mode !== mode) return;
    if (acknowledged.name === "check_answer" && current().feedback) check.focus();
    if (["next_question", "skip_question"].includes(acknowledged.name) && current().question) answer.focus();
  };
}

function setDesktopDisplayHeight(root) {
  const displayHeight = 1200;
  let resolution;

  function update() {
    const pixelRatio = window.devicePixelRatio || 1;
    const query = `(resolution: ${pixelRatio}dppx)`;
    root.style.setProperty("--desktop-column-height", `${displayHeight / pixelRatio}px`);
    if (resolution?.media === query) return;
    resolution?.removeEventListener("change", update);
    resolution = window.matchMedia(query);
    resolution.addEventListener("change", update);
  }

  window.addEventListener("resize", update);
  update();
  return () => {
    window.removeEventListener("resize", update);
    resolution?.removeEventListener("change", update);
  };
}

export default function mount({ parentElement, data, setTriggerValue }) {
  const root = parentElement.querySelector(".practice-demo");
  if (!root || data?.schemaVersion !== SCHEMA_VERSION) return;
  root.practiceEmit = (event) => setTriggerValue("event", event);
  for (const key of THEME_KEYS) {
    const color = data.theme?.[key];
    if (/^#[0-9a-f]{6}$/i.test(color ?? "")) root.style.setProperty(`--${key}`, color);
  }
  for (const element of root.querySelectorAll("[data-icon]")) {
    const src = data.icons?.[element.dataset.icon];
    if (/^data:image\/svg\+xml;base64,[a-z0-9+/=]+$/i.test(src ?? "")) {
      element.style.setProperty("--icon", `url("${src}")`);
    }
  }
  if (root.updatePractice) root.updatePractice(data.practice);
  else root.updatePractice = initialize(root, data.practice);

  return setDesktopDisplayHeight(root);
}

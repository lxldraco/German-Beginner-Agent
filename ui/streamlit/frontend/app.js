const SCHEMA_VERSION = 2;
const MODULES = { vocabulary: "Vocabulary", dialogue: "Dialog", grammar: "Grammar" };
const TITLES = { practice: "Practice", notebook: "Notebook", dashboard: "Dashboard", profile: "Profile" };
const THEME_KEYS = ["accent", "canvas", "surface", "field", "control", "segment", "text", "muted", "track", "success", "error"];

const percent = (value) => `${Math.min(100, Math.max(0, value))}%`;
const accuracyLabel = (value) => value === null ? "—" : percent(value);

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
  const drafts = new Map();
  let model = initialModel;
  let route = "practice";
  let mode = "vocabulary";
  let draftSettings = { ...model.settings.confirmed };
  let pending = null;
  let renderedKey;
  const current = () => model.modules[mode];
  const questionKey = () => JSON.stringify([model.activeUser, model.day, current().question?.id]);

  function send(name, payload = {}, forQuestion = false) {
    if (pending) return;
    const requestId = model.requestId + 1;
    const scope = forQuestion ? { module: mode, questionId: current().question.id } : {};
    pending = { requestId, name, mode, route, key: questionKey() };
    renderControls();
    root.practiceEmit({ schemaVersion: SCHEMA_VERSION, requestId, name,
      payload: { userId: model.activeUser, day: model.day, ...scope, ...payload } });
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
    action("bookmark").setAttribute("aria-pressed", String(Boolean(question?.bookmarked)));
    const status = role("feedback");
    const message = feedback?.correct ? "Correct." : "Correct answer:";
    status.textContent = feedback ? `${message} ${feedback.reference} · ${feedback.explanation}`
      : pendingAnswer ? "This answer needs model grading. You can skip this question." : "";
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
    role("weaknesses").textContent = user.weaknesses;
    role("user-accuracy").replaceChildren(...Object.entries(MODULES).map(([id, name]) => {
      const row = makeElement("div");
      row.append(makeElement("dt", name), makeElement("dd", accuracyLabel(user.accuracy[id])));
      return row;
    }));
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
      if (field === "newRatio") {
        input.title = model.settings.automaticRatio ? "The review mix is automatic until you confirm a ratio." : "";
      }
    }
  }

  function renderControls() {
    const { question, feedback, pendingAnswer } = current();
    answer.readOnly = Boolean(feedback || pendingAnswer || pending);
    check.disabled = Boolean(pending || pendingAnswer || !question || (!feedback && !answer.value.trim()));
    action("skip").disabled = Boolean(pending || !question);
    action("bookmark").disabled = Boolean(pending || !question);
    action("hint").disabled = Boolean(pending || !question);
    userSelect.disabled = Boolean(pending);
    for (const button of [action("confirm"), action("reset"), action("next-day")]) {
      button.disabled = Boolean(pending);
    }
    for (const input of settingFields) input.disabled = Boolean(pending || settingIsLocked(input.dataset.setting));
  }

  function render() {
    renderNavigation();
    renderExercise();
    renderProgress();
    renderUser();
    renderSettings();
    renderControls();
    role("settings-status").textContent = model.status;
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
  action("bookmark").addEventListener("click", () => {
    send("toggle_bookmark", { marked: !current().question.bookmarked }, true);
  });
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
  }
  action("confirm").addEventListener("click", () => send("confirm_settings", draftSettings));
  action("reset").addEventListener("click", () => send("reset_settings"));
  action("next-day").addEventListener("click", () => send("next_day"));
  userSelect.addEventListener("change", () => send("change_user", { targetUserId: userSelect.value }));

  render();
  return (updated) => {
    if (pending && updated.requestId < pending.requestId) return;
    const acknowledged = pending;
    const advanced = acknowledged?.name === "next_day" && updated.day !== model.day;
    pending = null;
    model = updated;
    if (advanced || ["change_user", "confirm_settings", "reset_settings"].includes(acknowledged?.name)) {
      draftSettings = { ...model.settings.confirmed };
    }
    if (["next_question", "skip_question"].includes(acknowledged?.name)) drafts.delete(acknowledged.key);
    if (advanced) drafts.clear();
    render();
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

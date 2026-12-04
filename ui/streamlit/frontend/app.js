const MODULES = ["Vocabulary", "Dialog", "Grammar"];
const TITLES = { practice: "Practice", notebook: "Notebook", dashboard: "Dashboard", profile: "Profile" };
const THEME_KEYS = ["accent", "canvas", "surface", "field", "control", "segment", "text", "muted", "track", "success", "error"];

const percent = (value) => `${Math.min(100, Math.max(0, value))}%`;

function normalizeAnswer(value) {
  return value.trim().normalize("NFC").toLocaleLowerCase("de")
    .replace(/[äöüß]/g, (letter) => ({ ä: "ae", ö: "oe", ü: "ue", ß: "ss" })[letter])
    .replace(/\s+/g, " ");
}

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

function initialize(root, model) {
  const role = (name) => root.querySelector(`[data-role="${name}"]`);
  const settingFields = [...root.querySelectorAll("[data-setting]")];
  const tabButtons = [...root.querySelectorAll("[data-module]")];
  const routeButtons = [...root.querySelectorAll("[data-route]")];
  const answer = role("answer");
  const check = role("check");
  const hint = root.querySelector("#practice-hint");
  const userSelect = role("user");
  const emit = (name, payload) => root.practiceEmit({ schemaVersion: 1, name, payload });

  const state = {
    route: "practice",
    module: "vocabulary",
    userId: model.activeUser,
    day: model.day,
    completed: model.initial.completed,
    questionIndex: 0,
    draft: { ...model.defaults },
    confirmed: { ...model.defaults },
    active: { ...model.defaults },
    correct: 0,
    answered: 0,
    bookmarks: new Set(),
    feedback: null,
  };
  const question = () => model.questions[state.questionIndex % model.questions.length];
  const currentUser = () => model.users.find((user) => user.id === state.userId);
  const eventContext = () => ({ userId: state.userId, day: state.day });
  const practiceEvent = () => ({ ...eventContext(), questionId: question().id, module: "vocabulary" });
  const vocabularyDone = () => state.completed >= state.active.quantity;

  for (const user of model.users) {
    const option = makeElement("option", user.name);
    option.value = user.id;
    userSelect.append(option);
  }
  userSelect.value = state.userId;

  function renderNavigation() {
    const isPractice = state.route === "practice";
    const isVocabulary = state.module === "vocabulary";
    role("title").textContent = TITLES[state.route];
    role("level").hidden = !isPractice;
    root.querySelector(".module-tabs").hidden = !isPractice;
    role("module-content").hidden = !isPractice;
    role("exercise").hidden = !isVocabulary;
    role("day-panel").hidden = !isVocabulary;
    const placeholder = role("placeholder");
    if (isPractice && !isVocabulary) {
      role("module-content").append(placeholder);
    } else if (!isPractice) {
      role("module-content").after(placeholder);
    }
    placeholder.hidden = isPractice && isVocabulary;
    const placeholderTitle = role("placeholder-title");
    placeholderTitle.hidden = !isPractice;
    placeholderTitle.textContent = isPractice
      ? MODULES.find((name) => name.toLowerCase() === state.module) : "";
    role("module-content").setAttribute("aria-labelledby", `practice-tab-${state.module}`);
    for (const tab of tabButtons) {
      const active = tab.dataset.module === state.module;
      tab.setAttribute("aria-selected", String(active));
      tab.tabIndex = active ? 0 : -1;
      tab.classList.toggle("button-active", active);
    }
    for (const button of routeButtons) {
      if (button.dataset.route === state.route) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    }
  }

  function renderExercise() {
    const item = question();
    const level = currentUser().level;
    const finished = vocabularyDone() && !state.feedback;
    role("level").textContent = level;
    role("module-level").textContent = `Vocabulary · ${level}`;
    role("progress").textContent = `Module progress: ${state.completed} / ${state.active.quantity}`;
    role("question").textContent = finished ? "Vocabulary practice complete" : item.prompt;
    role("topic").textContent = finished ? "All questions for this day are complete." : `${item.isNew ? "New" : "Review"} · ${item.topic}`;
    role("answer-form").hidden = finished;
    answer.readOnly = Boolean(state.feedback);
    check.textContent = state.feedback ? "Next Question" : "Check Answer";
    check.disabled = !state.feedback && !answer.value.trim();
    const bookmark = root.querySelector('[data-action="bookmark"]');
    bookmark.setAttribute("aria-pressed", String(state.bookmarks.has(`${state.userId}:${item.id}`)));
    const feedback = role("feedback");
    feedback.textContent = state.feedback?.message ?? "";
    feedback.classList.toggle("success", state.feedback?.correct === true);
    feedback.classList.toggle("error", state.feedback?.correct === false);
  }

  function setHint(open) {
    hint.hidden = !open;
    hint.textContent = open ? question().hint : "";
    root.querySelector('[data-action="hint"]').setAttribute("aria-expanded", String(open));
  }

  function renderProgress() {
    const inSession = state.answered ? Math.round((100 * state.correct) / state.answered) : null;
    const initial = model.initial;
    const dailyValues = [(100 * state.completed) / state.active.quantity, initial.dialogProgress, initial.grammarProgress];
    role("day").textContent = state.day;
    role("total-accuracy").textContent = percent(inSession ?? initial.totalAccuracy);
    role("completion").replaceChildren(...MODULES.map((name, i) => progressRow(name, dailyValues[i], "completion")));
    role("session-accuracy").replaceChildren(...MODULES.map((name, i) => {
      const column = makeElement("div");
      column.append(makeElement("span", name), makeElement("strong", percent(i === 0 && inSession !== null ? inSession : initial.accuracy[i])));
      return column;
    }));
    const ratioDifference = model.defaults.newRatio - state.active.newRatio;
    role("plan").replaceChildren(...MODULES.map((name, i) => progressRow(name, initial.review[i] + ratioDifference, "review share")));
  }

  function renderUser() {
    const user = currentUser();
    role("user-name").textContent = user.name;
    role("user-level").textContent = user.level;
    role("user-days").textContent = user.days + state.day - model.day;
    role("weaknesses").textContent = user.weaknesses;
    role("user-accuracy").replaceChildren(...MODULES.map((name, i) => {
      const row = makeElement("div");
      row.append(makeElement("dt", name), makeElement("dd", percent(user.accuracy[i])));
      return row;
    }));
  }

  function renderSettings() {
    for (const input of settingFields) {
      const field = input.dataset.setting;
      const value = state.draft[field];
      input.value = value;
      input.style.setProperty("--fill", percent(100 * (value - Number(input.min)) / (Number(input.max) - Number(input.min))));
      role(`${field}-display`).textContent = field === "newRatio" ? percent(value) : value;
    }
  }

  function advanceQuestion(focus = true) {
    state.questionIndex += 1;
    state.feedback = null;
    answer.value = "";
    setHint(false);
    renderExercise();
    renderProgress();
    if (focus && !vocabularyDone()) answer.focus();
  }

  role("answer-form").addEventListener("submit", (event) => {
    event.preventDefault();
    if (state.feedback) {
      emit("next_question", practiceEvent());
      advanceQuestion();
      return;
    }
    if (!answer.value.trim() || vocabularyDone()) return;
    const correct = normalizeAnswer(answer.value) === normalizeAnswer(question().answer);
    state.feedback = {
      correct,
      message: correct ? `Correct. ${question().answer}` : `Correct answer: ${question().answer}`,
    };
    state.completed += 1;
    state.answered += 1;
    state.correct += Number(correct);
    emit("check_answer", { ...practiceEvent(), answer: answer.value });
    renderExercise();
    renderProgress();
    check.focus();
  });
  answer.addEventListener("input", () => { check.disabled = !answer.value.trim(); });
  root.querySelector('[data-action="skip"]').addEventListener("click", () => {
    if (state.feedback) emit("next_question", practiceEvent());
    else if (!vocabularyDone()) {
      state.completed += 1;
      emit("skip_question", practiceEvent());
    }
    advanceQuestion();
  });
  root.querySelector('[data-action="bookmark"]').addEventListener("click", () => {
    const id = `${state.userId}:${question().id}`;
    const marked = !state.bookmarks.has(id);
    if (marked) state.bookmarks.add(id);
    else state.bookmarks.delete(id);
    emit("toggle_bookmark", { ...practiceEvent(), marked });
    renderExercise();
  });
  root.querySelector('[data-action="hint"]').addEventListener("click", () => {
    const open = hint.hidden;
    setHint(open);
    emit("toggle_hint", { ...practiceEvent(), open });
  });

  for (const button of routeButtons) {
    button.addEventListener("click", () => { state.route = button.dataset.route; renderNavigation(); });
  }
  for (const [index, tab] of tabButtons.entries()) {
    tab.addEventListener("click", () => { state.module = tab.dataset.module; renderNavigation(); });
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
      state.draft[input.dataset.setting] = Number(input.value);
      role("settings-status").textContent = "";
      renderSettings();
    });
  }
  root.querySelector('[data-action="confirm"]').addEventListener("click", () => {
    state.confirmed = { ...state.draft };
    role("settings-status").textContent = "Settings saved for the next day.";
    emit("confirm_settings", { ...eventContext(), ...state.confirmed });
  });
  root.querySelector('[data-action="reset"]').addEventListener("click", () => {
    state.draft = { ...state.confirmed };
    role("settings-status").textContent = "Restored saved settings.";
    renderSettings();
    emit("reset_settings", { ...eventContext(), ...state.draft });
  });
  root.querySelector('[data-action="next-day"]').addEventListener("click", () => {
    const previousDay = state.day;
    state.day += 1;
    state.active = { ...state.confirmed };
    state.draft = { ...state.confirmed };
    state.completed = 0;
    state.correct = 0;
    state.answered = 0;
    role("settings-status").textContent = `Day ${state.day} started.`;
    renderSettings();
    renderUser();
    advanceQuestion(false);
    emit("next_day", { ...eventContext(), previousDay, ...state.active });
  });
  userSelect.addEventListener("change", () => {
    state.userId = userSelect.value;
    state.day = model.day;
    state.completed = model.initial.completed;
    state.correct = 0;
    state.answered = 0;
    state.questionIndex = 0;
    state.feedback = null;
    state.active = { ...model.defaults };
    state.confirmed = { ...model.defaults };
    state.draft = { ...model.defaults };
    role("settings-status").textContent = "";
    answer.value = question().initialAnswer ?? "";
    setHint(false);
    renderSettings();
    renderUser();
    renderExercise();
    renderProgress();
    emit("change_user", eventContext());
  });

  answer.value = question().initialAnswer ?? "";
  renderNavigation();
  renderExercise();
  renderProgress();
  renderUser();
  renderSettings();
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
  if (!root || data?.schemaVersion !== 1) return;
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
  if (!root.practiceInitialized) {
    initialize(root, data.practice);
    root.practiceInitialized = true;
  }

  return setDesktopDisplayHeight(root);
}

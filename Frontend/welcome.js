// First launch: a handwritten "hello", then name your assistant. Settings can rename it or replay this.
document.addEventListener("DOMContentLoaded", function () {
  const el = (id) => document.getElementById(id);
  const screen = el("Welcome");
  const input = el("WelcomeName");
  const error = el("WelcomeError");
  const backend = typeof eel !== "undefined" && eel.get_setup; // false when only the web page is hosted
  const behind = [...document.querySelectorAll(".top, .stage, .dock")];
  const spokenName = (name) => name.replace(/^(hey|hi|ok|okay) (?=\S)/i, "");

  function showName(name) {
    document.title = name + " · Personal Intelligence";
    document.querySelectorAll("[data-assistant-name]").forEach((node) => (node.textContent = name));
    el("InputAssistantName").value = name;
  }

  function step(name) {
    screen.querySelectorAll(".welcome__step").forEach((s) => s.classList.toggle("is-on", s.dataset.step === name));
  }

  function open() {
    behind.forEach((node) => (node.inert = true)); // keep Tab inside the welcome screen
    input.value = "";
    preview();
    screen.hidden = false;
    screen.classList.remove("is-leaving");
    step("");
    setTimeout(() => {
      step("hello"); // turning it off and on restarts the handwriting
      el("WelcomeStart").focus({ preventScroll: true }); // Enter works straight away
    }, 50);
  }

  function close(animate) {
    behind.forEach((node) => (node.inert = false));
    screen.classList.add("is-leaving");
    setTimeout(() => (screen.hidden = true), animate ? 700 : 0);
  }

  function preview() {
    const name = input.value.trim().replace(/\s+/g, " ");
    el("WelcomeHint").textContent = name ? `Say “Hey ${spokenName(name)}” to wake me up.` : "You can change it later in Settings.";
    el("WelcomeSave").disabled = !name;
    error.textContent = "";
  }

  function save(name, greet, done) {
    if (backend) return eel.set_assistant_name(name, greet)(done);
    localStorage.setItem("assistantName", name);
    done({ success: true, name: name });
  }

  el("WelcomeStart").addEventListener("click", () => {
    step("name");
    setTimeout(() => input.focus(), 350);
  });
  input.addEventListener("input", preview);
  screen.querySelectorAll("[data-name]").forEach((chip) =>
    chip.addEventListener("click", () => {
      input.value = chip.dataset.name;
      preview();
      input.focus();
    })
  );
  el("WelcomeForm").addEventListener("submit", (e) => {
    e.preventDefault();
    if (el("WelcomeSave").disabled) return;
    el("WelcomeSave").disabled = true;
    save(input.value.trim(), true, (result) => {
      if (!result.success) {
        error.textContent = result.error;
        el("WelcomeSave").disabled = false;
        return;
      }
      showName(result.name);
      step("ready");
      setTimeout(() => close(true), 2200);
    });
  });

  // Settings
  el("SaveAssistantName").addEventListener("click", () =>
    save(el("InputAssistantName").value.trim(), false, (result) => {
      if (result.success) showName(result.name);
      el("AssistantNameResult").textContent = result.success ? `Saved. I'm ${result.name} now.` : result.error;
    })
  );
  el("ReplayWelcome").addEventListener("click", () => {
    bootstrap.Modal.getInstance(el("exampleModal")).hide();
    open();
  });

  function begin(setup) {
    showName(setup.name);
    setup.done ? close(false) : open();
  }
  if (backend) {
    eel.get_setup()(begin);
  } else {
    const saved = localStorage.getItem("assistantName");
    begin({ name: saved || "Hey Dude", done: !!saved });
  }
});

// The first time the app opens: "hello friend" among floating demos, then name your assistant, then the app.
// Settings can rename it or replay this; so does opening index.html#welcome.

// Hosted as a plain web page there is no Python behind it, so say that instead of waiting forever
if (typeof eel === "undefined") {
  const explain = () =>
    window.showGeminiResponse("This page is a preview of the interface. Install the app on Windows to talk to your assistant.");
  window.eel = { expose() {}, stop_assistant() {}, confirm_answer() {}, allCommands: explain, voice_command: explain };
  document.addEventListener("DOMContentLoaded", () => {
    document.querySelector("#connectionStatus .status-text").textContent = "preview";
  });
}

document.addEventListener("DOMContentLoaded", function () {
  const el = (id) => document.getElementById(id);
  const screen = el("Welcome");
  const input = el("WelcomeName");
  const error = el("WelcomeError");
  const backend = eel.get_setup; // false when only the web page is hosted
  const behind = [...document.querySelectorAll(".side, .top, .stage, .dock")];
  let setup = {}; // what Python knows: name, shortcut, whether the wake word is on
  const spokenName = (name) => name.replace(/^(hey|hi|ok|okay) (?=\S)/i, "");

  function showName(name) {
    document.title = name + " · Personal Intelligence";
    document.querySelectorAll("[data-assistant-name]").forEach((node) => (node.textContent = name));
    el("InputAssistantName").value = name;
  }

  function step(name) {
    screen.dataset.at = name;
    screen.querySelectorAll(".welcome__step").forEach((s) => s.classList.toggle("is-on", s.dataset.step === name));
  }

  function open(currentName) {
    document.body.classList.add("is-welcoming"); // pauses the app's animations underneath
    behind.forEach((node) => (node.inert = true)); // keep Tab inside the welcome screen
    input.value = currentName || "";
    preview();
    screen.hidden = false;
    screen.classList.remove("is-leaving");
    step("");
    setTimeout(() => {
      step("hello"); // turning it off and on restarts the handwriting
      screen.focus({ preventScroll: true });
    }, 50);
  }

  function close(animate) {
    behind.forEach((node) => (node.inert = false));
    document.body.classList.remove("is-welcoming"); // the app's own entrance plays now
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

  function start() {
    step("name");
    setTimeout(() => {
      input.focus();
      input.select();
    }, 350);
  }
  el("WelcomeStart").addEventListener("click", start);
  screen.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && e.target === screen && screen.dataset.at === "hello") start();
  });
  // The cards drift a little with the pointer
  screen.addEventListener("pointermove", (e) => {
    if (screen.dataset.at !== "hello") return;
    el("Demos").style.setProperty("--mx", (e.clientX / innerWidth - 0.5).toFixed(3));
    el("Demos").style.setProperty("--my", (e.clientY / innerHeight - 0.5).toFixed(3));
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
      const ways = [setup.wake && `Say “Hey ${spokenName(result.name)}”`, setup.shortcut && `press ${setup.shortcut}`].filter(Boolean).join(" or ");
      if (ways) el("WelcomeReady").textContent = ways[0].toUpperCase() + ways.slice(1) + " in any app to talk.";
      step("ready");
      setTimeout(() => close(true), 3600);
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
    open(el("InputAssistantName").value.trim());
  });

  // Press the new shortcut in the field to choose it
  el("InputShortcut").addEventListener("keydown", (e) => {
    if (e.key === "Tab" || e.key === "Escape") return;
    e.preventDefault();
    const key = e.code.replace(/^(Key|Digit)/, "");
    if (e.repeat || /^(Control|Alt|Shift|Meta)/.test(e.code)) return;
    const keys = [e.ctrlKey && "Ctrl", e.altKey && "Alt", e.shiftKey && "Shift", key].filter(Boolean).join("+");
    eel.set_shortcut(keys)((result) => {
      if (result.success) el("InputShortcut").value = setup.shortcut = result.shortcut;
      el("ShortcutResult").textContent = result.success ? `Saved. Press ${result.shortcut} in any app.` : result.error;
    });
  });

  el("InputVoice").addEventListener("change", (e) => eel.set_voice(e.target.value));

  el("Autostart").addEventListener("change", (e) => eel.set_autostart(e.target.checked)((on) => (e.target.checked = on)));

  // Learning how you say the name: Python listens and reports each step
  el("TeachWake").addEventListener("click", () => {
    el("TeachWake").disabled = true;
    el("TeachResult").textContent = "Getting ready…";
    eel.teach_wake()((started) => {
      if (!started) wakeLesson("That cannot start right now. Try again in a moment.", "off");
    });
  });
  function wakeLesson(text, state) {
    el("TeachResult").textContent = text;
    el("TeachWake").disabled = state === "on";
  }
  if (backend) eel.expose(wakeLesson, "wakeLesson");

  function begin(found) {
    setup = found;
    const voices = setup.voices || { "": "Only in the Windows app" };
    el("InputVoice").replaceChildren(...Object.entries(voices).map(([id, label]) => new Option(label, id)));
    el("InputVoice").value = setup.voice || "";
    el("InputVoice").disabled = !setup.voices;
    showName(setup.name);
    el("InputShortcut").value = setup.shortcut || "Only in the Windows app";
    el("InputShortcut").disabled = !setup.shortcut;
    el("WakeSettings").hidden = !(setup.wake && setup.teach);
    el("AutostartRow").hidden = !("autostart" in setup);
    el("Autostart").checked = !!setup.autostart;
    if (setup.done && location.hash !== "#welcome") close(false);
    else open(setup.done ? setup.name : "");
  }
  if (backend) {
    eel.get_setup()(begin);
  } else {
    const saved = localStorage.getItem("assistantName");
    begin({ name: saved || "Hey Dude", done: !!saved });
  }
});

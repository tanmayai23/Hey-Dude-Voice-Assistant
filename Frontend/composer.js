// The typing box: the + menu, files, the model picker and Chat/Task mode.
// main.js calls window.composer.take() when a question is sent. Files are kept by Python (Backend/files.py).
$(function () {
  const el = (id) => document.getElementById(id);
  const box = el("ChatBox");
  const app = !!eel.get_models; // false in the web preview, which has no Python behind it
  const MAX_FILES = 5;
  let files = []; // each is {id, name, kind}, or {name, busy: true} while it is being added
  let tool = ""; // "", "search" or "image"
  const icon = (name) => `<i class="bi bi-${name}" aria-hidden="true"></i>`;

  // ---------- Menus ----------
  let opened = []; // [{menu, button}], a submenu after its parent
  const itemsOf = (menu) => [...menu.querySelectorAll("button:not(:disabled)")];

  function place(menu, button, beside) {
    const at = button.getBoundingClientRect();
    const { offsetWidth: w, offsetHeight: h } = menu;
    let left = at.left;
    let top = at.top - h - 12 >= 8 ? at.top - h - 12 : at.bottom + 12;
    if (beside) {
      const right = at.right + w + 22 <= innerWidth;
      const fits = right || at.left - w - 18 >= 0;
      left = right ? at.right + 14 : fits ? at.left - w - 14 : at.left + 24;
      top = fits ? at.bottom - h + 6 : at.top - h - 4; // no room beside it: above, without covering the item
    } else if (button.id === "ModelBtn") left = at.right - w;
    menu.style.left = Math.max(8, Math.min(left, innerWidth - w - 8)) + "px";
    menu.style.top = Math.max(8, Math.min(top, innerHeight - h - 8)) + "px";
  }
  function open(menu, button, beside) {
    if (!beside) close(0);
    menu.hidden = false;
    button.setAttribute("aria-expanded", "true");
    opened.push({ menu, button });
    place(menu, button, beside);
  }
  function close(depth = 0, focus) {
    while (opened.length > depth) {
      const { menu, button } = opened.pop();
      menu.hidden = true;
      button.setAttribute("aria-expanded", "false");
      if (focus) button.focus();
    }
  }
  const isOpen = (menu) => opened.some((o) => o.menu === menu);
  function toggle(menu, button, keyboard) {
    if (isOpen(menu)) return close(0, true);
    open(menu, button);
    if (keyboard) (menu.querySelector("[aria-checked=true]") || itemsOf(menu)[0]).focus();
  }
  function openSub(button, focus) {
    const menu = el(button.dataset.sub);
    if (!isOpen(menu)) {
      close(1);
      open(menu, button, true);
    }
    if (focus) itemsOf(menu)[0].focus();
  }
  document.addEventListener("click", (e) => {
    if (!e.target.closest(".popmenu, #PlusBtn, #ModelBtn")) close();
  });
  window.addEventListener("resize", () => close());

  document.querySelectorAll(".popmenu").forEach((menu) => {
    menu.addEventListener("mouseover", (e) => {
      const button = e.target.closest("button");
      if (!button || menu !== el("PlusMenu")) return;
      if (button.dataset.sub) openSub(button);
      else close(1);
    });
    menu.addEventListener("keydown", (e) => {
      const items = itemsOf(menu);
      const now = items.indexOf(document.activeElement);
      const to = { ArrowDown: now + 1, ArrowUp: now - 1, Home: 0, End: items.length - 1 }[e.key];
      if (to !== undefined) items[(to + items.length) % items.length].focus();
      else if (e.key === "ArrowRight" && document.activeElement.dataset.sub) openSub(document.activeElement, true);
      else if (e.key === "ArrowLeft" && opened.length > 1) close(1, true);
      else if (e.key === "Tab") return close(0, true);
      else return;
      e.preventDefault();
    });
  });
  document.addEventListener("keyup", (e) => { // before main.js, where Esc interrupts the assistant
    if (e.key !== "Escape" || !opened.length) return;
    e.stopImmediatePropagation();
    close(opened.length - 1, true);
  }, true);

  // ---------- The + menu ----------
  el("PlusBtn").onclick = (e) => toggle(el("PlusMenu"), el("PlusBtn"), !e.detail); // detail is 0 for the keyboard
  const actions = {
    upload: () => pick("FilePicker"),
    photos: () => pick("PhotoPicker"),
    drive: () => { el("DriveError").textContent = ""; el("DriveDialog").showModal(); el("DriveLink").focus(); },
    screen: () => fromPython("Screenshot", () => eel.add_screen()),
    clipboard: () => fromPython("Copied item", () => eel.add_clipboard()),
    search: () => setTool("search"),
    image: () => setTool("image"),
    briefing: () => window.sendText("Give me my daily briefing"),
    news: () => window.sendText("Latest news"),
    remind: () => start("Remind me in 10 minutes to "),
    note: () => start("Take a note: "),
  };
  document.querySelectorAll("#PlusMenu, #UploadMenu, #ToolMenu").forEach((menu) => (menu.onclick = (e) => {
    const button = e.target.closest("button");
    if (!button) return;
    if (button.dataset.sub) return openSub(button, !e.detail);
    close();
    if (!app) return eel.allCommands();
    actions[button.dataset.do]();
  }));
  function start(text) {
    setTool("");
    box.value = text;
    box.dispatchEvent(new Event("input"));
    box.focus();
  }

  // ---------- Files ----------
  const PICTURE = { image: "image", pdf: "file-earmark-pdf", text: "file-earmark-text" };
  function draw() {
    const nodes = files.map((file) => {
      const node = document.createElement("span");
      node.className = "attach" + (file.busy ? " is-busy" : "");
      node.innerHTML = file.busy ? '<span class="attach__spin"></span>'
        : file.kind === "image" ? '<img alt="" />' : icon(PICTURE[file.kind]);
      if (file.kind === "image") node.firstChild.src = "/files/" + file.id;
      const name = document.createElement("span");
      name.className = "attach__name";
      name.textContent = name.title = file.name;
      const remove = document.createElement("button");
      remove.type = "button";
      remove.innerHTML = icon("x-lg");
      remove.setAttribute("aria-label", "Remove " + file.name);
      remove.onclick = () => {
        files = files.filter((f) => f !== file);
        if (file.id) eel.discard_file(file.id);
        draw();
        box.focus();
      };
      node.append(name, remove);
      return node;
    });
    el("Attached").replaceChildren(...nodes);
    el("Attached").hidden = !nodes.length;
    window.ShowHideButton(box.value);
  }
  function say(problem) {
    el("ComposerError").textContent = problem;
    clearTimeout(say.timer);
    if (problem) say.timer = setTimeout(() => say(""), 7000);
  }
  function hold(name) { // a place in the row while the file is being added
    if (files.length >= MAX_FILES) return say(`You can add ${MAX_FILES} files at a time.`);
    const file = { name, busy: true };
    files.push(file);
    say("");
    draw();
    return file;
  }
  function settle(file, result) {
    if (!files.includes(file)) { // removed meanwhile
      if (result.id) eel.discard_file(result.id);
      return;
    }
    if (result.error) {
      files = files.filter((f) => f !== file);
      say(result.error);
    } else {
      delete file.busy;
      Object.assign(file, result);
    }
    draw();
  }
  async function upload(file) {
    const place = hold(file.name || "Pasted picture.png");
    if (!place) return;
    if (file.size > 20 * 2 ** 20) return settle(place, { error: `${place.name} is too big. The limit is 20 MB.` });
    let result;
    try {
      result = await (await fetch("/upload?name=" + encodeURIComponent(place.name), { method: "POST", body: file })).json();
    } catch {
      result = { error: `${place.name} could not be added.` };
    }
    settle(place, result);
  }
  function add(list) {
    if (!app || !list.length) return;
    setTool("");
    [...list].forEach(upload);
    box.focus();
  }
  function pick(id) {
    el(id).value = ""; // so the same file can be chosen again
    el(id).click();
  }
  el("FilePicker").onchange = el("PhotoPicker").onchange = (e) => add(e.target.files);
  box.addEventListener("paste", (e) => {
    if (!e.clipboardData.files.length || e.clipboardData.getData("text")) return;
    e.preventDefault();
    add(e.clipboardData.files);
  });

  // Screenshots, copied items and Drive files are collected by Python, which answers with fileReady or fileFailed
  let waiting = [];
  function fromPython(name, ask) {
    const place = hold(name);
    if (!place) return;
    setTool("");
    waiting.push(place);
    ask();
  }
  eel.expose(fileReady, "fileReady");
  eel.expose(fileFailed, "fileFailed");
  function fileReady(file) { const place = waiting.shift(); if (place) settle(place, file); }
  function fileFailed(problem) { const place = waiting.shift(); if (place) settle(place, { error: problem }); }

  el("DriveForm").onsubmit = (e) => {
    e.preventDefault();
    const link = el("DriveLink").value.trim();
    if (!/^https:\/\/(drive|docs)\.google\.com\//.test(link)) {
      el("DriveError").textContent = "Paste a link that starts with https://drive.google.com or https://docs.google.com.";
      return;
    }
    el("DriveDialog").close();
    el("DriveLink").value = "";
    fromPython("File from Drive", () => eel.add_drive(link));
  };
  el("DriveCancel").onclick = () => el("DriveDialog").close();

  // Dropping files anywhere on the page
  let depth = 0;
  const holdsFiles = (e) => app && e.dataTransfer && [...e.dataTransfer.types].includes("Files");
  const dropping = (on) => { if (!on) depth = 0; document.body.classList.toggle("is-dropping", on); };
  document.addEventListener("dragenter", (e) => { if (holdsFiles(e)) { depth++; dropping(true); } });
  document.addEventListener("dragleave", (e) => { if (holdsFiles(e) && --depth <= 0) dropping(false); });
  document.addEventListener("dragover", (e) => { if (holdsFiles(e)) e.preventDefault(); });
  document.addEventListener("drop", (e) => {
    if (!holdsFiles(e)) return;
    e.preventDefault();
    dropping(false);
    add(e.dataTransfer.files);
  });

  // ---------- Search Google and Create image ----------
  const TOOLS = {
    "": ["", "", "Ask me anything, or tell me what to do"],
    search: ["search", "Search", "What should I search for?"],
    image: ["palette", "Image", "Describe the picture you want"],
  };
  function setTool(name) {
    tool = name;
    const [picture, label, hint] = TOOLS[name];
    el("ToolChip").hidden = !name;
    el("ToolChip").innerHTML = name ? `${icon(picture)}<span>${label}</span>${icon("x")}` : "";
    el("ToolChip").setAttribute("aria-label", `Turn off ${label}`);
    box.placeholder = hint;
    if (name) box.focus();
  }
  el("ToolChip").onclick = () => { setTool(""); box.focus(); };

  // ---------- Model picker ----------
  let models = [];
  function showModels(chosen) {
    el("ModelName").textContent = { fast: "Fast", deep: "Deep", code: "Code" }[chosen] || models.find((m) => m.id === chosen).title;
    el("ModelMenu").replaceChildren(...models.map((m) => {
      const button = document.createElement("button");
      button.type = "button";
      button.setAttribute("role", "menuitemradio");
      button.setAttribute("aria-checked", m.id === chosen);
      button.disabled = m.locked;
      button.innerHTML = icon(m.locked ? "lock" : m.id === chosen ? "check-lg" : "blank") + "<span><b></b><small></small></span>";
      button.querySelector("b").textContent = m.title;
      button.querySelector("small").textContent = m.note;
      button.onclick = async () => { close(0, true); showModels(await eel.set_model(m.id)()); };
      return button;
    }));
  }
  el("ModelBtn").onclick = (e) => { if (models.length) toggle(el("ModelMenu"), el("ModelBtn"), !e.detail); };
  if (app) eel.get_models()((found) => { models = found.models; showModels(found.chosen); });

  // ---------- Chat or Task ----------
  const modes = [...document.querySelectorAll(".modes button")];
  function setMode(mode) {
    modes.forEach((b) => b.setAttribute("aria-pressed", b.dataset.mode === mode));
    el("ModeHint").textContent = mode === "task" ? "Give it a job with several steps and watch each one" : "";
    localStorage.setItem("mode", mode);
  }
  modes.forEach((b) => (b.onclick = () => { setMode(b.dataset.mode); box.focus(); }));
  setMode(localStorage.getItem("mode") === "task" ? "task" : "chat");

  // ---------- For main.js ----------
  window.composer = {
    hasFiles: () => files.length > 0,
    busy: () => files.some((f) => f.busy),
    say,
    take() { // what goes with the question; the box is empty again afterwards
      const options = { files, tool, task: localStorage.getItem("mode") === "task" };
      files = [];
      setTool("");
      draw();
      return options;
    },
  };
});

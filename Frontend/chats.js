// The sidebar and the open conversation. Chats are stored by Python in a file on this PC (Backend/chats.py).
$(function () {
  const el = (id) => document.getElementById(id);
  const body = document.body;
  const thread = el("Thread");
  const list = el("ChatList");
  const menu = el("ChatMenu");
  const saved = !!eel.get_chats; // false in the web preview, which has no Python behind it
  let current = null; // the open chat, null for a new one
  let menuChat = null;
  let latest = 0; // number of the newest list request, so a slow older one cannot overwrite it

  // ---------- Showing and hiding the sidebar ----------
  const narrow = window.matchMedia("(max-width: 900px)"); // there it covers the page, so it starts closed
  function showSide(open, remember) {
    body.classList.toggle("has-side", open);
    if (remember && !narrow.matches) localStorage.setItem("sidebar", open ? "open" : "closed");
  }
  const preferred = () => showSide(!narrow.matches && localStorage.getItem("sidebar") !== "closed");
  narrow.addEventListener("change", preferred);
  preferred();
  el("SideOpen").onclick = () => { showSide(true, true); el("SideClose").focus(); };
  el("SideClose").onclick = () => { showSide(false, true); el("SideOpen").focus(); };
  el("SideShade").onclick = () => showSide(false);

  // ---------- The conversation ----------
  let settledAt = 0;
  function settle() { // newest message in view; a long answer is shown from its question on
    const last = thread.lastElementChild;
    const from = last && last.classList.contains("said--assistant") && last.previousElementSibling || last;
    if (from) thread.scrollTop = from.offsetTop - thread.offsetTop - 14;
    settledAt = thread.scrollTop;
  }
  // The space changes with the window and the "Speaking" line; leave it alone if the user scrolled away
  new ResizeObserver(() => { if (Math.abs(thread.scrollTop - settledAt) < 4) settle(); }).observe(thread);

  // Answers may use markdown. It is built from text nodes, never from HTML, so an answer cannot run anything.
  function inline(node, text) {
    text.split(/(`[^`\n]+`|\*\*[^*\n]+\*\*)/).forEach((part) => {
      const tag = /^`.+`$/.test(part) ? "code" : /^\*\*.+\*\*$/.test(part) ? "strong" : "";
      if (!tag) return node.append(part);
      const piece = document.createElement(tag);
      piece.textContent = tag === "code" ? part.slice(1, -1) : part.slice(2, -2);
      node.append(piece);
    });
  }
  function codeBlock(code) {
    const block = document.createElement("div");
    block.className = "said__code";
    const copy = document.createElement("button");
    copy.type = "button";
    copy.textContent = "Copy";
    copy.onclick = async () => {
      await navigator.clipboard.writeText(code);
      copy.textContent = "Copied";
      setTimeout(() => (copy.textContent = "Copy"), 1500);
    };
    const pre = document.createElement("pre");
    pre.textContent = code;
    block.append(copy, pre);
    return block;
  }
  function markdown(node, text) {
    text.split(/^[ \t]*```[^\n]*\n?/m).forEach((part, i) => { // every second part is code
      if (i % 2) return node.append(codeBlock(part.replace(/\s+$/, "")));
      part.split("\n").forEach((line) => {
        if (!line.trim()) return;
        const heading = line.match(/^#{1,6}\s+(.*)/);
        const item = line.match(/^(\s*)(?:[-*•]|(\d+)[.)])\s+(.*)/);
        const row = document.createElement("p");
        if (heading) row.className = "said__heading";
        else if (item) {
          row.className = "said__item";
          row.style.marginLeft = Math.min(item[1].length, 8) * 8 + "px";
          row.dataset.mark = item[2] ? item[2] + "." : "•";
        }
        inline(row, heading ? heading[1].replace(/\*\*/g, "") : item ? item[3] : line);
        node.append(row);
      });
    });
  }
  function fileCards(files, role) {
    const row = document.createElement("div");
    row.className = "said__files said--" + role;
    files.forEach((file) => {
      const address = "/files/" + file.id;
      if (file.kind !== "image") {
        const card = document.createElement("span");
        card.className = "attach";
        card.innerHTML = `<i class="bi bi-file-earmark-${file.kind === "pdf" ? "pdf" : "text"}"></i>`;
        const name = document.createElement("span");
        name.className = "attach__name";
        name.textContent = file.name;
        card.append(name);
        return row.append(card);
      }
      const figure = document.createElement("figure");
      const picture = document.createElement("img");
      picture.src = address;
      picture.alt = file.name;
      picture.onload = settle;
      figure.append(picture);
      if (role === "assistant") {
        const save = document.createElement("a");
        save.href = address;
        save.download = file.name.replace(/[<>:"/\\|?*]/g, "") + file.id.slice(32);
        save.innerHTML = '<i class="bi bi-download"></i> Save';
        figure.append(save);
      }
      row.append(figure);
    });
    return row;
  }

  // Task mode: the steps, as they happen
  let steps = null;
  function taskStep(name, detail) {
    if (!steps) {
      steps = document.createElement("ol");
      steps.className = "steps";
      thread.append(steps);
    }
    const step = document.createElement("li");
    const title = document.createElement("b");
    title.textContent = name;
    step.append(title, detail ? " " + detail : "");
    steps.append(step);
    thread.scrollTop = thread.scrollHeight;
  }
  function endSteps() {
    if (steps) steps.classList.add("is-done");
    steps = null;
  }
  eel.expose(taskStep, "taskStep");
  window.endSteps = endSteps;

  function addMessage(role, text, files) {
    endSteps();
    if (files && files.length) thread.append(fileCards(files, role));
    const bubble = document.createElement("div");
    bubble.className = "said said--" + role;
    if (role === "assistant") markdown(bubble, text);
    else bubble.textContent = text;
    thread.append(bubble);
    body.classList.add("has-thread");
    settle();
  }
  function clearThread() {
    steps = null;
    thread.replaceChildren();
    body.classList.remove("has-thread");
  }

  function chatQuestion(chat, text, files) {
    if (chat !== current) clearThread(); // the first question of a new chat
    current = chat;
    addMessage("user", text, files);
    refresh();
  }
  function showGeminiResponse(text, chat, files) {
    window.setVoiceState("");
    if (!chat || chat === current) addMessage("assistant", text, files); // without a chat it is only a notice
    if (chat) refresh();
  }
  function newChat() {
    current = null;
    clearThread();
    window.setVoiceState("");
    mark();
  }
  window.showGeminiResponse = showGeminiResponse;
  eel.expose(chatQuestion, "chatQuestion");
  eel.expose(showGeminiResponse, "showGeminiResponse");
  eel.expose(newChat, "newChat");

  function show(chat, messages) {
    current = chat;
    clearThread();
    messages.forEach((m) => addMessage(m.role, m.text, m.files));
    window.setVoiceState("");
    mark();
  }
  async function openChat(chat) {
    const messages = await eel.open_chat(chat)();
    if (!messages) return refresh(); // it was deleted
    show(chat, messages);
    if (narrow.matches) showSide(false);
    el("ChatBox").focus();
  }
  el("NewChatBtn").onclick = () => {
    newChat();
    if (eel.reset_chat) eel.reset_chat();
    if (narrow.matches) showSide(false);
    el("ChatBox").focus();
  };
  el("HushBtn").onclick = () => eel.stop_assistant();

  // ---------- The list ----------
  function groupOf(chat) {
    if (chat.pinned) return "Pinned";
    const midnight = new Date().setHours(0, 0, 0, 0);
    const days = Math.ceil((midnight - chat.updated * 1000) / 86400000);
    return days <= 0 ? "Today" : days === 1 ? "Yesterday" : days <= 7 ? "Previous 7 days" : "Older";
  }
  function row(chat) {
    const node = el("ChatRow").content.firstElementChild.cloneNode(true);
    const [title, more] = node.children;
    node.dataset.id = chat.id;
    title.textContent = title.title = chat.title;
    title.onclick = () => openChat(chat.id);
    more.setAttribute("aria-label", "Options for " + chat.title);
    more.onclick = (e) => { e.stopPropagation(); openMenu(chat, more); };
    return node;
  }
  function mark() {
    list.querySelectorAll(".chatrow").forEach((node) => {
      const open = Number(node.dataset.id) === current;
      node.classList.toggle("is-open", open);
      node.firstElementChild.toggleAttribute("aria-current", open);
    });
  }
  async function refresh() {
    if (!saved || list.querySelector("input")) return; // not while a title is being edited
    const request = ++latest;
    const search = el("SideSearch").value.trim();
    const found = await eel.get_chats(search)();
    if (request !== latest || !found || list.querySelector("input")) return;
    const groups = new Map([["Pinned", []], ["Today", []], ["Yesterday", []], ["Previous 7 days", []], ["Older", []]]);
    found.chats.forEach((chat) => groups.get(groupOf(chat)).push(chat));
    const nodes = [];
    groups.forEach((chats, name) => {
      if (!chats.length) return;
      const heading = document.createElement("h2");
      heading.textContent = name;
      nodes.push(heading, ...chats.map(row));
    });
    list.replaceChildren(...nodes);
    el("ChatsEmpty").hidden = nodes.length > 0;
    el("ChatsEmpty").textContent = search ? "No chat matches that." : "Your chats will appear here.";
    el("DeleteAllBtn").hidden = !found.chats.length || !!search;
    mark();
    return found;
  }

  // ---------- Search ----------
  el("SideSearchBtn").onclick = () => {
    const box = el("SideSearch");
    box.hidden = !box.hidden;
    el("SideSearchBtn").setAttribute("aria-expanded", !box.hidden);
    if (box.hidden) { box.value = ""; refresh(); } else box.focus();
  };
  el("SideSearch").oninput = refresh;
  el("SideSearch").onkeyup = (e) => {
    if (e.key !== "Escape") return;
    e.stopPropagation(); // Esc elsewhere interrupts the assistant
    el("SideSearchBtn").click();
    el("SideSearchBtn").focus();
  };

  // ---------- Pin, rename, delete ----------
  function openMenu(chat, button) {
    const again = !menu.hidden && menuChat && menuChat.id === chat.id;
    closeMenu();
    if (again) return;
    menuChat = chat;
    menu.hidden = false;
    menu.querySelector("[data-do=pin] span").textContent = chat.pinned ? "Unpin" : "Pin";
    const at = button.getBoundingClientRect();
    menu.style.left = at.left + "px";
    menu.style.top = Math.min(at.bottom + 4, innerHeight - menu.offsetHeight - 8) + "px";
    button.closest(".chatrow").classList.add("has-menu");
    menu.firstElementChild.focus();
  }
  function closeMenu(focus) {
    if (menu.hidden) return;
    menu.hidden = true;
    const node = list.querySelector(".has-menu");
    if (node) node.classList.remove("has-menu");
    if (focus && node) node.lastElementChild.focus();
  }
  document.addEventListener("click", (e) => { if (!menu.contains(e.target)) closeMenu(); });
  list.addEventListener("scroll", () => closeMenu());
  menu.onkeydown = (e) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (step) {
      const items = [...menu.children];
      items[(items.indexOf(document.activeElement) + step + items.length) % items.length].focus();
      e.preventDefault();
    } else if (e.key === "Tab") closeMenu(true);
  };
  menu.onkeyup = (e) => { if (e.key === "Escape") { e.stopPropagation(); closeMenu(true); } };
  menu.onclick = (e) => {
    const action = e.target.closest("button");
    if (!action) return;
    const chat = menuChat;
    closeMenu(true);
    if (action.dataset.do === "pin") eel.pin_chat(chat.id, !chat.pinned)(refresh);
    else if (action.dataset.do === "rename") rename(chat);
    else ask("Delete this chat?", `“${chat.title}” will be deleted from this laptop. This cannot be undone.`, () => remove(chat.id));
  };

  function rename(chat) {
    const node = list.querySelector(`[data-id="${chat.id}"]`);
    const input = document.createElement("input");
    input.className = "chatrow__edit";
    input.value = chat.title;
    input.maxLength = 60;
    input.setAttribute("aria-label", "Chat name");
    node.replaceChildren(input);
    input.focus();
    input.select();
    let done = false;
    async function finish(save) {
      if (done) return;
      done = true;
      if (save && input.value.trim()) await eel.rename_chat(chat.id, input.value)();
      input.remove();
      refresh();
    }
    input.onblur = () => finish(true);
    input.onkeyup = (e) => {
      e.stopPropagation();
      if (e.key === "Enter" || e.key === "Escape") finish(e.key === "Enter");
    };
  }
  async function remove(chat) {
    const all = chat === undefined;
    await (all ? eel.delete_chat() : eel.delete_chat(chat))();
    if (all || chat === current) newChat();
    refresh();
  }
  el("DeleteAllBtn").onclick = () =>
    ask("Delete all chats?", "Every chat will be deleted from this laptop. This cannot be undone.", () => remove());

  // ---------- Dialogs ----------
  let onYes = null;
  function ask(title, text, yes) {
    el("AskTitle").textContent = title;
    el("AskText").textContent = text;
    onYes = yes;
    el("AskDialog").showModal();
    el("AskNo").focus(); // a stray Enter must not delete anything
  }
  el("AskNo").onclick = () => el("AskDialog").close();
  el("AskYes").onclick = () => { el("AskDialog").close(); onYes(); };
  document.querySelectorAll("dialog").forEach((d) => (d.onclick = (e) => { if (e.target === d) d.close(); }));

  const PAGES = {
    scheduled: ["Scheduled", "No reminders. Try “remind me to stretch in 5 minutes”."],
    notes: ["Notes", "No notes. Try “take a note: buy milk”."],
  };
  async function openPage(kind) {
    const items = saved ? await eel.get_saved(kind)() : [];
    el("PageTitle").textContent = PAGES[kind][0];
    el("PageEmpty").textContent = PAGES[kind][1];
    el("PageEmpty").hidden = items.length > 0;
    el("PageList").replaceChildren(...items.map((item) => {
      const li = document.createElement("li");
      const text = document.createElement("span");
      text.textContent = item.text;
      if (item.due) {
        const when = document.createElement("small");
        when.textContent = new Date(item.due * 1000).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
        text.append(when);
      }
      const bin = document.createElement("button");
      bin.type = "button";
      bin.className = "side__icon";
      bin.innerHTML = '<i class="bi bi-trash3"></i>';
      bin.setAttribute("aria-label", "Delete " + item.text);
      bin.onclick = async () => { await eel.remove_saved(kind, item.id)(); openPage(kind); };
      li.append(text, bin);
      return li;
    }));
    if (!el("PageDialog").open) el("PageDialog").showModal();
  }
  el("ScheduledBtn").onclick = () => openPage("scheduled");
  el("NotesBtn").onclick = () => openPage("notes");
  el("PageClose").onclick = () => el("PageDialog").close();

  // ---------- Start ----------
  async function start() {
    if (!saved) return;
    // Earlier versions kept one flat history in the browser: move it into chats, once
    const old = JSON.parse(localStorage.getItem("chatHistory") || "[]");
    if (old.length) {
      const items = old.map((m) => ({ text: m.message, answer: m.type === "gemini", time: Date.parse(m.fullDate) / 1000 || 0 }));
      if (!(await eel.import_history(items)())) return refresh();
    }
    localStorage.removeItem("chatHistory");
    const found = await refresh();
    if (found && found.current) show(found.current, await eel.open_chat(found.current)()); // the page was reloaded
  }
  start();
});

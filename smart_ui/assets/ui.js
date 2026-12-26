(() => {
  const $ = (selector) => document.querySelector(selector);
  const all = (selector) => [...document.querySelectorAll(selector)];
  const read = (key) => {
    try {
      return localStorage.getItem(key);
    } catch {
      return null;
    }
  };
  const write = (key, value) => {
    try {
      localStorage.setItem(key, value);
    } catch {}
  };
  const root = document.documentElement;
  $(".theme")?.addEventListener("click", () => {
    root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
    write("sf-theme", root.dataset.theme);
  });
  const menu = $(".mobile");
  menu?.addEventListener("click", () =>
    menu.setAttribute("aria-expanded", $("#nav").classList.toggle("open")),
  );
  $("#nav")?.addEventListener("click", () => {
    $("#nav").classList.remove("open");
    menu.setAttribute("aria-expanded", "false");
  });
  all(".dismiss").forEach(
    (btn) => (btn.onclick = () => btn.parentElement.remove()),
  );
  $("#reveal")?.addEventListener("click", (e) => {
    const show = $("#pw").type === "password";
    $("#pw").type = show ? "text" : "password";
    e.currentTarget.setAttribute(
      "aria-label",
      show ? "Hide password" : "Show password",
    );
  });
  const box = $("#messages");
  if (box) box.scrollTop = box.scrollHeight;
  all("[data-delete]").forEach(
    (form) =>
      (form.onsubmit = () =>
        confirm("Permanently delete this report and its messages?")),
  );
  const input = $("input[name=photo]");
  let photo;
  input?.addEventListener("change", () => {
    if (photo) URL.revokeObjectURL(photo);
    const file = input.files[0];
    const error =
      file &&
      (!["image/png", "image/jpeg", "image/webp"].includes(file.type) ||
        file.size > 5242880);
    input.setCustomValidity(
      error ? "Choose a JPG, PNG or WebP file up to 5 MB." : "",
    );
    $("#filetext").textContent = error
      ? input.validationMessage
      : file?.name || "";
    $("#preview").hidden = !file || error;
    if (file && !error) $("#preview").src = photo = URL.createObjectURL(file);
  });
  const key = "sf-bookmarks-" + document.body.dataset.user;
  let saved = new Set();
  try {
    saved = new Set(JSON.parse(read(key) || "[]"));
  } catch {}
  function sync() {
    all("[data-save]").forEach((b) =>
      b.setAttribute("aria-pressed", saved.has(b.dataset.save)),
    );
  }
  sync();
  const feed = $("#feed"),
    cards = all("[data-card]"),
    tabs = all("[data-tab]");
  let active = "all";
  function apply() {
    if (!feed) return;
    const q = $("#search").value.trim().toLowerCase().split(/\s+/);
    const cat = $("#category").value;
    const matches = cards.filter(
      (c) =>
        (!cat || c.dataset.category === cat) &&
        q.every((word) => c.dataset.text.includes(word)),
    );
    const show = (c, type) =>
      type === "all" ||
      type === c.dataset.kind ||
      (type === "saved" && saved.has(c.dataset.card));
    tabs.forEach((btn) => {
      btn.setAttribute("aria-pressed", btn.dataset.tab === active);
      btn.querySelector("span").textContent = matches.filter((c) =>
        show(c, btn.dataset.tab),
      ).length;
    });
    const visible = new Set(matches.filter((c) => show(c, active)));
    for (const c of cards) c.hidden = !visible.has(c);
    $("#count").textContent = visible.size + " reports shown";
    $("#empty").hidden = visible.size > 0;
    if (!visible.size) {
      const blank = active === "saved" && !cat && !q[0];
      $("#empty h3").textContent = blank
        ? "No saved reports"
        : cards.length
          ? "No matching reports"
          : "No active reports yet";
      $("#empty p").textContent = blank
        ? "Tap a bookmark on a report to save it here."
        : cards.length
          ? "Try a different word or category."
          : "Post a lost or found item above.";
      $("#reset").hidden = !cards.length;
    }
  }
  all("[data-save]").forEach(
    (btn) =>
      (btn.onclick = () => {
        const id = btn.dataset.save;
        if (saved.has(id)) saved.delete(id);
        else saved.add(id);
        write(key, JSON.stringify([...saved]));
        sync();
        apply();
      }),
  );
  if (feed) {
    tabs.forEach(
      (btn) =>
        (btn.onclick = () => {
          active = btn.dataset.tab;
          apply();
        }),
    );
    $("#search").oninput = apply;
    $("#category").onchange = apply;
    $("#sort").onchange = () => {
      const ordered = [...cards];
      if ($("#sort").value === "old") ordered.reverse();
      feed.append(...ordered);
    };
    $("#reset").onclick = () => {
      active = "all";
      $("#search").value = "";
      $("#category").value = "";
      apply();
    };
    apply();
    window.addEventListener("pageshow", (e) => {
      if (e.persisted) location.reload();
    });
  }
})();

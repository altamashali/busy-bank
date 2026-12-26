// Shared by the customer and admin pages.
const Bank = (() => {
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  const dollars = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
  const icons = { deposit: "+", fund: "+", withdraw: "−", transfer: "→", receive: "←", signup: "★" };

  const money = (cents) => dollars.format(cents / 100);

  async function request(url, options) {
    let response;
    try {
      response = await fetch(url, options);
    } catch {
      throw new Error("Can't reach the bank. Check that the server is running, then try again.");
    }
    if (response.status === 401) {
      location.href = "/";
      throw new Error("You've been signed out. Sign in again.");
    }
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "Something went wrong. Try again.");
    return data;
  }

  const get = (url) => request(url);
  const post = (url, body) =>
    request(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
      body: JSON.stringify(body),
    });

  function timeAgo(iso) {
    const date = new Date(iso);
    const minutes = Math.floor((Date.now() - date) / 60000);
    if (minutes < 1) return "Just now";
    if (minutes < 60) return `${minutes} min ago`;
    const time = date.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
    if (date.toDateString() === new Date().toDateString()) return `Today, ${time}`;
    return `${date.toLocaleDateString([], { month: "short", day: "numeric", year: "numeric" })}, ${time}`;
  }

  // Names come from users, so they are only ever added as text, never as HTML.
  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  let newestSeen = null;
  function renderFeed(list, items, emptyText) {
    list.replaceChildren(
      ...items.map((item) => {
        const row = element("li", newestSeen !== null && item.id > newestSeen ? "is-new" : "");
        const icon = element("span", `icon ${item.type}`, icons[item.type]);
        icon.setAttribute("aria-hidden", "true");
        const time = element("time", "", timeAgo(item.at));
        time.dateTime = item.at;
        const meta = element("span", "meta");
        if (item.detail) meta.append(element("span", "", item.detail));
        meta.append(time);
        row.append(icon, element("span", "text", item.text), meta);
        return row;
      })
    );
    if (!items.length) list.append(element("li", "empty", emptyText));
    newestSeen = Math.max(newestSeen ?? 0, ...items.map((item) => item.id));
  }

  let toastTimer;
  function toast(text) {
    const node = document.getElementById("toast");
    node.textContent = text;
    node.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => node.classList.remove("show"), 4000);
  }

  function showMessage(node, text) {
    node.textContent = text;
    node.hidden = !text;
    node.classList.toggle("warning", Boolean(text));
  }

  // Turns typed text into an amount like "1,234.50" and works out where the
  // cursor belongs, so commas can change without the cursor jumping.
  function formatAmount(raw, cursor) {
    let kept = "";
    let position = 0; // characters of `kept` before the cursor
    let dot = -1;
    [...raw].forEach((char, index) => {
      if (char === "." && dot < 0) {
        dot = kept.length;
        kept += char;
      } else if (/[0-9]/.test(char) && (dot < 0 || kept.length - dot <= 2)) {
        kept += char;
      }
      if (index < cursor) position = kept.length;
    });
    const zeros = kept.match(/^0+(?=[0-9])/)?.[0].length ?? 0;
    kept = kept.slice(zeros);
    position = Math.max(0, position - zeros);

    const [dollars, ...cents] = kept.split(".");
    const text = [dollars.replace(/\B(?=([0-9]{3})+$)/g, ","), ...cents].join(".");
    let caret = 0;
    for (let seen = 0; seen < position; caret++) if (text[caret] !== ",") seen++;
    return { text, caret };
  }

  document.querySelectorAll(".amount input").forEach((input) => {
    let previous = input.value;
    input.addEventListener("input", (event) => {
      let raw = input.value;
      let cursor = input.selectionStart;
      // Deleting only a comma would put it straight back, so delete the digit beside it.
      if (raw.length === previous.length - 1 && raw === previous.slice(0, cursor) + previous.slice(cursor + 1) && previous[cursor] === ",") {
        if (event.inputType === "deleteContentBackward") {
          raw = raw.slice(0, cursor - 1) + raw.slice(cursor);
          cursor--;
        } else if (event.inputType === "deleteContentForward") {
          raw = raw.slice(0, cursor) + raw.slice(cursor + 1);
        }
      }
      const { text, caret } = formatAmount(raw, cursor);
      if (text !== input.value) input.value = text;
      input.setSelectionRange(caret, caret);
      previous = text;
    });
    input.form.addEventListener("reset", () => (previous = ""));
  });

  // Runs a form's request once at a time and shows any problem next to the field.
  function onSubmit(form, send) {
    const message = form.querySelector(".message");
    const button = form.querySelector(".button.primary");
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (button.disabled) return;
      button.disabled = true;
      showMessage(message, "");
      try {
        const result = await send();
        form.reset();
        toast(result.message);
      } catch (error) {
        showMessage(message, error.message);
      } finally {
        button.disabled = false;
      }
    });
  }

  // Keeps the page live. Failed checks are skipped and tried again.
  function poll(refresh) {
    const run = async () => {
      if (!document.hidden) {
        await refresh().catch(() => {});
        document.querySelectorAll("time").forEach((node) => {
          node.textContent = timeAgo(node.dateTime);
        });
      }
      setTimeout(run, 4000);
    };
    setTimeout(run, 4000);
  }

  const initialState = () => JSON.parse(document.getElementById("state").textContent);

  return { money, get, post, element, renderFeed, toast, showMessage, onSubmit, poll, initialState };
})();

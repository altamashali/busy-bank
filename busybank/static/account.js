(() => {
  const $ = (id) => document.getElementById(id);
  let state;
  let shown = "";

  function render(next) {
    const text = JSON.stringify(next);
    if (text === shown) return;
    const previousNewest = state?.activity[0]?.id;
    state = next;
    shown = text;
    $("balance").textContent = Bank.money(state.balance_cents);
    Bank.renderFeed($("feed"), state.activity, "Nothing yet. Make a deposit to get started.");
    if (previousNewest !== undefined) {
      const received = state.activity.find((i) => i.type === "receive" && i.id > previousNewest);
      if (received) Bank.toast(received.text);
    }
  }

  // Tabs: Send, Deposit, Withdraw
  const tabs = [...document.querySelectorAll('[role="tab"]')];
  function selectTab(tab) {
    tabs.forEach((other) => {
      const active = other === tab;
      other.setAttribute("aria-selected", active);
      other.tabIndex = active ? 0 : -1;
      $(other.getAttribute("aria-controls")).hidden = !active;
    });
  }
  tabs.forEach((tab, index) => {
    tab.addEventListener("click", () => selectTab(tab));
    tab.addEventListener("keydown", (event) => {
      const move = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
      if (!move) return;
      const next = tabs[(index + move + tabs.length) % tabs.length];
      selectTab(next);
      next.focus();
    });
  });

  // Finding someone to send to
  let recipient = null;
  let searchTimer;
  let searchId = 0;
  const input = $("recipient");
  const results = $("recipient-results");
  const status = $("recipient-status");

  function pick(customer) {
    recipient = customer;
    searchId++; // ignore any search still on its way
    clearTimeout(searchTimer);
    $("recipient-search").hidden = Boolean(customer);
    $("recipient-picked").hidden = !customer;
    results.hidden = true;
    status.textContent = "";
    if (customer) {
      $("picked-name").textContent = customer.name;
      $("picked-username").textContent = `@${customer.username}`;
    }
  }

  async function search() {
    const query = input.value.trim();
    const id = ++searchId;
    if (!query) {
      results.hidden = true;
      status.textContent = "";
      return;
    }
    let customers;
    try {
      customers = await Bank.get(`/api/customers?q=${encodeURIComponent(query)}`);
    } catch (error) {
      if (id === searchId) status.textContent = error.message;
      return;
    }
    if (id !== searchId) return;
    results.replaceChildren(
      ...customers.map((customer) => {
        const button = Bank.element("button", "", customer.name);
        button.type = "button";
        button.append(Bank.element("span", "muted", `@${customer.username}`));
        button.addEventListener("click", () => {
          pick(customer);
          $("send-amount").focus();
        });
        const row = Bank.element("li");
        row.append(button);
        return row;
      })
    );
    results.hidden = !customers.length;
    status.textContent = customers.length
      ? "Choose who to send to."
      : `No customer matches “${query}”. Check the spelling or try their username.`;
  }

  input.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(search, 180);
  });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      clearTimeout(searchTimer);
      search();
    }
  });
  $("recipient-change").addEventListener("click", () => {
    pick(null);
    input.select();
  });

  // Forms
  document.querySelectorAll("form[data-action]").forEach((form) => {
    const action = form.dataset.action;
    const amount = form.elements.amount;
    const message = form.querySelector(".message");

    amount.addEventListener("input", () => {
      const cents = Math.round(Number(amount.value.replace(/[$,\s]/g, "")) * 100);
      const over = cents - state.balance_cents;
      const warn = "spends" in form.dataset && over > 0;
      Bank.showMessage(
        message,
        warn ? `This would overdraw your account by ${Bank.money(over)}. You have ${Bank.money(state.balance_cents)}.` : ""
      );
    });

    Bank.onSubmit(form, async () => {
      if (action === "send" && !recipient) {
        search();
        throw new Error("Choose who to send to first.");
      }
      const body = { amount: amount.value };
      if (action === "send") body.to = recipient.username;
      const result = await Bank.post(`/api/${action}`, body);
      render(result.state);
      if (action === "send") pick(null);
      return result;
    });
  });

  render(Bank.initialState());
  Bank.poll(async () => render(await Bank.get("/api/account")));
})();

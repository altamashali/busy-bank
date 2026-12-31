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

  // Forms
  document.querySelectorAll("form[data-action]").forEach((form) => {
    const action = form.dataset.action;
    const amount = form.elements.amount;
    const message = form.querySelector(".message");

    form.addEventListener("input", () => {
      const cents = Math.round(Number(amount.value.replace(/[$,\s]/g, "")) * 100);
      const over = cents - state.balance_cents;
      const warn = "spends" in form.dataset && over > 0;
      Bank.showMessage(
        message,
        warn ? `This would overdraw your account by ${Bank.money(over)}. You have ${Bank.money(state.balance_cents)}.` : ""
      );
    });

    Bank.onSubmit(form, async () => {
      const body = { amount: amount.value };
      if (action === "send") body.to = form.elements.to.value;
      const result = await Bank.post(`/api/${action}`, body);
      render(result.state);
      return result;
    });
  });

  render(Bank.initialState());
  Bank.poll(async () => render(await Bank.get("/api/account")));
})();

(() => {
  const feed = document.getElementById("feed");
  const filter = document.getElementById("activity-type");
  const fundForm = document.getElementById("fund-form");
  const topAccounts = document.querySelector("#top-accounts tbody");

  function renderSummary(summary) {
    document.querySelectorAll("[data-money]").forEach((node) => {
      node.textContent = Bank.money(summary[node.dataset.money]);
    });
    document.querySelectorAll("[data-count]").forEach((node) => {
      node.textContent = summary[node.dataset.count].toLocaleString("en-US");
    });
    document.querySelectorAll("[data-volume]").forEach((node) => {
      const { count, cents } = summary[node.dataset.volume];
      node.replaceChildren(
        Bank.money(cents),
        Bank.element("span", "muted", `${count.toLocaleString("en-US")} total`)
      );
    });

    const largest = summary.top[0]?.balance_cents || 1;
    topAccounts.replaceChildren(
      ...summary.top.map((customer) => {
        const row = Bank.element("tr");
        const name = Bank.element("td", "", customer.name);
        name.append(Bank.element("span", "muted", `@${customer.username}`));
        const barCell = Bank.element("td", "bar-cell");
        const bar = Bank.element("span", "bar");
        bar.style.width = `${(customer.balance_cents / largest) * 100}%`;
        barCell.append(bar);
        row.append(name, barCell, Bank.element("td", "num", Bank.money(customer.balance_cents)));
        return row;
      })
    );
    document.getElementById("top-accounts").hidden = !summary.top.length;
    document.getElementById("top-empty").hidden = summary.top.length > 0;
  }

  let shown = "";
  function render(state) {
    const text = JSON.stringify(state);
    if (text === shown) return;
    shown = text;
    if (topAccounts) renderSummary(state.summary);
    if (feed) Bank.renderFeed(feed, state.activity, "No activity to show yet.");
  }

  let latest = 0;
  async function refresh() {
    const id = ++latest;
    const type = filter ? encodeURIComponent(filter.value) : "";
    const state = await Bank.get(`/api/admin?type=${type}`);
    if (id === latest) render(state);
  }

  filter?.addEventListener("change", () => refresh().catch((error) => Bank.toast(error.message)));

  if (fundForm) {
    Bank.onSubmit(fundForm, async () => {
      const result = await Bank.post("/api/admin/fund", { amount: fundForm.elements.amount.value });
      latest++; // ignore any refresh that started before this deposit
      render(result.state);
      return result;
    });
  }

  render(Bank.initialState());
  if (filter?.value) refresh().catch(() => {}); // the browser restored a filter
  Bank.poll(refresh);
})();

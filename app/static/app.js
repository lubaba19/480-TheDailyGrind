/* The Daily Grind - front end. Plain JS, talks to the Flask JSON API. */
"use strict";

const view = document.getElementById("view");
let META = null; // { statuses, categories, employees }

/* ------------------------------------------------------------------ helpers */

const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const money = (n) => Number(n || 0).toLocaleString("en-US", { style: "currency", currency: "USD" });
const num = (n) => Number(n || 0).toLocaleString("en-US");
const fmtDate = (s) => {
  if (!s) return "—";
  const d = new Date(s.replace(" ", "T"));
  return d.toLocaleString("en-US", { month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit" });
};
const badge = (status) => `<span class="badge ${esc(status)}">${esc(status)}</span>`;
const fullName = (p) => `${p.first_name} ${p.last_name}`;

async function api(path, options = {}) {
  const opts = { headers: { "Content-Type": "application/json" }, ...options };
  if (opts.body && typeof opts.body !== "string") opts.body = JSON.stringify(opts.body);
  let res;
  try {
    res = await fetch(path, opts);
  } catch {
    throw new Error("Cannot reach the app server. Is `python app/app.py` still running?");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    // db_error is MySQL's own error text, e.g. "1452 (23000): Cannot add or update a child row ..."
    const err = new Error(data.db_error ? `${data.error} MySQL said: ${data.db_error}` : data.error || `Request failed (${res.status})`);
    err.hint = data.error;
    err.dbError = data.db_error;
    throw err;
  }
  return data;
}

let toastTimer;
function toast(msg, isError = false) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.className = "show" + (isError ? " error" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (el.className = ""), isError ? 5000 : 2500);
}

function showError(err) {
  view.innerHTML = `
    <div class="page-head"><h1>Something went wrong</h1></div>
    <div class="error-box">
      <p><strong>${esc(err.message)}</strong></p>
      <p>Check that the MySQL80 service is running, that <code>app/.env</code> has your MySQL login,
      and that you loaded <code>db/schema.sql</code> and <code>db/sample_data.sql</code>.</p>
    </div>`;
}

function pageHead(title, sub, actions = "") {
  return `<div class="page-head"><div><h1>${esc(title)}</h1>${sub ? `<p class="page-sub">${esc(sub)}</p>` : ""}</div><div>${actions}</div></div>`;
}

function table(columns, rows, { onRowClass = "", empty = "Nothing to show." } = {}) {
  if (!rows.length) return `<div class="empty">${esc(empty)}</div>`;
  const head = columns.map((c) => `<th class="${c.num ? "num" : ""}">${esc(c.label)}</th>`).join("");
  const body = rows
    .map((r, i) => {
      const cells = columns
        .map((c) => `<td class="${c.num ? "num" : ""} ${c.wrap ? "wrap" : ""}">${c.html ? c.html(r) : esc(c.value ? c.value(r) : r[c.key])}</td>`)
        .join("");
      return `<tr class="${onRowClass}" data-index="${i}">${cells}</tr>`;
    })
    .join("");
  return `<div class="table-wrap"><table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`;
}

/* Single-series horizontal bar list. Label and value are always printed as
   text, so the chart doubles as its own table; hover shows a tooltip. */
function bars(rows, format) {
  if (!rows.length) return `<div class="empty">No sales yet.</div>`;
  const max = Math.max(...rows.map((r) => Number(r.value)));
  return `<div class="bars">${rows
    .map(
      (r) => `
      <div class="bar-row" data-tip="${esc(r.label)}: ${esc(format(r.value))}">
        <span class="bar-label" title="${esc(r.label)}">${esc(r.label)}</span>
        <div class="bar-track"><div class="bar-fill" style="width:${(Number(r.value) / max) * 100}%"></div></div>
        <span class="bar-value">${esc(format(r.value))}</span>
      </div>`
    )
    .join("")}</div>`;
}

const tooltip = document.getElementById("tooltip");
document.addEventListener("mouseover", (e) => {
  const row = e.target.closest("[data-tip]");
  if (!row) return tooltip.classList.remove("show");
  tooltip.textContent = row.dataset.tip;
  tooltip.classList.add("show");
});
document.addEventListener("mousemove", (e) => {
  tooltip.style.left = e.clientX + 14 + "px";
  tooltip.style.top = e.clientY + 14 + "px";
});

/* ------------------------------------------------------------------ modal */

const modal = document.getElementById("modal");
modal.addEventListener("click", (e) => {
  if (e.target === modal || e.target.closest("[data-close]")) modal.close();
});

function openModal(title, bodyHtml, footerHtml) {
  document.getElementById("modal-title").textContent = title;
  document.getElementById("modal-body").innerHTML = bodyHtml;
  document.getElementById("modal-footer").innerHTML = footerHtml;
  if (!modal.open) modal.showModal();
  return modal;
}

const employeeOptions = (selected) =>
  META.employees
    .map((e) => `<option value="${e.employee_id}" ${e.employee_id === selected ? "selected" : ""}>${esc(fullName(e))} — ${esc(e.job_position)}</option>`)
    .join("");

const categoryOptions = (selected) =>
  META.categories.map((c) => `<option value="${c.category_id}" ${c.category_id === selected ? "selected" : ""}>${esc(c.category_name)}</option>`).join("");

/* ------------------------------------------------------------------ dashboard */

async function renderDashboard() {
  const d = await api("/api/dashboard");
  const statusLine = META.statuses
    .map((s) => `${badge(s)} <strong>${num((d.status_counts.find((x) => x.status === s) || {}).count)}</strong>`)
    .join("&nbsp;&nbsp;");

  view.innerHTML = `
    ${pageHead("Dashboard", "Sales exclude cancelled orders.")}
    <div class="grid kpis">
      <div class="card"><div class="kpi-label">Revenue</div><div class="kpi-value">${money(d.kpis.revenue)}</div><div class="kpi-note">all non-cancelled orders</div></div>
      <div class="card"><div class="kpi-label">Orders</div><div class="kpi-value">${num(d.kpis.orders)}</div><div class="kpi-note">${num(d.kpis.open_orders)} still open</div></div>
      <div class="card"><div class="kpi-label">Average order</div><div class="kpi-value">${money(d.kpis.avg_order)}</div><div class="kpi-note">revenue ÷ orders</div></div>
      <div class="card"><div class="kpi-label">Customers</div><div class="kpi-value">${num(d.kpis.customers)}</div><div class="kpi-note">on file</div></div>
    </div>
    <div class="card" style="margin-bottom:16px"><div class="card-head"><h2>Orders by status</h2></div>${statusLine}</div>
    <div class="grid two">
      <div class="card"><div class="card-head"><h2>Sales by category</h2><span class="hint">revenue</span></div>${bars(d.by_category, money)}</div>
      <div>
        <div class="card" style="margin-bottom:16px"><div class="card-head"><h2>Best-selling products</h2><span class="hint">units sold</span></div>${bars(d.top_products, num)}</div>
        <div class="card"><div class="card-head"><h2>Top customers</h2><span class="hint">total spend</span></div>${bars(d.top_customers, money)}</div>
      </div>
    </div>`;
}

/* ------------------------------------------------------------------ new order */

async function renderNewOrder() {
  const [products, customers] = await Promise.all([api("/api/products"), api("/api/customers")]);
  const cart = new Map(); // product_id -> quantity
  let category = "all";

  view.innerHTML = `
    ${pageHead("New order", "Pick a customer and an employee, then tap items to add them.")}
    <div class="pos">
      <div>
        <div class="toolbar">
          <input type="search" id="menu-search" placeholder="Search the menu…">
        </div>
        <div class="chips" id="cat-chips" style="margin-bottom:14px"></div>
        <div class="menu-grid" id="menu-grid"></div>
      </div>
      <div class="card cart">
        <h2>Order</h2>
        <div class="field"><label for="pos-customer">Customer ID</label>
          <input id="pos-customer" type="number" min="1" list="customer-list" placeholder="Type an ID or pick a name">
          <datalist id="customer-list">
            ${customers.map((c) => `<option value="${c.customer_id}">${esc(fullName(c))}</option>`).join("")}
          </datalist>
          <span class="muted" id="pos-customer-name"></span></div>
        <div class="field"><label for="pos-employee">Taken by</label>
          <select id="pos-employee"><option value="">Choose an employee…</option>${employeeOptions()}</select></div>
        <div id="cart-lines"></div>
        <div class="cart-total"><span>Total</span><span id="cart-total">$0.00</span></div>
        <div id="order-error"></div>
        <button class="btn primary" id="place-order" style="width:100%">Place order</button>
      </div>
    </div>`;

  const chips = document.getElementById("cat-chips");
  const cats = [...new Set(products.map((p) => p.category_name))];
  chips.innerHTML = ["all", ...cats]
    .map((c) => `<button class="chip ${c === "all" ? "active" : ""}" data-cat="${esc(c)}">${c === "all" ? "All" : esc(c)}</button>`)
    .join("");
  chips.addEventListener("click", (e) => {
    const b = e.target.closest("[data-cat]");
    if (!b) return;
    category = b.dataset.cat;
    chips.querySelectorAll(".chip").forEach((x) => x.classList.toggle("active", x === b));
    drawMenu();
  });
  document.getElementById("menu-search").addEventListener("input", drawMenu);
  // Show the matching name as a convenience only. An unknown ID is still sent,
  // so the database's foreign key check is what rejects it.
  document.getElementById("pos-customer").addEventListener("input", (e) => {
    const c = customers.find((x) => x.customer_id === Number(e.target.value));
    document.getElementById("pos-customer-name").textContent = e.target.value ? (c ? fullName(c) : "No customer with this ID") : "";
  });

  function drawMenu() {
    const q = document.getElementById("menu-search").value.toLowerCase();
    const list = products.filter(
      (p) => (category === "all" || p.category_name === category) && (!q || p.product_name.toLowerCase().includes(q))
    );
    document.getElementById("menu-grid").innerHTML =
      list
        .map(
          (p) => `<button class="menu-item" data-pid="${p.product_id}">
            <span class="name">${esc(p.product_name)}</span>
            <span class="desc">${esc(p.description || "")}</span>
            <span class="price">${money(p.current_price)}</span></button>`
        )
        .join("") || `<div class="empty">No items match.</div>`;
  }

  function drawCart() {
    const lines = [...cart.entries()];
    let total = 0;
    document.getElementById("cart-lines").innerHTML =
      lines
        .map(([pid, qty]) => {
          const p = products.find((x) => x.product_id === pid);
          total += p.current_price * qty;
          return `<div class="cart-line">
            <span>${esc(p.product_name)}<br><span class="muted">${money(p.current_price)} each</span></span>
            <span class="qty"><button data-dec="${pid}" aria-label="Remove one">−</button><span>${qty}</span><button data-inc="${pid}" aria-label="Add one">+</button></span>
            <strong>${money(p.current_price * qty)}</strong></div>`;
        })
        .join("") || `<div class="empty">No items yet.</div>`;
    document.getElementById("cart-total").textContent = money(total);
  }

  document.getElementById("menu-grid").addEventListener("click", (e) => {
    const b = e.target.closest("[data-pid]");
    if (!b) return;
    const pid = Number(b.dataset.pid);
    cart.set(pid, (cart.get(pid) || 0) + 1);
    drawCart();
  });
  document.getElementById("cart-lines").addEventListener("click", (e) => {
    const inc = e.target.closest("[data-inc]");
    const dec = e.target.closest("[data-dec]");
    if (inc) cart.set(Number(inc.dataset.inc), cart.get(Number(inc.dataset.inc)) + 1);
    if (dec) {
      const pid = Number(dec.dataset.dec);
      const q = cart.get(pid) - 1;
      q > 0 ? cart.set(pid, q) : cart.delete(pid);
    }
    drawCart();
  });

  document.getElementById("place-order").addEventListener("click", async (e) => {
    const customer_id = document.getElementById("pos-customer").value;
    const employee_id = document.getElementById("pos-employee").value;
    const errorBox = document.getElementById("order-error");
    errorBox.innerHTML = "";
    if (!customer_id) return toast("Enter a customer ID first.", true);
    if (!employee_id) return toast("Choose who is taking the order.", true);
    if (!cart.size) return toast("Add at least one item.", true);
    e.target.disabled = true;
    try {
      const order = await api("/api/orders", {
        method: "POST",
        body: { customer_id, employee_id, items: [...cart].map(([product_id, quantity]) => ({ product_id, quantity })) },
      });
      toast(`Order #${order.order_id} placed — ${money(order.order_total)}`);
      cart.clear();
      drawCart();
    } catch (err) {
      // Keep the database's error on screen instead of crashing or hiding it.
      errorBox.innerHTML = `<div class="error-box" style="margin-bottom:12px">
        <strong>${esc(err.hint || "The order was not saved.")}</strong>
        ${err.dbError ? `<div style="margin-top:6px"><code>${esc(err.dbError)}</code></div>` : ""}</div>`;
    } finally {
      e.target.disabled = false;
    }
  });

  drawMenu();
  drawCart();
}

/* ------------------------------------------------------------------ orders */

async function renderOrders(state = { status: "", q: "" }) {
  view.innerHTML = `
    ${pageHead("Orders", "Click an order to see its items, change its status, or reassign it.", `<a class="btn primary" href="#/new-order">New order</a>`)}
    <div class="toolbar">
      <div class="chips" id="status-chips">
        ${["", ...META.statuses].map((s) => `<button class="chip ${s === state.status ? "active" : ""}" data-status="${s}">${s || "All"}</button>`).join("")}
      </div>
      <input type="search" id="order-search" placeholder="Search customer or order #" value="${esc(state.q)}">
    </div>
    <div class="card flush" id="orders-table"><div class="loading" style="padding:20px">Loading…</div></div>`;

  async function load() {
    const params = new URLSearchParams();
    if (state.status) params.set("status", state.status);
    if (state.q) params.set("q", state.q);
    const rows = await api("/api/orders?" + params);
    document.getElementById("orders-table").innerHTML = table(
      [
        { label: "Order", html: (r) => `<strong>#${r.order_id}</strong>` },
        { label: "Placed", value: (r) => fmtDate(r.order_datetime) },
        { label: "Customer", key: "customer_name" },
        { label: "Employee", key: "employee_name" },
        { label: "Items", key: "item_count", num: true },
        { label: "Total", value: (r) => money(r.order_total), num: true },
        { label: "Status", html: (r) => badge(r.order_status) },
      ],
      rows,
      { onRowClass: "clickable", empty: "No orders match." }
    );
    document.querySelectorAll("#orders-table tbody tr").forEach((tr) =>
      tr.addEventListener("click", () => openOrder(rows[tr.dataset.index].order_id, load))
    );
  }

  document.getElementById("status-chips").addEventListener("click", (e) => {
    const b = e.target.closest("[data-status]");
    if (!b) return;
    state.status = b.dataset.status;
    document.querySelectorAll("#status-chips .chip").forEach((x) => x.classList.toggle("active", x === b));
    load().catch((err) => toast(err.message, true));
  });
  let t;
  document.getElementById("order-search").addEventListener("input", (e) => {
    clearTimeout(t);
    t = setTimeout(() => {
      state.q = e.target.value.trim();
      load().catch((err) => toast(err.message, true));
    }, 250);
  });
  await load();
}

async function openOrder(orderId, onChange) {
  const o = await api(`/api/orders/${orderId}`);
  openModal(
    `Order #${o.order_id}`,
    `<dl class="detail-grid">
       <div><dt>Placed</dt><dd>${fmtDate(o.order_datetime)}</dd></div>
       <div><dt>Customer</dt><dd>${esc(o.customer_name)}</dd></div>
       <div><dt>Total</dt><dd>${money(o.order_total)}</dd></div>
       <div><dt>Status</dt><dd>${badge(o.order_status)}</dd></div>
     </dl>
     <div class="card flush" style="margin-bottom:16px">
       ${table(
         [
           { label: "Product", key: "product_name" },
           { label: "Qty", key: "quantity", num: true },
           { label: "Unit price", value: (r) => money(r.unit_price), num: true },
           { label: "Line total", value: (r) => money(r.line_total), num: true },
         ],
         o.items,
         { empty: "This order has no items." }
       )}
     </div>
     <div class="field-row">
       <div class="field"><label for="o-status">Status</label>
         <select id="o-status">${META.statuses.map((s) => `<option ${s === o.order_status ? "selected" : ""}>${s}</option>`).join("")}</select></div>
       <div class="field"><label for="o-employee">Handled by</label>
         <select id="o-employee">${employeeOptions(o.employee_id)}</select></div>
     </div>`,
    `<button type="button" class="btn danger" id="o-delete">Delete order</button><span class="spacer"></span>
     <button type="button" class="btn" data-close>Close</button>
     <button type="button" class="btn primary" id="o-save">Save changes</button>`
  );

  document.getElementById("o-save").onclick = async () => {
    try {
      await api(`/api/orders/${orderId}`, {
        method: "PATCH",
        body: { order_status: document.getElementById("o-status").value, employee_id: document.getElementById("o-employee").value },
      });
      modal.close();
      toast(`Order #${orderId} updated`);
      onChange && onChange();
    } catch (err) {
      toast(err.message, true);
    }
  };
  document.getElementById("o-delete").onclick = async () => {
    if (!confirm(`Delete order #${orderId} and its ${o.items.length} item(s)? This cannot be undone.`)) return;
    try {
      await api(`/api/orders/${orderId}`, { method: "DELETE" });
      modal.close();
      toast(`Order #${orderId} deleted`);
      onChange && onChange();
    } catch (err) {
      toast(err.message, true);
    }
  };
}

/* ------------------------------------------------------------------ customers */

async function renderCustomers() {
  view.innerHTML = `
    ${pageHead("Customers", "Search by name or phone. Click a customer for their order history.", `<button class="btn primary" id="add-customer">Add customer</button>`)}
    <div class="toolbar"><input type="search" id="cust-search" placeholder="Search name or phone…"></div>
    <div class="card flush" id="cust-table"><div class="loading" style="padding:20px">Loading…</div></div>`;

  let q = "";
  async function load() {
    const rows = await api("/api/customers" + (q ? `?q=${encodeURIComponent(q)}` : ""));
    document.getElementById("cust-table").innerHTML = table(
      [
        { label: "ID", key: "customer_id" },
        { label: "Name", value: fullName },
        { label: "Phone numbers", value: (r) => r.phones || "—", wrap: true },
        { label: "Orders", key: "order_count", num: true },
        { label: "Total spend", value: (r) => money(r.total_spend), num: true },
        { label: "Last order", value: (r) => (r.last_order ? fmtDate(r.last_order) : "Never") },
      ],
      rows,
      { onRowClass: "clickable", empty: "No customers match." }
    );
    document.querySelectorAll("#cust-table tbody tr").forEach((tr) =>
      tr.addEventListener("click", () => openCustomer(rows[tr.dataset.index].customer_id, load))
    );
  }
  let t;
  document.getElementById("cust-search").addEventListener("input", (e) => {
    clearTimeout(t);
    t = setTimeout(() => {
      q = e.target.value.trim();
      load().catch((err) => toast(err.message, true));
    }, 250);
  });
  document.getElementById("add-customer").onclick = () => customerForm(null, load);
  await load();
}

async function openCustomer(id, onChange) {
  const c = await api(`/api/customers/${id}`);
  const spend = c.orders.filter((o) => o.order_status !== "Cancelled").reduce((s, o) => s + o.order_total, 0);
  openModal(
    fullName(c),
    `<dl class="detail-grid">
       <div><dt>Customer ID</dt><dd>#${c.customer_id}</dd></div>
       <div><dt>Phone numbers</dt><dd>${c.phones.map(esc).join("<br>") || "—"}</dd></div>
       <div><dt>Orders</dt><dd>${c.orders.length}</dd></div>
       <div><dt>Total spend</dt><dd>${money(spend)}</dd></div>
     </dl>
     <h2>Order history</h2>
     <div class="card flush">
       ${table(
         [
           { label: "Order", html: (r) => `#${r.order_id}` },
           { label: "Placed", value: (r) => fmtDate(r.order_datetime) },
           { label: "Items", key: "item_count", num: true },
           { label: "Total", value: (r) => money(r.order_total), num: true },
           { label: "Status", html: (r) => badge(r.order_status) },
         ],
         c.orders,
         { onRowClass: "clickable", empty: "This customer has never ordered." }
       )}
     </div>`,
    `<button type="button" class="btn danger" id="c-delete">Delete</button><span class="spacer"></span>
     <button type="button" class="btn" data-close>Close</button>
     <button type="button" class="btn primary" id="c-edit">Edit</button>`
  );
  document.querySelectorAll("#modal-body tbody tr.clickable").forEach((tr) =>
    tr.addEventListener("click", () => openOrder(c.orders[tr.dataset.index].order_id, () => openCustomer(id, onChange)))
  );
  document.getElementById("c-edit").onclick = () => customerForm(c, onChange);
  document.getElementById("c-delete").onclick = async () => {
    if (!confirm(`Delete ${fullName(c)}?`)) return;
    try {
      await api(`/api/customers/${id}`, { method: "DELETE" });
      modal.close();
      toast("Customer deleted");
      onChange && onChange();
    } catch (err) {
      toast(err.message, true);
    }
  };
}

function customerForm(c, onChange) {
  openModal(
    c ? `Edit ${fullName(c)}` : "Add customer",
    `<div class="field-row">
       <div class="field"><label for="f-first">First name</label><input id="f-first" maxlength="20" value="${esc(c?.first_name)}" required></div>
       <div class="field"><label for="f-last">Last name</label><input id="f-last" maxlength="20" value="${esc(c?.last_name)}" required></div>
     </div>
     <div class="field"><label for="f-phones">Phone numbers (one per line)</label>
       <textarea id="f-phones" rows="3" placeholder="555-123-4567">${esc((c?.phones || []).join("\n"))}</textarea></div>`,
    `<button type="button" class="btn" data-close>Cancel</button><button type="button" class="btn primary" id="f-save">Save</button>`
  );
  document.getElementById("f-save").onclick = async () => {
    const payload = {
      first_name: document.getElementById("f-first").value,
      last_name: document.getElementById("f-last").value,
      phones: document.getElementById("f-phones").value.split("\n"),
    };
    try {
      const saved = await api(c ? `/api/customers/${c.customer_id}` : "/api/customers", { method: c ? "PUT" : "POST", body: payload });
      toast(c ? "Customer updated" : `Added ${fullName(saved)}`);
      onChange && onChange();
      openCustomer(saved.customer_id, onChange);
    } catch (err) {
      toast(err.message, true);
    }
  };
}

/* ------------------------------------------------------------------ menu */

async function renderMenu() {
  const products = await api("/api/products");
  let category = "";
  view.innerHTML = `
    ${pageHead("Menu", "Products and prices. Price changes apply to new orders only.", `<button class="btn primary" id="add-product">Add product</button>`)}
    <div class="toolbar">
      <select id="menu-cat"><option value="">All categories</option>${categoryOptions()}</select>
    </div>
    <div class="card flush" id="menu-table"></div>`;

  function draw() {
    const rows = products.filter((p) => !category || p.category_id === Number(category));
    document.getElementById("menu-table").innerHTML = table(
      [
        { label: "Product", html: (r) => `<strong>${esc(r.product_name)}</strong>` },
        { label: "Category", key: "category_name" },
        { label: "Description", value: (r) => r.description || "—", wrap: true },
        { label: "Price", value: (r) => money(r.current_price), num: true },
        { label: "Units sold", key: "units_sold", num: true },
      ],
      rows,
      { onRowClass: "clickable" }
    );
    document.querySelectorAll("#menu-table tbody tr").forEach((tr) =>
      tr.addEventListener("click", () => productForm(rows[tr.dataset.index]))
    );
  }
  document.getElementById("menu-cat").onchange = (e) => {
    category = e.target.value;
    draw();
  };
  document.getElementById("add-product").onclick = () => productForm(null);
  draw();
}

function productForm(p) {
  openModal(
    p ? `Edit ${p.product_name}` : "Add product",
    `<div class="field"><label for="p-name">Name</label><input id="p-name" maxlength="100" value="${esc(p?.product_name)}"></div>
     <div class="field-row">
       <div class="field"><label for="p-cat">Category</label><select id="p-cat">${categoryOptions(p?.category_id)}</select></div>
       <div class="field"><label for="p-price">Price ($)</label><input id="p-price" type="number" min="0" step="0.01" value="${p ? p.current_price.toFixed(2) : ""}"></div>
     </div>
     <div class="field"><label for="p-desc">Description</label><textarea id="p-desc" rows="2" maxlength="250">${esc(p?.description)}</textarea></div>`,
    `${p ? `<button type="button" class="btn danger" id="p-delete">Delete</button>` : ""}<span class="spacer"></span>
     <button type="button" class="btn" data-close>Cancel</button><button type="button" class="btn primary" id="p-save">Save</button>`
  );
  document.getElementById("p-save").onclick = async () => {
    const payload = {
      product_name: document.getElementById("p-name").value,
      category_id: document.getElementById("p-cat").value,
      current_price: document.getElementById("p-price").value,
      description: document.getElementById("p-desc").value,
    };
    try {
      await api(p ? `/api/products/${p.product_id}` : "/api/products", { method: p ? "PUT" : "POST", body: payload });
      modal.close();
      toast(p ? "Product updated" : "Product added");
      renderMenu();
    } catch (err) {
      toast(err.message, true);
    }
  };
  if (p)
    document.getElementById("p-delete").onclick = async () => {
      if (!confirm(`Delete ${p.product_name}?`)) return;
      try {
        await api(`/api/products/${p.product_id}`, { method: "DELETE" });
        modal.close();
        toast("Product deleted");
        renderMenu();
      } catch (err) {
        toast(err.message, true);
      }
    };
}

/* ------------------------------------------------------------------ employees */

async function renderEmployees() {
  const rows = await api("/api/employees");
  view.innerHTML = `
    ${pageHead("Employees", "Workload per employee, including those with no orders.")}
    <div class="card flush">
      ${table(
        [
          { label: "ID", key: "employee_id" },
          { label: "Name", value: fullName },
          { label: "Position", key: "job_position" },
          { label: "Orders handled", key: "orders_handled", num: true },
          { label: "Open now", key: "open_orders", num: true },
          { label: "Sales", value: (r) => money(r.sales), num: true },
        ],
        rows
      )}
    </div>`;
}

/* ------------------------------------------------------------------ reports */

async function renderReports() {
  const reports = await api("/api/reports");
  view.innerHTML = `
    ${pageHead("Reports", "The report queries from db/queries.sql, run live against the database.")}
    <div class="chips" id="report-chips" style="margin-bottom:16px">
      ${reports.map((r) => `<button class="chip" data-key="${r.key}" title="${esc(r.title)}">${r.key.toUpperCase()}</button>`).join("")}
    </div>
    <div class="card" id="report-out"><div class="muted">Choose a report above.</div></div>`;

  const chips = document.getElementById("report-chips");
  chips.addEventListener("click", (e) => {
    const b = e.target.closest("[data-key]");
    if (!b) return;
    chips.querySelectorAll(".chip").forEach((x) => x.classList.toggle("active", x === b));
    runReport(b.dataset.key);
  });
  chips.querySelector("[data-key]").click();
}

async function runReport(key, customerId = 26) {
  const out = document.getElementById("report-out");
  out.innerHTML = `<div class="loading">Running…</div>`;
  try {
    const r = await api(`/api/reports/${key}` + (key === "q1" ? `?customer_id=${encodeURIComponent(customerId)}` : ""));
    const cols = r.rows.length ? Object.keys(r.rows[0]) : [];
    const isMoney = (c) => /total|revenue|spend|price|sales/.test(c);
    out.innerHTML = `
      <div class="card-head"><h2>${key.toUpperCase()} · ${esc(r.title)}</h2><span class="hint">${esc(r.technique)} · ${r.rows.length} row(s)</span></div>
      ${key === "q1" ? `<div class="toolbar"><label for="q1-cust">Customer ID</label><input id="q1-cust" type="number" min="1" value="${esc(customerId)}" style="width:100px"><button class="btn sm" id="q1-run">Run</button></div>` : ""}
      <details><summary>Show SQL</summary><pre class="sql">${esc(r.sql)}</pre></details>
      <div class="card flush">${table(
        cols.map((c) => ({
          label: c,
          num: typeof r.rows[0][c] === "number" && !/_id$/.test(c),
          html: (row) =>
            c === "order_status" ? badge(row[c]) : esc(isMoney(c) && typeof row[c] === "number" ? money(row[c]) : row[c] ?? "NULL"),
        })),
        r.rows,
        { empty: "The query returned no rows." }
      )}</div>`;
    if (key === "q1") document.getElementById("q1-run").onclick = () => runReport("q1", document.getElementById("q1-cust").value);
  } catch (err) {
    out.innerHTML = `<div class="error-box">${esc(err.message)}</div>`;
  }
}

/* ------------------------------------------------------------------ router */

const ROUTES = {
  dashboard: renderDashboard,
  "new-order": renderNewOrder,
  orders: () => renderOrders(),
  customers: renderCustomers,
  menu: renderMenu,
  employees: renderEmployees,
  reports: renderReports,
};

async function route() {
  const name = location.hash.replace(/^#\//, "") || "dashboard";
  const render = ROUTES[name] || renderDashboard;
  document.querySelectorAll("#nav a").forEach((a) => a.classList.toggle("active", a.dataset.route === name));
  if (modal.open) modal.close();
  view.innerHTML = `<div class="loading">Loading…</div>`;
  try {
    if (!META) META = await api("/api/meta");
    await render();
  } catch (err) {
    META = null;
    showError(err);
  }
  view.focus();
}

window.addEventListener("hashchange", route);
route();

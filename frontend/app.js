const state = {
  suggestions: [],
  selectedIndex: null,
  selectedText: "",
  originalPrompt: "",
  generationSession: "",
};

const customerTab = document.getElementById("customerTab");
const adminTab = document.getElementById("adminTab");
const customerView = document.getElementById("customerView");
const adminView = document.getElementById("adminView");

customerTab.onclick = () => switchRole("customer");
adminTab.onclick = () => switchRole("admin");

function switchRole(role) {
  const isCustomer = role === "customer";
  customerTab.classList.toggle("active", isCustomer);
  adminTab.classList.toggle("active", !isCustomer);
  customerView.classList.toggle("active", isCustomer);
  adminView.classList.toggle("active", !isCustomer);
}

function showResult(elId, msg, isError = false) {
  const el = document.getElementById(elId);
  el.textContent = msg;
  el.classList.toggle("error-text", isError);
}

function escapeHtml(input) {
  return input
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

document.getElementById("generateBtn").onclick = async () => {
  const customer_name = document.getElementById("customerName").value.trim();
  const prompt = document.getElementById("generationPrompt").value.trim();
  if (!customer_name || !prompt) {
    showResult("orderResult", "Please enter customer name and prompt.", true);
    return;
  }

  const res = await fetch("/postcards/generate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ customer_name, prompt }),
  });

  if (!res.ok) {
    showResult("orderResult", `Generation failed: ${await res.text()}`, true);
    return;
  }

  const data = await res.json();
  state.suggestions = data.suggestions || [];
  state.originalPrompt = data.prompt;
  state.generationSession = data.generation_session || "";
  state.selectedIndex = null;
  state.selectedText = "";

  const container = document.getElementById("suggestions");
  container.innerHTML = "";
  state.suggestions.forEach((txt, idx) => {
    const card = document.createElement("div");
    card.className = "card";
    card.innerHTML = `<p>${escapeHtml(txt)}</p><button>Select</button>`;
    card.querySelector("button").onclick = () => {
      state.selectedIndex = idx;
      state.selectedText = txt;
      document.querySelectorAll(".card").forEach((c, cidx) => c.classList.toggle("selected", cidx === idx));
      showResult("orderResult", `Selected suggestion ${idx + 1}. You can refine it or place the order.`);
    };
    container.appendChild(card);
  });

  showResult("orderResult", "Generated 3 postcard options.", false);
};

document.getElementById("refineBtn").onclick = async () => {
  if (state.selectedIndex === null) {
    showResult("orderResult", "Select a postcard first.", true);
    return;
  }

  const edit_prompt = document.getElementById("editPrompt").value.trim();
  if (!edit_prompt) {
    showResult("orderResult", "Add an edit prompt.", true);
    return;
  }
  if (!state.generationSession) {
    showResult("orderResult", "Generate postcards first.", true);
    return;
  }

  const res = await fetch("/postcards/refine", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      generation_session: state.generationSession,
      selected_text: state.selectedText,
      edit_prompt,
    }),
  });

  if (!res.ok) {
    showResult("orderResult", `Refine failed: ${await res.text()}`, true);
    return;
  }

  const data = await res.json();
  state.selectedText = data.refined_text;
  showResult("orderResult", `Refined postcard:\n${data.refined_text}`, false);
};

document.getElementById("placeOrderBtn").onclick = async () => {
  const customer_name = document.getElementById("customerName").value.trim();
  if (!customer_name || !state.selectedText || !state.originalPrompt) {
    showResult("orderResult", "Need customer name + selected postcard before placing order.", true);
    return;
  }
  if (!state.generationSession) {
    showResult("orderResult", "Generate postcards first so logs can be attached to the order.", true);
    return;
  }

  const res = await fetch("/orders", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      customer_name,
      original_prompt: state.originalPrompt,
      selected_postcard: state.selectedText,
      generation_session: state.generationSession,
    }),
  });

  if (!res.ok) {
    showResult("orderResult", `Place order failed: ${await res.text()}`, true);
    return;
  }

  const data = await res.json();
  document.getElementById("ticketOrderCode").value = data.order_code;
  document.getElementById("ticketCustomerName").value = data.customer_name;
  showResult(
    "orderResult",
    `Order placed.\nOrder Code: ${data.order_code}\nStatus: ${data.status}\nCreated: ${data.created_at}`,
    false
  );
};

document.getElementById("submitTicketBtn").onclick = async () => {
  const customer_name = document.getElementById("ticketCustomerName").value.trim();
  const order_code = document.getElementById("ticketOrderCode").value.trim();
  const message = document.getElementById("ticketMessage").value.trim();
  const receiptFile = document.getElementById("receiptFile").files[0];

  if (!customer_name || !order_code || !message) {
    showResult("ticketResult", "Provide customer name, order code, and ticket message.", true);
    return;
  }

  let receipt_b64 = null;
  let receipt_filename = null;
  if (receiptFile) {
    receipt_filename = receiptFile.name;
    const bytes = await receiptFile.arrayBuffer();
    let binary = "";
    const view = new Uint8Array(bytes);
    for (let i = 0; i < view.length; i += 1) binary += String.fromCharCode(view[i]);
    receipt_b64 = btoa(binary);
  }

  const res = await fetch("/support-ticket", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ customer_name, order_code, message, receipt_filename, receipt_b64 }),
  });
  if (!res.ok) {
    showResult("ticketResult", `Ticket submit failed: ${await res.text()}`, true);
    return;
  }

  const data = await res.json();
  showResult(
    "ticketResult",
    `Ticket submitted: ${data.ticket_code}\nCategory: ${data.category}\nUrgency: ${data.urgency}\nQueue: ${data.route_queue}\nNext: ${data.next_action}`,
    false
  );
};

function renderOrders(rows) {
  if (!rows.length) {
    document.getElementById("ordersTable").innerHTML = "<p class='hint'>No orders yet.</p>";
    return;
  }

  const html = [
    "<table><thead><tr><th>Order</th><th>Customer</th><th>Status</th><th>Postcard</th><th>Created</th><th>Logs</th></tr></thead><tbody>",
    ...rows.map(
      (r) =>
        `<tr><td>${r.order_code}</td><td>${escapeHtml(r.customer_name)}</td><td>${r.status}</td><td>${escapeHtml(r.selected_postcard)}</td><td>${r.created_at}</td><td><button data-order='${r.order_code}'>View Gen Logs</button></td></tr>`
    ),
    "</tbody></table>",
  ].join("");
  document.getElementById("ordersTable").innerHTML = html;
  document.querySelectorAll("#ordersTable button[data-order]").forEach((btn) => {
    btn.onclick = () => loadGenerationLogs(btn.getAttribute("data-order"));
  });
}

function renderTickets(rows) {
  if (!rows.length) {
    document.getElementById("ticketsTable").innerHTML = "<p class='hint'>No tickets yet.</p>";
    return;
  }

  const head = "<table><thead><tr><th>Ticket</th><th>Order</th><th>Category</th><th>Urgency</th><th>Queue</th><th>Next</th><th>Logs</th></tr></thead><tbody>";
  const body = rows
    .map(
      (r) =>
        `<tr>
          <td>${r.ticket_code}</td>
          <td>${r.order_code}</td>
          <td>${r.category}</td>
          <td>${r.urgency}</td>
          <td>${r.route_queue}</td>
          <td>${r.next_action}</td>
          <td><button data-ticket='${r.ticket_code}'>View Logs</button></td>
        </tr>`
    )
    .join("");
  document.getElementById("ticketsTable").innerHTML = `${head}${body}</tbody></table>`;

  document.querySelectorAll("#ticketsTable button[data-ticket]").forEach((btn) => {
    btn.onclick = () => loadLogs(btn.getAttribute("data-ticket"));
  });
}

async function loadLogs(ticketCode) {
  const res = await fetch(`/admin/tickets/${ticketCode}/logs`);
  if (!res.ok) {
    document.getElementById("ticketLogs").textContent = `Log load failed: ${await res.text()}`;
    return;
  }
  const logs = await res.json();
  if (!logs.length) {
    document.getElementById("ticketLogs").textContent = `No logs for ${ticketCode}`;
    return;
  }

  const text = logs
    .map((l) => `[${l.created_at}] ${l.step_name}\n${l.detail_json}`)
    .join("\n\n");
  document.getElementById("ticketLogs").textContent = text;
}

async function loadGenerationLogs(orderCode) {
  const res = await fetch(`/admin/orders/${orderCode}/generation-logs`);
  if (!res.ok) {
    document.getElementById("generationLogs").textContent = `Generation log load failed: ${await res.text()}`;
    return;
  }
  const logs = await res.json();
  if (!logs.length) {
    document.getElementById("generationLogs").textContent = `No generation logs for ${orderCode}`;
    return;
  }
  const text = logs
    .map((l) => `[${l.created_at}] ${l.step_name}\n${l.detail_json}`)
    .join("\n\n");
  document.getElementById("generationLogs").textContent = text;
}

document.getElementById("refreshOrdersBtn").onclick = async () => {
  const res = await fetch("/admin/orders");
  if (!res.ok) return;
  renderOrders(await res.json());
};

document.getElementById("refreshTicketsBtn").onclick = async () => {
  const res = await fetch("/admin/tickets");
  if (!res.ok) return;
  renderTickets(await res.json());
};

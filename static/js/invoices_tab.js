/* invoices_tab.js — Invoice creator using saved products */

let allInvoices = [];
let allProductsForInvoice = [];
let invoiceProductRows = []; // { product_id, qty, unit, amount }

async function loadInvoices() {
    try {
        allInvoices = await api("/invoices");
        renderInvoices();
    } catch (err) {
        console.error("Failed to load invoices:", err);
        $("#invoices-list").innerHTML = '<div class="empty-state">Error loading invoices.</div>';
    }
}

function renderInvoices() {
    const q = ($("#invoices-filter")?.value || "").toLowerCase();
    let list = allInvoices;
    if (q) {
        list = allInvoices.filter((inv) => {
            const hay = `${inv.invoice_number} ${inv.customer_name || ""} ${inv.status || ""}`.toLowerCase();
            return hay.includes(q);
        });
    }
    const container = $("#invoices-list");
    const empty = $("#invoices-empty");
    if (!list.length) {
        container.innerHTML = "";
        empty?.classList.remove("hidden");
        return;
    }
    empty?.classList.add("hidden");
    container.innerHTML = `
    <div class="table-wrap">
    <table class="inventory-table"><thead><tr>
        <th>Invoice #</th>
        <th>Customer</th>
        <th>Date</th>
        <th>Status</th>
        <th style="text-align:right;">Total</th>
        <th></th>
    </tr></thead><tbody>
    ${list.map((inv) => {
        const statusBadge = inv.status === 'paid' ? '<span class="badge badge-success">Paid</span>' :
            inv.status === 'sent' ? '<span class="badge badge-info">Sent</span>' :
            '<span class="badge badge-ghost">Draft</span>';
        return `
        <tr>
            <td><strong>${inv.invoice_number || `#${inv.invoice_id}`}</strong></td>
            <td>${inv.customer_name || '—'}</td>
            <td>${inv.created_at ? new Date(inv.created_at).toLocaleDateString() : '—'}</td>
            <td>${statusBadge}</td>
            <td style="text-align:right; font-weight:600;">₱${fmtMoney(inv.total)}</td>
            <td>
                <button class="btn btn-secondary" onclick="viewInvoice(${inv.invoice_id})">View</button>
                <button class="btn btn-secondary" onclick="printInvoice(${inv.invoice_id})">Print</button>
                <button class="btn btn-danger" onclick="deleteInvoice(${inv.invoice_id})">Delete</button>
            </td>
        </tr>`;
    }).join("")}
    </tbody></table>
    </div>`;
}

function fmtMoney(n) {
    if (n == null) return "—";
    return Number(n).toLocaleString("en-PH", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

async function openInvoiceModal() {
    invoiceProductRows = [];
    const today = new Date().toISOString().split("T")[0];
    const rand = Math.floor(1000 + Math.random() * 9000);
    $("#inv-number").value = `INV-${today.replace(/-/g, "")}-${rand}`;
    $("#inv-customer").value = "";
    $("#inv-email").value = "";
    $("#inv-address").value = "";
    $("#inv-due").value = "";
    $("#inv-subtotal").value = "0";
    $("#inv-markup").value = "0";
    $("#inv-total").value = "0";
    $("#inv-notes").value = "";
    await loadProductOptionsForInvoice();
    renderInvoiceProductRows();
    openModal("invoice-modal");
}

async function loadProductOptionsForInvoice() {
    try {
        allProductsForInvoice = await api("/products");
    } catch (err) {
        console.error("Failed to load products for invoice:", err);
    }
}

function addInvoiceProductRow() {
    invoiceProductRows.push({ product_id: "", qty: 1, unit: 0, amount: 0 });
    renderInvoiceProductRows();
}

function removeInvoiceProductRow(idx) {
    invoiceProductRows.splice(idx, 1);
    renderInvoiceProductRows();
    updateInvoiceTotals();
}

function renderInvoiceProductRows() {
    const container = $("#inv-items-list");
    if (!container) return;
    if (!invoiceProductRows.length) {
        container.innerHTML = '<p class="hint">No items yet. Click "+ Add Product" to begin.</p>';
        return;
    }
    const prodOpts =
        '<option value="">Select product…</option>' +
        allProductsForInvoice.map((p) => {
            const priceLabel = p.actual_cost ? `₱${fmtMoney(p.actual_cost)}` : `computed ₱${fmtMoney(p.computed_cost)}`;
            return `<option value="${p.product_id}">${p.name} (${priceLabel})</option>`;
        }).join("");

    container.innerHTML = invoiceProductRows.map((row, idx) => {
        const prod = allProductsForInvoice.find((p) => p.product_id === parseInt(row.product_id || "0", 10));
        const selected = row.product_id ? `value="${row.product_id}" selected` : 'value="" selected';
        return `
        <div class="form-grid" style="margin-bottom:0.75rem; align-items:end;">
            <label class="form-field">
                <span class="label-text">Product</span>
                <select class="inv-product-select" data-idx="${idx}">${prodOpts.replace('value="' + row.product_id + '"', 'value="' + row.product_id + '" selected')}</select>
            </label>
            <label class="form-field" style="max-width:80px;">
                <span class="label-text">Qty</span>
                <input class="inv-product-qty" data-idx="${idx}" type="number" min="1" value="${row.qty}">
            </label>
            <label class="form-field" style="max-width:120px;">
                <span class="label-text">Unit ₱</span>
                <input class="inv-product-unit" data-idx="${idx}" type="number" step="0.01" value="${row.unit}" readonly tabindex="-1" style="background:#f8fafc;">
            </label>
            <label class="form-field" style="max-width:130px;">
                <span class="label-text">Amount ₱</span>
                <input class="inv-product-amount" data-idx="${idx}" type="number" step="0.01" value="${row.amount}" readonly tabindex="-1" style="background:#f8fafc;">
            </label>
            <button type="button" class="btn btn-danger" onclick="removeInvoiceProductRow(${idx})" style="height:40px;">×</button>
        </div>`;
    }).join("");

    container.querySelectorAll(".inv-product-select").forEach((sel) => {
        sel.addEventListener("change", (e) => {
            const idx = parseInt(e.target.dataset.idx, 10);
            const pid = parseInt(e.target.value || "0", 10);
            const prod = allProductsForInvoice.find((p) => p.product_id === pid);
            invoiceProductRows[idx].product_id = pid || "";
            if (prod) {
                invoiceProductRows[idx].unit = prod.actual_cost > 0 ? prod.actual_cost : prod.computed_cost;
            } else {
                invoiceProductRows[idx].unit = 0;
            }
            updateInvoiceTotals();
        });
    });
    container.querySelectorAll(".inv-product-qty").forEach((inp) => {
        inp.addEventListener("input", (e) => {
            const idx = parseInt(e.target.dataset.idx, 10);
            invoiceProductRows[idx].qty = parseInt(e.target.value || "1", 10);
            updateInvoiceTotals();
        });
    });
}

function updateInvoiceTotals() {
    let subtotal = 0;
    invoiceProductRows.forEach((row) => {
        row.amount = (row.unit || 0) * (row.qty || 1);
        subtotal += row.amount;
    });
    const markupPct = parseFloat($("#inv-markup")?.value || "0");
    const markupAmount = subtotal * (markupPct / 100);
    const total = subtotal + markupAmount;
    $("#inv-subtotal").value = subtotal.toFixed(2);
    $("#inv-total").value = total.toFixed(2);
    renderInvoiceProductRows();
}

$("#inv-markup")?.addEventListener("input", updateInvoiceTotals);
$("#inv-add-item-btn")?.addEventListener("click", addInvoiceProductRow);
$("#create-invoice-btn")?.addEventListener("click", openInvoiceModal);

$("#save-invoice-btn")?.addEventListener("click", async () => {
    const customer = $("#inv-customer")?.value.trim();
    if (!customer) {
        showToast("Customer name is required.", "error");
        return;
    }
    if (!invoiceProductRows.length) {
        showToast("Add at least one product.", "error");
        return;
    }
    const subtotal = parseFloat($("#inv-subtotal")?.value || "0");
    const markupPct = parseFloat($("#inv-markup")?.value || "0");
    const total = parseFloat($("#inv-total")?.value || "0");

    // Build items with description containing materials summary for print view
    const items = await Promise.all(invoiceProductRows.map(async (row) => {
        const prod = allProductsForInvoice.find((p) => p.product_id === parseInt(row.product_id || "0", 10));
        let desc = prod?.name || "Product";
        // Fetch materials if available to include in description
        if (prod) {
            try {
                const detail = await api(`/products/${prod.product_id}`);
                const mats = detail.materials || [];
                if (mats.length) {
                    const matSummary = mats.map((m) => `${m.color_name || m.spool_id} ${m.grams_used}g`).join(", ");
                    desc = `${prod.name} — ${matSummary} (${prod.total_print_hours || 0}h print)`;
                } else {
                    desc = `${prod.name} (${prod.total_print_hours || 0}h print)`;
                }
            } catch (e) {
                desc = prod.name;
            }
        }
        return {
            spool_id: null,
            description: desc,
            quantity: row.qty || 1,
            unit: row.unit || 0,
            amount: row.amount || 0,
        };
    }));

    const payload = {
        invoice: {
            invoice_number: $("#inv-number")?.value || "",
            customer_name: customer,
            customer_email: $("#inv-email")?.value || "",
            customer_address: $("#inv-address")?.value || "",
            due_date: $("#inv-due")?.value || "",
            subtotal,
            markup_pct: markupPct,
            markup_amount: total - subtotal,
            total,
            status: "draft",
            notes: $("#inv-notes")?.value || "",
        },
        items,
    };
    try {
        const res = await fetch("/api/invoices", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        });
        if (!res.ok) throw new Error((await res.json()).error || "Failed to save");
        showToast("Invoice saved!", "success");
        closeModal("invoice-modal");
        loadInvoices();
    } catch (err) {
        showToast(err.message, "error");
    }
});

async function viewInvoice(invoiceId) {
    try {
        const data = await api(`/invoices/${invoiceId}`);
        openInvoicePrint(data, false);
    } catch (err) {
        showToast(err.message, "error");
    }
}

async function printInvoice(invoiceId) {
    try {
        const data = await api(`/invoices/${invoiceId}`);
        openInvoicePrint(data, true);
    } catch (err) {
        showToast(err.message, "error");
    }
}

function openInvoicePrint(data, autoPrint) {
    const inv = data.invoice || data;
    const items = data.items || [];
    const body = $("#invoice-print-body");
    const title = $("#print-invoice-title");
    title.textContent = inv.invoice_number || `Invoice #${inv.invoice_id}`;
    const statusBadge = inv.status === 'paid' ? 'Paid' : inv.status === 'sent' ? 'Sent' : 'Draft';
    body.innerHTML = `
        <div style="border:1px solid #e2e8f0; border-radius:12px; padding:1.5rem; background:#fff;">
            <div style="display:flex; justify-content:space-between; align-items:flex-start; margin-bottom:1.5rem; flex-wrap:wrap; gap:1rem;">
                <div>
                    <h2 style="margin:0 0 0.25rem; font-size:1.5rem;">${inv.invoice_number || `Invoice #${inv.invoice_id}`}</h2>
                    <p style="margin:0; color:#64748b;">Status: <strong>${statusBadge}</strong></p>
                </div>
                <div style="text-align:right; color:#64748b; font-size:0.875rem;">
                    <p style="margin:0;">Created: ${inv.created_at ? new Date(inv.created_at).toLocaleDateString() : '—'}</p>
                    ${inv.due_date ? `<p style="margin:0;">Due: ${new Date(inv.due_date).toLocaleDateString()}</p>` : ''}
                </div>
            </div>
            <div style="margin-bottom:1.5rem;">
                <p style="margin:0 0 0.25rem; font-weight:600;">Bill To:</p>
                <p style="margin:0;">${inv.customer_name || '—'}</p>
                ${inv.customer_email ? `<p style="margin:0; color:#64748b;">${inv.customer_email}</p>` : ''}
                ${inv.customer_address ? `<p style="margin:0; color:#64748b;">${inv.customer_address}</p>` : ''}
            </div>
            <table style="width:100%; border-collapse:collapse; font-size:0.875rem; margin-bottom:1.5rem;">
                <thead>
                    <tr style="border-bottom:2px solid #e2e8f0; text-align:left;">
                        <th style="padding:0.5rem 0;">Description</th>
                        <th style="padding:0.5rem 0; text-align:center;">Qty</th>
                        <th style="padding:0.5rem 0; text-align:right;">Unit ₱</th>
                        <th style="padding:0.5rem 0; text-align:right;">Amount ₱</th>
                    </tr>
                </thead>
                <tbody>
                    ${items.map((it) => `
                    <tr style="border-bottom:1px solid #f1f5f9;">
                        <td style="padding:0.5rem 0;">${(it.description || '—').replace(/\n/g, '<br>')}</td>
                        <td style="padding:0.5rem 0; text-align:center;">${it.quantity || 1}</td>
                        <td style="padding:0.5rem 0; text-align:right;">${fmtMoney(it.unit)}</td>
                        <td style="padding:0.5rem 0; text-align:right; font-weight:600;">${fmtMoney(it.amount)}</td>
                    </tr>`).join('')}
                </tbody>
            </table>
            <div style="display:flex; justify-content:flex-end;">
                <div style="min-width:220px;">
                    <div style="display:flex; justify-content:space-between; padding:0.35rem 0; border-bottom:1px solid #f1f5f9;">
                        <span>Subtotal</span>
                        <span>₱${fmtMoney(inv.subtotal)}</span>
                    </div>
                    ${inv.markup_pct > 0 ? `
                    <div style="display:flex; justify-content:space-between; padding:0.35rem 0; border-bottom:1px solid #f1f5f9;">
                        <span>Markup (${inv.markup_pct}%)</span>
                        <span>₱${fmtMoney(inv.markup_amount)}</span>
                    </div>` : ''}
                    <div style="display:flex; justify-content:space-between; padding:0.5rem 0; font-size:1.1rem; font-weight:700;">
                        <span>Total</span>
                        <span>₱${fmtMoney(inv.total)}</span>
                    </div>
                </div>
            </div>
            ${inv.notes ? `<div style="margin-top:1rem; padding-top:1rem; border-top:1px solid #f1f5f9; color:#64748b; font-size:0.875rem;"><strong>Notes:</strong> ${inv.notes}</div>` : ''}
        </div>
    `;
    openModal("invoice-print-modal");
    if (autoPrint) setTimeout(() => window.print(), 300);
}

async function deleteInvoice(invoiceId) {
    if (!confirm("Delete this invoice?")) return;
    try {
        const res = await fetch(`/api/invoices/${invoiceId}`, { method: "DELETE" });
        if (!res.ok) throw new Error("Delete failed");
        showToast("Invoice deleted.", "success");
        loadInvoices();
    } catch (err) {
        showToast(err.message, "error");
    }
}

$("#invoices-filter")?.addEventListener("input", renderInvoices);
$("#invoice-print-btn")?.addEventListener("click", () => window.print());

window.loadInvoices = loadInvoices;
window.viewInvoice = viewInvoice;
window.printInvoice = printInvoice;
window.deleteInvoice = deleteInvoice;
window.openInvoiceModal = openInvoiceModal;
window.addInvoiceProductRow = addInvoiceProductRow;
window.removeInvoiceProductRow = removeInvoiceProductRow;

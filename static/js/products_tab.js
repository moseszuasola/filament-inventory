/* products_tab.js — Saved print-job products */

let allProducts = [];
let editSpools = [];
let editMaterials = []; // { spool_id, grams, hours, unitPrice, materialCost }
let editExtras = [];    // { description, cost }
let editPickerTargetIdx = null;

async function loadProducts() {
    try {
        allProducts = await api("/products");
        renderProducts();
    } catch (err) {
        console.error("Failed to load products:", err);
        $("#products-list").innerHTML = '<div class="empty-state">Error loading products.</div>';
    }
}

function renderProducts() {
    const q = ($("#products-filter")?.value || "").toLowerCase();
    let list = allProducts;
    if (q) {
        list = allProducts.filter((p) => {
            const hay = `${p.name || ""} ${p.description || ""}`.toLowerCase();
            return hay.includes(q);
        });
    }
    const container = $("#products-list");
    const empty = $("#products-empty");
    if (!list.length) {
        container.innerHTML = "";
        empty?.classList.remove("hidden");
        return;
    }
    empty?.classList.add("hidden");
    container.innerHTML = `
    <div class="table-wrap">
    <table class="inventory-table"><thead><tr>
        <th>Product</th>
        <th>Materials</th>
        <th>Hours</th>
        <th>Computed ₱</th>
        <th>Actual ₱</th>
        <th>Online ₱</th>
        <th></th>
    </tr></thead><tbody>
    ${list.map((p) => {
        const mats = p.materials_summary || (p.total_grams ? `${fmtMoney(p.total_grams)}g` : '—');
        return `
        <tr>
            <td><strong>${p.name}</strong><br><span class="hint">${p.description || ''}</span></td>
            <td>${mats}</td>
            <td>${p.total_print_hours || 0}h</td>
            <td>₱${fmtMoney(p.computed_cost)}</td>
            <td>
                <input type="number" step="0.01" value="${p.actual_cost || ''}"
                    data-pid="${p.product_id}"
                    class="product-actual-cost-input"
                    placeholder="Set price"
                    style="max-width:100px;"
                >
            </td>
            <td>${p.online_cost ? `₱${fmtMoney(p.online_cost)}` : '—'}</td>
            <td>
                <button class="btn btn-primary" onclick="createInvoiceFromProduct(${p.product_id})">Invoice</button>
                <button class="btn btn-secondary" onclick="editProduct(${p.product_id})">Edit</button>
                <button class="btn btn-secondary" onclick="viewProductMaterials(${p.product_id})">View</button>
                <button class="btn btn-danger" onclick="deleteProduct(${p.product_id})">Delete</button>
            </td>
        </tr>`;
    }).join("")}
    </tbody></table>
    </div>`;

    // Wire actual cost change handlers
    container.querySelectorAll(".product-actual-cost-input").forEach((inp) => {
        inp.addEventListener("change", async (e) => {
            const pid = parseInt(e.target.dataset.pid, 10);
            const val = parseFloat(e.target.value || "0");
            try {
                const res = await fetch(`/api/products/${pid}`, {
                    method: "PUT",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ product: { actual_cost: val } }),
                });
                if (!res.ok) throw new Error("Update failed");
                showToast("Actual cost updated.", "success");
                const prod = allProducts.find((p) => p.product_id === pid);
                if (prod) prod.actual_cost = val;
            } catch (err) {
                showToast(err.message, "error");
            }
        });
    });
}

// ── Edit Product with Cost Calculator ────────────────────────────

async function editProduct(productId) {
    console.log("[editProduct] called for", productId);
    try {
        editSpools = await api("/spools?status=active");
        console.log("[editProduct] loaded", editSpools.length, "spools");
    } catch (e) {
        console.warn("[editProduct] failed to load spools:", e);
        editSpools = [];
    }

    try {
        const data = await api(`/products/${productId}`);
        console.log("[editProduct] FULL API response:", JSON.stringify(data));
        const prod = data.product;
        const mats = data.materials || [];
        const extras = data.extras || [];
        console.log("[editProduct] mats.length:", mats.length, "extras.length:", extras.length);
        console.log("[editProduct] mats:", JSON.stringify(mats));
        console.log("[editProduct] extras:", JSON.stringify(extras));
        if (!prod) {
            showToast("Product not found.", "error");
            return;
        }
        // Fill simple fields
        $("#product-edit-id").value = prod.product_id;
        $("#product-edit-name").value = prod.name || "";
        $("#product-edit-desc").value = prod.description || "";
        $("#product-edit-filament-margin").value = prod.filament_margin || 2;
        $("#product-edit-elec-margin").value = prod.electricity_margin || 1.5;
        $("#product-edit-elec-rate").value = prod.electricity_rate || 15;
        $("#product-edit-packaging").value = prod.packaging_cost || 0;
        $("#product-edit-actual-cost").value = prod.actual_cost || "";
        $("#product-edit-platform-fee").value = prod.platform_fee_percent || 0;
        $("#product-edit-title").textContent = `Edit ${prod.name}`;

        // Build materials state
        editMaterials = mats.map((m) => ({
            spool_id: m.spool_id,
            grams: m.grams_used || 0,
            hours: m.print_hours || 0,
            unitPrice: 0,
            materialCost: 0,
        }));
        editExtras = extras.map((e) => ({
            description: e.description || "",
            cost: e.cost || 0,
        }));
        console.log("[editProduct] editMaterials:", editMaterials);
        console.log("[editProduct] editExtras:", editExtras);

        renderEditMaterials();
        renderEditExtras();
        computeEditCost();
        openModal("product-edit-modal");
        // Re-render after modal is visible to ensure DOM is ready
        setTimeout(() => {
            renderEditMaterials();
            renderEditExtras();
            computeEditCost();
        }, 50);
    } catch (err) {
        console.error("[editProduct] error:", err);
        showToast(err.message, "error");
    }
}

// ── Edit Materials ─────────────────────────────────────────────

function addEditMaterialRow() {
    editMaterials.push({ spool_id: "", grams: 0, hours: 0, unitPrice: 0, materialCost: 0 });
    renderEditMaterials();
}

function removeEditMaterialRow(idx) {
    editMaterials.splice(idx, 1);
    renderEditMaterials();
    computeEditCost();
}

function renderEditMaterials() {
    console.log("[renderEditMaterials] called. editMaterials.length:", editMaterials.length, "editMaterials:", JSON.stringify(editMaterials));
    const container = $("#product-edit-materials-list");
    console.log("[renderEditMaterials] container found:", !!container);
    if (!container) return;
    if (!editMaterials.length) {
        container.innerHTML = '<p class="hint">No materials yet. Click "+ Add Material" to begin.</p>';
        return;
    }
    container.innerHTML = editMaterials.map((m, idx) => {
        const spool = editSpools.find((s) => s.spool_id === m.spool_id);
        const spoolLabel = spool
            ? `${spool.brand} ${spool.color_name} ${spool.material}`
            : "No spool selected";
        const swatch = spool?.color_hex || "#94a3b8";
        return `
        <div class="form-grid" style="margin-bottom:0.75rem; align-items:end;" data-idx="${idx}">
            <label class="form-field" style="flex:1;">
                <span class="label-text">Spool</span>
                <div style="display:flex;align-items:center;gap:0.5rem;">
                    <span class="color-swatch" style="width:20px;height:20px;border-radius:50%;background:${swatch};border:1px solid #e2e8f0;"></span>
                    <span id="edit-spool-label-${idx}" style="font-size:0.875rem;flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${spoolLabel}</span>
                    <button type="button" class="btn btn-secondary" onclick="openEditSpoolPicker(${idx})" style="padding:4px 12px;font-size:0.8rem;">Choose Spool</button>
                </div>
            </label>
            <label class="form-field" style="max-width:110px;">
                <span class="label-text">Grams</span>
                <input id="edit-row-grams-${idx}" type="number" step="0.1" value="${m.grams || ''}" placeholder="g">
            </label>
            <label class="form-field" style="max-width:110px;">
                <span class="label-text">Hours</span>
                <input id="edit-row-hours-${idx}" type="number" step="0.1" value="${m.hours || ''}" placeholder="h">
            </label>
            <label class="form-field" style="max-width:130px;">
                <span class="label-text">Filament ₱</span>
                <input id="edit-row-fil-cost-${idx}" type="number" step="0.01" value="${m.materialCost.toFixed(2)}" readonly tabindex="-1" style="background:#f8fafc;">
            </label>
            <button type="button" class="btn btn-danger" onclick="removeEditMaterialRow(${idx})" style="height:40px;">×</button>
        </div>`;
    }).join("");

    editMaterials.forEach((m, idx) => {
        const gramsInp = $(`#edit-row-grams-${idx}`);
        const hoursInp = $(`#edit-row-hours-${idx}`);
        if (gramsInp) {
            gramsInp.addEventListener("input", () => {
                editMaterials[idx].grams = parseFloat(gramsInp.value || "0");
                computeEditCost();
            });
        }
        if (hoursInp) {
            hoursInp.addEventListener("input", () => {
                editMaterials[idx].hours = parseFloat(hoursInp.value || "0");
                computeEditCost();
            });
        }
    });
}

function openEditSpoolPicker(idx) {
    editPickerTargetIdx = idx;
    openSpoolPicker((sid) => {
        editMaterials[editPickerTargetIdx].spool_id = sid;
        const spool = editSpools.find((s) => s.spool_id === sid);
        const labelEl = $(`#edit-spool-label-${editPickerTargetIdx}`);
        const swatchEl = labelEl?.parentElement?.querySelector(".color-swatch");
        if (labelEl) {
            labelEl.textContent = spool
                ? `${spool.brand} ${spool.color_name} ${spool.material}`
                : "No spool selected";
        }
        if (swatchEl && spool) swatchEl.style.background = spool.color_hex || "#94a3b8";
        computeEditCost();
    });
}

// ── Edit Extras ──────────────────────────────────────────────────

function addEditExtraRow() {
    editExtras.push({ description: "", cost: 0 });
    renderEditExtras();
}

function removeEditExtraRow(idx) {
    editExtras.splice(idx, 1);
    renderEditExtras();
    computeEditCost();
}

function renderEditExtras() {
    const container = $("#product-edit-extras-list");
    if (!container) return;
    if (!editExtras.length) {
        container.innerHTML = '<p class="hint">No other materials yet. Click "+ Add Other Material" to begin.</p>';
        return;
    }
    container.innerHTML = editExtras.map((e, idx) => {
        return `
        <div class="form-grid" style="margin-bottom:0.75rem; align-items:end;">
            <label class="form-field">
                <span class="label-text">Description</span>
                <input id="edit-extra-desc-${idx}" type="text" value="${e.description || ''}" placeholder="e.g. Keychain, Paint, Box">
            </label>
            <label class="form-field" style="max-width:150px;">
                <span class="label-text">Cost (₱)</span>
                <input id="edit-extra-cost-${idx}" type="number" step="0.01" value="${e.cost || ''}">
            </label>
            <button type="button" class="btn btn-danger" onclick="removeEditExtraRow(${idx})" style="height:40px;">×</button>
        </div>`;
    }).join("");

    editExtras.forEach((e, idx) => {
        const descInp = $(`#edit-extra-desc-${idx}`);
        const costInp = $(`#edit-extra-cost-${idx}`);
        if (descInp) {
            descInp.addEventListener("input", () => {
                editExtras[idx].description = descInp.value;
            });
        }
        if (costInp) {
            costInp.addEventListener("input", () => {
                editExtras[idx].cost = parseFloat(costInp.value || "0");
                computeEditCost();
            });
        }
    });
}

// ── Edit Cost Computation ──────────────────────────────────────

function computeEditCost() {
    const filamentMargin = parseFloat($("#product-edit-filament-margin")?.value || "2");
    const elecMargin = parseFloat($("#product-edit-elec-margin")?.value || "1.5");
    const elecRate = parseFloat($("#product-edit-elec-rate")?.value || "15");
    const packaging = parseFloat($("#product-edit-packaging")?.value || "0");

    let totalFilamentCost = 0;
    let totalElecCost = 0;
    let totalGrams = 0;
    let totalHours = 0;

    editMaterials.forEach((m, idx) => {
        const spool = editSpools.find((s) => s.spool_id === m.spool_id);
        const price = spool?.purchase_price || 0;
        const net = spool?.initial_net_weight_g || 1000;
        const grams = m.grams || 0;
        const hours = m.hours || 0;
        const costPerGram = price > 0 ? price / net : 0;
        const baseFilament = costPerGram * grams;
        const filamentUsed = baseFilament * filamentMargin;
        const elecCost = (elecRate * hours) * elecMargin;

        m.unitPrice = costPerGram;
        m.materialCost = filamentUsed;
        m.elecCost = elecCost;

        totalFilamentCost += filamentUsed;
        totalElecCost += elecCost;
        totalGrams += grams;
        totalHours += hours;

        const filCostEl = $(`#edit-row-fil-cost-${idx}`);
        if (filCostEl) filCostEl.value = filamentUsed.toFixed(2);
    });

    const totalExtras = editExtras.reduce((sum, e) => sum + (e.cost || 0), 0);
    const rawMaterial = totalFilamentCost + totalElecCost + packaging + totalExtras;
    const computedCost = rawMaterial * 2;

    $("#product-edit-filament-total").textContent = `₱${fmtMoney(totalFilamentCost)}`;
    $("#product-edit-electricity-total").textContent = `₱${fmtMoney(totalElecCost)}`;
    $("#product-edit-packaging-display").textContent = `₱${fmtMoney(packaging)}`;
    $("#product-edit-extras-total").textContent = `₱${fmtMoney(totalExtras)}`;
    $("#product-edit-raw-total").textContent = `₱${fmtMoney(rawMaterial)}`;
    $("#product-edit-computed-total").textContent = `₱${fmtMoney(computedCost)}`;
    $("#product-edit-total-grams").textContent = `${fmtMoney(totalGrams)}g`;
    $("#product-edit-total-hours").textContent = `${fmtMoney(totalHours)}h`;

    // Online cost = actual cost + platform fee%
    const actualCostInput = parseFloat($("#product-edit-actual-cost")?.value || "0");
    const platformFee = parseFloat($("#product-edit-platform-fee")?.value || "0");
    const actualCost = isNaN(actualCostInput) || actualCostInput <= 0 ? computedCost : actualCostInput;
    const onlineCost = actualCost * (1 + platformFee / 100);
    $("#product-edit-online-cost").textContent = `₱${fmtMoney(onlineCost)}`;
}

// ── Save Product Edit ────────────────────────────────────────────

$("#save-product-edit-btn")?.addEventListener("click", async () => {
    const pid = parseInt($("#product-edit-id").value, 10);
    if (!pid) return;
    const name = $("#product-edit-name").value.trim();
    if (!name) {
        showToast("Product name is required.", "error");
        return;
    }
    const filamentMargin = parseFloat($("#product-edit-filament-margin")?.value || "2");
    const elecMargin = parseFloat($("#product-edit-elec-margin")?.value || "1.5");
    const elecRate = parseFloat($("#product-edit-elec-rate")?.value || "15");
    const packaging = parseFloat($("#product-edit-packaging")?.value || "0");
    const actualCost = $("#product-edit-actual-cost").value ? parseFloat($("#product-edit-actual-cost").value) : null;

    const payload = {
        product: {
            name,
            description: $("#product-edit-desc").value.trim() || null,
            filament_margin: filamentMargin,
            electricity_margin: elecMargin,
            electricity_rate: elecRate,
            packaging_cost: packaging,
            actual_cost: actualCost,
            platform_fee_percent: parseFloat($("#product-edit-platform-fee")?.value || "0"),
        },
        materials: editMaterials
            .filter((m) => m.spool_id && m.grams > 0)
            .map((m) => ({
                spool_id: m.spool_id,
                grams_used: m.grams,
                print_hours: m.hours,
            })),
        extras: editExtras.map((e) => ({
            description: e.description || "Extra",
            cost: e.cost || 0,
        })),
        filament_margin: filamentMargin,
        electricity_margin: elecMargin,
        electricity_rate: elecRate,
        packaging_cost: packaging,
    };

    try {
        const res = await fetch(`/api/products/${pid}`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        });
        if (!res.ok) throw new Error("Update failed");
        showToast("Product updated.", "success");
        closeModal("product-edit-modal");
        loadProducts();
    } catch (err) {
        showToast(err.message, "error");
    }
});

// Wire margin / rate inputs to recompute
$("#product-edit-filament-margin")?.addEventListener("input", computeEditCost);
$("#product-edit-elec-margin")?.addEventListener("input", computeEditCost);
$("#product-edit-elec-rate")?.addEventListener("input", computeEditCost);
$("#product-edit-packaging")?.addEventListener("input", computeEditCost);
$("#product-edit-actual-cost")?.addEventListener("input", computeEditCost);
$("#product-edit-platform-fee")?.addEventListener("input", computeEditCost);

$("#product-edit-add-material-btn")?.addEventListener("click", addEditMaterialRow);
$("#product-edit-add-extra-btn")?.addEventListener("click", addEditExtraRow);

// ── View / Invoice / Delete ────────────────────────────────────

async function viewProductMaterials(productId) {
    try {
        const data = await api(`/products/${productId}`);
        const prod = data.product;
        const mats = data.materials || [];
        const extras = data.extras || [];
        const body = $("#invoice-print-body");
        const title = $("#print-invoice-title");
        title.textContent = prod.name;
        body.innerHTML = `
            <div style="border:1px solid #e2e8f0; border-radius:12px; padding:1.5rem; background:#fff;">
                <p class="hint">${prod.description || ''}</p>
                <table style="width:100%; border-collapse:collapse; font-size:0.875rem; margin:1rem 0;">
                    <thead><tr style="border-bottom:2px solid #e2e8f0;">
                        <th style="text-align:left;">Filament</th>
                        <th style="text-align:right;">Grams</th>
                        <th style="text-align:right;">Hours</th>
                    </tr></thead><tbody>
                    ${mats.map((m) => `
                    <tr style="border-bottom:1px solid #f1f5f9;">
                        <td>${m.brand || ''} ${m.color_name || ''} ${m.material || ''}</td>
                        <td style="text-align:right;">${m.grams_used}g</td>
                        <td style="text-align:right;">${m.print_hours}h</td>
                    </tr>`).join('')}
                    </tbody>
                </table>
                ${extras.length ? `
                <p class="hint" style="margin:0 0 0.5rem;">Other Materials</p>
                <table style="width:100%; border-collapse:collapse; font-size:0.875rem; margin-bottom:1rem;">
                    <thead><tr style="border-bottom:2px solid #e2e8f0;">
                        <th style="text-align:left;">Item</th>
                        <th style="text-align:right;">Cost</th>
                    </tr></thead><tbody>
                    ${extras.map((e) => `
                    <tr style="border-bottom:1px solid #f1f5f9;">
                        <td>${e.description || 'Extra'}</td>
                        <td style="text-align:right;">₱${fmtMoney(e.cost)}</td>
                    </tr>`).join('')}
                    </tbody>
                </table>` : ''}
                <div class="form-grid" style="gap:0.5rem;">
                    <div><p class="hint" style="margin:0;">Filament Margin</p><p style="margin:0; font-weight:600;">${prod.filament_margin}x</p></div>
                    <div><p class="hint" style="margin:0;">Electricity Margin</p><p style="margin:0; font-weight:600;">${prod.electricity_margin}x</p></div>
                    <div><p class="hint" style="margin:0;">Filament Cost</p><p style="margin:0; font-weight:600;">₱${fmtMoney(prod.filament_cost)}</p></div>
                    <div><p class="hint" style="margin:0;">Electricity Cost</p><p style="margin:0; font-weight:600;">₱${fmtMoney(prod.electricity_cost)}</p></div>
                    <div><p class="hint" style="margin:0;">Packaging</p><p style="margin:0; font-weight:600;">₱${fmtMoney(prod.packaging_cost)}</p></div>
                    <div><p class="hint" style="margin:0;">Other Materials</p><p style="margin:0; font-weight:600;">₱${fmtMoney(extras.reduce((s,e)=>s+(e.cost||0),0))}</p></div>
                    <div><p class="hint" style="margin:0; font-weight:700;">Raw Material</p><p style="margin:0; font-weight:600; color:#1a7f37;">₱${fmtMoney(prod.raw_material_cost)}</p></div>
                    <div><p class="hint" style="margin:0; font-weight:700;">Computed (×2)</p><p style="margin:0; font-weight:700;">₱${fmtMoney(prod.computed_cost)}</p></div>
                    <div><p class="hint" style="margin:0; font-weight:700; color:#1a7f37;">Actual Cost</p><p style="margin:0; font-weight:700; color:#1a7f37;">₱${fmtMoney(prod.actual_cost)}</p></div>
                    <div><p class="hint" style="margin:0; font-weight:700;">Platform Fee</p><p style="margin:0; font-weight:600;">${prod.platform_fee_percent || 0}%</p></div>
                    <div><p class="hint" style="margin:0; font-weight:700; color:#0284c7;">Online Cost</p><p style="margin:0; font-weight:700; color:#0284c7;">₱${fmtMoney(prod.online_cost)}</p></div>
                </div>
                ${prod.description ? `
                <div style="margin-top:1rem; padding:0.75rem; background:#f8fafc; border-radius:8px; border-left:3px solid #3b82f6;">
                    <p class="hint" style="margin:0 0 0.25rem; font-weight:600; color:#3b82f6;">Description</p>
                    <p style="margin:0; font-size:0.875rem; white-space:pre-wrap;">${prod.description}</p>
                </div>` : ''}
            </div>
        `;
        openModal("invoice-print-modal");
    } catch (err) {
        showToast(err.message, "error");
    }
}

async function createInvoiceFromProduct(productId) {
    if (window.openInvoiceModal && window.addInvoiceProductRow) {
        openInvoiceModal();
        setTimeout(() => {
            const selects = document.querySelectorAll(".inv-product-select");
            if (selects.length > 0) {
                selects[0].value = String(productId);
                selects[0].dispatchEvent(new Event("change"));
            }
        }, 200);
    } else {
        showToast("Invoice module not ready.", "error");
    }
}

async function deleteProduct(productId) {
    if (!confirm("Delete this product?")) return;
    try {
        const res = await fetch(`/api/products/${productId}`, { method: "DELETE" });
        if (!res.ok) throw new Error("Delete failed");
        showToast("Product deleted.", "success");
        loadProducts();
    } catch (err) {
        showToast(err.message, "error");
    }
}

function fmtMoney(n) {
    if (n == null) return "—";
    return Number(n).toLocaleString("en-PH", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

$("#products-filter")?.addEventListener("input", renderProducts);

window.loadProducts = loadProducts;
window.viewProductMaterials = viewProductMaterials;
window.createInvoiceFromProduct = createInvoiceFromProduct;
window.deleteProduct = deleteProduct;
window.editProduct = editProduct;
window.openEditSpoolPicker = openEditSpoolPicker;
window.addEditMaterialRow = addEditMaterialRow;
window.removeEditMaterialRow = removeEditMaterialRow;
window.addEditExtraRow = addEditExtraRow;
window.removeEditExtraRow = removeEditExtraRow;
window.computeEditCost = computeEditCost;

// Re-render materials when edit modal opens (timing safety)
$("#product-edit-modal")?.addEventListener("modal:open", () => {
    console.log("[editModal] modal:open fired");
    setTimeout(() => {
        renderEditMaterials();
        renderEditExtras();
        computeEditCost();
    }, 10);
});
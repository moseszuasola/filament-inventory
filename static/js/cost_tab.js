/* cost_tab.js — Print Job Cost Calculator & Product Saver */

let costSpools = [];
let costMaterials = []; // { spool_id, grams, hours, unitPrice, materialCost }
let costExtras = [];    // { description, cost }
let pickerTargetIdx = null; // which costMaterials index the picker is for

async function loadCostSpools() {
    try {
        costSpools = await api("/spools?status=active");
    } catch (err) {
        console.error("Failed to load spools for cost tab:", err);
    }
}

// ── Materials ──────────────────────────────────────────────────

function addCostMaterialRow() {
    costMaterials.push({ spool_id: "", grams: 0, hours: 0, unitPrice: 0, materialCost: 0 });
    renderCostMaterials();
}

function removeCostMaterialRow(idx) {
    costMaterials.splice(idx, 1);
    renderCostMaterials();
    computeCost();
}

function renderCostMaterials() {
    const container = $("#cost-materials-list");
    if (!container) return;
    if (!costMaterials.length) {
        container.innerHTML = '<p class="hint">No materials yet. Click "+ Add Material" to begin.</p>';
        return;
    }

    container.innerHTML = costMaterials.map((m, idx) => {
        const spool = costSpools.find((s) => s.spool_id === m.spool_id);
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
                    <span id="cost-spool-label-${idx}" style="font-size:0.875rem;flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${spoolLabel}</span>
                    <button type="button" class="btn btn-secondary" onclick="openSpoolPickerForMaterial(${idx})" style="padding:4px 12px;font-size:0.8rem;">Choose Spool</button>
                </div>
            </label>
            <label class="form-field" style="max-width:110px;">
                <span class="label-text">Grams</span>
                <input id="cost-row-grams-${idx}" type="number" step="0.1" value="${m.grams || ''}" placeholder="g">
            </label>
            <label class="form-field" style="max-width:110px;">
                <span class="label-text">Hours</span>
                <input id="cost-row-hours-${idx}" type="number" step="0.1" value="${m.hours || ''}" placeholder="h">
            </label>
            <label class="form-field" style="max-width:130px;">
                <span class="label-text">Filament ₱</span>
                <input id="cost-row-fil-cost-${idx}" type="number" step="0.01" value="${m.materialCost.toFixed(2)}" readonly tabindex="-1" style="background:#f8fafc;">
            </label>
            <button type="button" class="btn btn-danger" onclick="removeCostMaterialRow(${idx})" style="height:40px;">×</button>
        </div>`;
    }).join("");

    // Wire input events (only update data + totals; NEVER re-render rows)
    costMaterials.forEach((m, idx) => {
        const gramsInp = $(`#cost-row-grams-${idx}`);
        const hoursInp = $(`#cost-row-hours-${idx}`);
        if (gramsInp) {
            gramsInp.addEventListener("input", () => {
                costMaterials[idx].grams = parseFloat(gramsInp.value || "0");
                computeCost();
            });
        }
        if (hoursInp) {
            hoursInp.addEventListener("input", () => {
                costMaterials[idx].hours = parseFloat(hoursInp.value || "0");
                computeCost();
            });
        }
    });
}

function openSpoolPickerForMaterial(idx) {
    pickerTargetIdx = idx;
    openSpoolPicker((sid) => {
        costMaterials[pickerTargetIdx].spool_id = sid;
        // Only re-render this row's spool label, not the whole form
        const spool = costSpools.find((s) => s.spool_id === sid);
        const labelEl = $(`#cost-spool-label-${pickerTargetIdx}`);
        const swatchEl = labelEl?.parentElement?.querySelector(".color-swatch");
        if (labelEl) {
            labelEl.textContent = spool
                ? `${spool.brand} ${spool.color_name} ${spool.material}`
                : "No spool selected";
        }
        if (swatchEl && spool) swatchEl.style.background = spool.color_hex || "#94a3b8";
        computeCost();
    });
}

// ── Extras ─────────────────────────────────────────────────────

function addCostExtraRow() {
    costExtras.push({ description: "", cost: 0 });
    renderCostExtras();
}

function removeCostExtraRow(idx) {
    costExtras.splice(idx, 1);
    renderCostExtras();
    computeCost();
}

function renderCostExtras() {
    const container = $("#cost-extras-list");
    if (!container) return;
    if (!costExtras.length) {
        container.innerHTML = '<p class="hint">No other materials yet. Click "+ Add Other Material" to begin.</p>';
        return;
    }
    container.innerHTML = costExtras.map((e, idx) => {
        return `
        <div class="form-grid" style="margin-bottom:0.75rem; align-items:end;">
            <label class="form-field">
                <span class="label-text">Description</span>
                <input id="cost-extra-desc-${idx}" type="text" value="${e.description || ''}" placeholder="e.g. Keychain, Paint, Box">
            </label>
            <label class="form-field" style="max-width:150px;">
                <span class="label-text">Cost (₱)</span>
                <input id="cost-extra-cost-${idx}" type="number" step="0.01" value="${e.cost || ''}">
            </label>
            <button type="button" class="btn btn-danger" onclick="removeCostExtraRow(${idx})" style="height:40px;">×</button>
        </div>`;
    }).join("");

    costExtras.forEach((e, idx) => {
        const descInp = $(`#cost-extra-desc-${idx}`);
        const costInp = $(`#cost-extra-cost-${idx}`);
        if (descInp) {
            descInp.addEventListener("input", () => {
                costExtras[idx].description = descInp.value;
            });
        }
        if (costInp) {
            costInp.addEventListener("input", () => {
                costExtras[idx].cost = parseFloat(costInp.value || "0");
                computeCost();
            });
        }
    });
}

// ── Totals ─────────────────────────────────────────────────────
// CRITICAL: computeCost NEVER re-renders rows — only updates text nodes.

function computeCost() {
    const filamentMargin = parseFloat($("#cost-filament-margin")?.value || "2");
    const elecMargin = parseFloat($("#cost-elec-margin")?.value || "1.5");
    const elecRate = parseFloat($("#cost-elec-rate")?.value || "15");
    const packaging = parseFloat($("#cost-packaging")?.value || "0");

    let totalFilamentCost = 0;
    let totalElecCost = 0;
    let totalGrams = 0;
    let totalHours = 0;

    costMaterials.forEach((m, idx) => {
        const spool = costSpools.find((s) => s.spool_id === m.spool_id);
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

        // Update only the filament cost read-only field for this row
        const filCostEl = $(`#cost-row-fil-cost-${idx}`);
        if (filCostEl) filCostEl.value = filamentUsed.toFixed(2);
    });

    const totalExtras = costExtras.reduce((sum, e) => sum + (e.cost || 0), 0);
    const rawMaterial = totalFilamentCost + totalElecCost + packaging + totalExtras;
    const computedCost = rawMaterial * 2;

    const actualCostInput = parseFloat($("#cost-actual-cost")?.value || "0");
    const actualCost = isNaN(actualCostInput) || actualCostInput <= 0 ? computedCost : actualCostInput;
    const platformFee = parseFloat($("#cost-platform-fee")?.value || "0");
    const onlineCost = actualCost * (1 + platformFee / 100);

    console.log("[computeCost] actualCost:", actualCost, "platformFee:", platformFee, "onlineCost:", onlineCost);
    const elOnline = $("#cost-online-total");
    console.log("[computeCost] cost-online-total element found:", !!elOnline);
    if (elOnline) {
        elOnline.textContent = `₱${fmtMoney(onlineCost)}`;
    }

    $("#cost-filament-total").textContent = `₱${fmtMoney(totalFilamentCost)}`;
    $("#cost-electricity-total").textContent = `₱${fmtMoney(totalElecCost)}`;
    $("#cost-packaging-display").textContent = `₱${fmtMoney(packaging)}`;
    $("#cost-extras-total").textContent = `₱${fmtMoney(totalExtras)}`;
    $("#cost-raw-total").textContent = `₱${fmtMoney(rawMaterial)}`;
    $("#cost-computed-total").textContent = `₱${fmtMoney(computedCost)}`;
    $("#cost-total-grams").textContent = `${fmtMoney(totalGrams)}g`;
    $("#cost-total-hours").textContent = `${fmtMoney(totalHours)}h`;
    $("#cost-online-total").textContent = `₱${fmtMoney(onlineCost)}`;
}

function fmtMoney(n) {
    if (n == null) return "—";
    return Number(n).toLocaleString("en-PH", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

// ── Save Product ───────────────────────────────────────────────

async function saveProduct() {
    const name = $("#cost-product-name")?.value.trim();
    if (!name) {
        showToast("Enter a product name to save.", "error");
        return;
    }
    if (!costMaterials.length || costMaterials.every((m) => !m.spool_id)) {
        showToast("Add at least one material with a spool selected.", "error");
        return;
    }

    const filamentMargin = parseFloat($("#cost-filament-margin")?.value || "2");
    const elecMargin = parseFloat($("#cost-elec-margin")?.value || "1.5");
    const elecRate = parseFloat($("#cost-elec-rate")?.value || "15");
    const packaging = parseFloat($("#cost-packaging")?.value || "0");

    let totalFilamentCost = 0;
    let totalElecCost = 0;
    let totalGrams = 0;
    let totalHours = 0;

    const validMaterials = costMaterials.filter((m) => m.spool_id && m.grams > 0);

    validMaterials.forEach((m) => {
        const spool = costSpools.find((s) => s.spool_id === m.spool_id);
        const price = spool?.purchase_price || 0;
        const net = spool?.initial_net_weight_g || 1000;
        const costPerGram = price > 0 ? price / net : 0;
        const baseFilament = costPerGram * m.grams;
        const filamentUsed = baseFilament * filamentMargin;
        const elecCost = (elecRate * m.hours) * elecMargin;
        totalFilamentCost += filamentUsed;
        totalElecCost += elecCost;
        totalGrams += m.grams;
        totalHours += m.hours;
    });

    const totalExtras = costExtras.reduce((sum, e) => sum + (e.cost || 0), 0);
    const rawMaterial = totalFilamentCost + totalElecCost + packaging + totalExtras;
    const computedCost = rawMaterial * 2;
    const actualCost = parseFloat($("#cost-actual-cost")?.value || "0") || null;
    const platformFee = parseFloat($("#cost-platform-fee")?.value || "0");

    const payload = {
        product: {
            name,
            description: $("#cost-product-desc")?.value || "",
            filament_margin: filamentMargin,
            electricity_margin: elecMargin,
            electricity_rate: elecRate,
            filament_cost: totalFilamentCost,
            electricity_cost: totalElecCost,
            packaging_cost: packaging,
            raw_material_cost: rawMaterial,
            computed_cost: computedCost,
            actual_cost: actualCost,
            platform_fee_percent: platformFee,
            total_print_hours: totalHours,
            total_grams: totalGrams,
        },
        materials: validMaterials.map((m) => ({
            spool_id: m.spool_id,
            grams_used: m.grams,
            print_hours: m.hours,
        })),
        extras: costExtras.map((e) => ({
            description: e.description || "Extra",
            cost: e.cost || 0,
        })),
    };

    try {
        const res = await fetch("/api/products", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        });
        if (!res.ok) throw new Error((await res.json()).error || "Save failed");
        showToast("Product saved!", "success");
        $("#cost-product-name").value = "";
        $("#cost-product-desc").value = "";
        $("#cost-actual-cost").value = "";
        costMaterials = [];
        costExtras = [];
        renderCostMaterials();
        renderCostExtras();
        computeCost();
        if (window.loadProducts) loadProducts();
    } catch (err) {
        showToast(err.message, "error");
    }
}

// ── Event listeners ────────────────────────────────────────────

$("#cost-add-material-btn")?.addEventListener("click", addCostMaterialRow);
$("#cost-add-extra-btn")?.addEventListener("click", addCostExtraRow);
$("#cost-save-product-btn")?.addEventListener("click", saveProduct);
[$("#cost-filament-margin"), $("#cost-elec-margin"), $("#cost-elec-rate"), $("#cost-packaging"), $("#cost-actual-cost"), $("#cost-platform-fee")].forEach((el) => {
    el?.addEventListener("input", computeCost);
});

window.loadCostSpools = loadCostSpools;
window.addCostMaterialRow = addCostMaterialRow;
window.removeCostMaterialRow = removeCostMaterialRow;
window.openSpoolPickerForMaterial = openSpoolPickerForMaterial;
window.addCostExtraRow = addCostExtraRow;
window.removeCostExtraRow = removeCostExtraRow;
window.saveProduct = saveProduct;
window.computeCost = computeCost;

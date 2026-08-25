/* app.js — Core UI logic: navigation, dashboard, inventory, spool actions */

const API = "/api";

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

// Expose helpers to all script files (app.js loads first).
window.API = API;
window.$ = $;

// --------------------------------------------------------------------------- //
// API helper + toasts
// --------------------------------------------------------------------------- //
async function api(path, opts = {}) {
    const res = await fetch(API + path, {
        headers: opts.body ? { "Content-Type": "application/json" } : {},
        ...opts,
        body: opts.body ? JSON.stringify(opts.body) : undefined,
    });
    if (!res.ok) {
        const err = await res.json().catch(() => ({ error: res.statusText }));
        throw new Error(err.error || `HTTP ${res.status}`);
    }
    return res.json();
}

function showToast(message, type = "info") {
    const container = $("#toast-container");
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = message;
    container.appendChild(el);
    setTimeout(() => el.remove(), 3000);
}
window.showToast = showToast;

function fmt(n) { return Number(n).toFixed(1); }

window.goToSettings = () => switchTab("settings");
window.switchTab = switchTab;

// --------------------------------------------------------------------------- //
// Modal helpers
// --------------------------------------------------------------------------- //
window.closeModal = (id) => {
    const modal = $(`#${id}`);
    if (modal) {
        modal.classList.add("hidden");
        modal.dispatchEvent(new CustomEvent("modal:close"));
        document.removeEventListener("keydown", modal._escapeHandler);
    }
};

function openModal(id) {
    const modal = $(`#${id}`);
    if (!modal) return;
    modal.classList.remove("hidden");
    modal.dispatchEvent(new CustomEvent("modal:open"));

    const persistent = modal.dataset.modalPersistent === "true";

    // Persistent modals cannot be closed by clicking outside the card.
    modal._backdropHandler = (e) => {
        if (persistent && e.target === modal) {
            e.stopPropagation();
        }
    };
    modal.addEventListener("click", modal._backdropHandler);

    // Persistent modals ignore the Escape key.
    modal._escapeHandler = (e) => {
        if (persistent && e.key === "Escape") {
            e.preventDefault();
            e.stopPropagation();
        }
    };
    document.addEventListener("keydown", modal._escapeHandler);
}
window.openModal = openModal;

// --------------------------------------------------------------------------- //
// Navigation
// --------------------------------------------------------------------------- //
function switchTab(tabId) {
    const panel = $(`#tab-${tabId}`);
    if (!panel) return;

    $$(".nav-item").forEach((el) => el.classList.remove("active"));
    $$(".tab-panel").forEach((p) => p.classList.remove("active"));

    $$(`.nav-item[data-tab="${tabId}"]`).forEach((el) => el.classList.add("active"));
    panel.classList.add("active");

    // Refresh relevant data
    if (tabId === "dashboard") loadDashboard();
    if (tabId === "inventory") loadInventory();
    if (tabId === "presets") loadPresets();
    if (tabId === "archive") loadArchive();
    if (tabId === "shelves") loadShelves();
    if (tabId === "cost" && window.loadCostSpools) loadCostSpools();
    if (tabId === "invoices" && window.loadInvoices) loadInvoices();
    if (tabId === "products" && window.loadProducts) loadProducts();
    if (tabId === "catalogs" && window.loadCatalogs) loadCatalogs();
}

// Event delegation for nav and triggers
document.body.addEventListener("click", (e) => {
    const navBtn = e.target.closest(".nav-item[data-tab]");
    if (navBtn) {
        e.preventDefault();
        switchTab(navBtn.dataset.tab);
        return;
    }
    const triggerBtn = e.target.closest("[data-tab-trigger]");
    if (triggerBtn) {
        e.preventDefault();
        switchTab(triggerBtn.dataset.tabTrigger);
    }
});

// --------------------------------------------------------------------------- //
// Health / Status dots
// --------------------------------------------------------------------------- //
async function refreshHealth() {
    try {
        const h = await api("/health");
        const set = (id, ok) => {
            const el = $("#" + id);
            if (el) {
                el.classList.toggle("ok", ok);
                el.classList.toggle("err", !ok);
            }
        };
        set("db-status", h.database);
        set("ai-status", h.ai);
        set("printer-status", h.printer);
        refreshAIBanner(h.ai);
    } catch {
        ["db-status", "ai-status", "printer-status"].forEach((id) => {
            const el = $("#" + id);
            if (el) { el.classList.add("err"); el.classList.remove("ok"); }
        });
        refreshAIBanner(false);
    }
}
window.refreshHealth = refreshHealth;
refreshHealth();
setInterval(refreshHealth, 15000);

// --------------------------------------------------------------------------- //
// Product line suggestions from static/data/polymaker_lines.json
// --------------------------------------------------------------------------- //
let productLineCatalog = {};
async function loadProductLineCatalog() {
    try {
        productLineCatalog = await fetch("/static/data/polymaker_lines.json").then((r) => r.json());
        populateBrandDatalist();
    } catch {
        // Catalog is optional; leave inputs free-form.
    }
}

function populateBrandDatalist() {
    const brandList = $("#brand-options");
    const materialList = $("#material-options");
    if (!brandList) return;
    brandList.innerHTML = Object.keys(productLineCatalog).map((b) => `<option value="${b}">`).join("");
    // Add all base materials from catalog to the material datalist if not already present.
    if (materialList) {
        const existing = new Set(Array.from(materialList.options).map((o) => o.value));
        Object.keys(productLineCatalog).forEach((brand) => {
            Object.keys(productLineCatalog[brand]).forEach((mat) => {
                if (!existing.has(mat)) {
                    const opt = document.createElement("option");
                    opt.value = mat;
                    materialList.appendChild(opt);
                }
            });
        });
    }
}

function updateProductLineOptions() {
    const brandInput = $("#spool-brand");
    const materialInput = $("#spool-material");
    const list = $("#product-line-options");
    if (!list || !brandInput || !materialInput) return;

    const brand = brandInput.value.trim();
    const material = materialInput.value.trim();
    const lines = [];

    const brandData = productLineCatalog[brand];
    if (brandData) {
        if (material && brandData[material]) {
            lines.push(...brandData[material]);
        }
        // Also include any product line whose name contains the material string.
        Object.entries(brandData).forEach(([mat, arr]) => {
            if (!material || mat.toLowerCase().includes(material.toLowerCase()) || material.toLowerCase().includes(mat.toLowerCase())) {
                arr.forEach((line) => { if (!lines.includes(line)) lines.push(line); });
            }
        });
    }

    list.innerHTML = lines.map((line) => `<option value="${line}">`).join("");
}

$("#spool-brand")?.addEventListener("input", updateProductLineOptions);
$("#spool-material")?.addEventListener("input", updateProductLineOptions);

// --------------------------------------------------------------------------- //
// AI banner in add-inventory modal
// --------------------------------------------------------------------------- //
function refreshAIBanner(aiReady) {
    const upload = $("#ai-upload-area");
    const enabledText = $("#ai-banner-enabled");
    const disabledText = $("#ai-banner-disabled");
    if (!upload || !enabledText || !disabledText) return;
    upload.classList.toggle("hidden", !aiReady);
    enabledText.classList.toggle("hidden", !aiReady);
    disabledText.classList.toggle("hidden", aiReady);
}

// --------------------------------------------------------------------------- //
// Dashboard
// --------------------------------------------------------------------------- //
let allSpools = [];
let allLogs = [];

async function loadDashboard() {
    try {
        [allSpools, allLogs] = await Promise.all([api("/spools"), api("/logs")]);
        renderDashboard();
        if (window.loadMachines) loadMachines();
    } catch (e) {
        $("#dashboard-latest-spools").innerHTML = `<div class="empty-state">Error: ${e.message}</div>`;
    }
}

function renderDashboard() {
    const active = allSpools.filter((s) => s.status === "active");
    const empty = allSpools.filter((s) => s.status === "empty");
    const archived = allSpools.filter((s) => s.status === "archived");

    $("#stat-total-spools").textContent = allSpools.length;
    $("#stat-active-spools").textContent = active.length;
    $("#stat-empty-spools").textContent = empty.length;
    $("#stat-total-logs").textContent = allLogs.length;

    const latestSpools = allSpools.slice(0, 5);
    const spoolContainer = $("#dashboard-latest-spools");
    if (!latestSpools.length) {
        spoolContainer.innerHTML = `<div class="empty-state">No spools yet. Add inventory to see them here.</div>`;
    } else {
        spoolContainer.innerHTML = `<div class="spool-grid">${latestSpools.map(renderSpoolCard).join("")}</div>`;
    }

    const latestLogs = allLogs.slice(0, 8);
    const logContainer = $("#dashboard-latest-logs");
    if (!latestLogs.length) {
        logContainer.innerHTML = `<div class="empty-state">No usage logs yet.</div>`;
    } else {
        logContainer.innerHTML = `
        <table class="inventory-table"><thead><tr>
            <th>Time</th><th>Spool</th><th>Used (g)</th><th>Project</th>
        </tr></thead><tbody>
        ${latestLogs.map((l) => `
            <tr>
                <td>${new Date(l.logged_at).toLocaleString()}</td>
                <td>${l.spool_id}</td>
                <td>${l.weight_used_g}</td>
                <td>${l.project_name || "—"}</td>
            </tr>`).join("")}
        </tbody></table>`;
    }
}

// --------------------------------------------------------------------------- //
// Inventory
// --------------------------------------------------------------------------- //
let machineAssignments = {}; // spool_id -> machine name

async function loadInventory() {
    try {
        [allSpools, machines] = await Promise.all([api("/spools?status=active"), api("/machines")]);
        machineAssignments = {};
        (machines || []).forEach((m) => {
            (m.slots_data || []).forEach((slot) => {
                if (slot.spool_id) {
                    machineAssignments[slot.spool_id] = m.name;
                }
            });
        });
        populateInventoryBrandFilter();
        renderInventory();
    } catch (e) {
        $("#inventory-list").innerHTML = `<div class="empty-state">Error: ${e.message}</div>`;
    }
}
window.loadInventory = loadInventory;
window.renderInventory = renderInventory;

function populateInventoryBrandFilter() {
    const select = $("#inventory-brand-filter");
    if (!select) return;
    const current = select.value;
    const brands = Array.from(new Set(allSpools.map((s) => s.brand).filter(Boolean))).sort();
    select.innerHTML =
        `<option value="">All brands</option>` +
        brands.map((b) => `<option value="${b}">${b}</option>`).join("");
    if (brands.includes(current)) select.value = current;
}

let inventorySort = { column: null, direction: "asc" };
let inventoryDuplicateMode = false;
let inventoryFilterPrinter = false;
let inventoryCardView = false; // toggle between table and card view

const INVENTORY_COLUMNS = [
    { key: "spool_id", label: "ID", getter: (s) => s.spool_id },
    { key: "brand_line", label: "Brand / Line / Material", getter: (s) => `${s.brand || ""} ${s.product_line || ""} ${s.material || ""}` },
    { key: "filament_kind", label: "Kind", getter: (s) => s.filament_kind || "Standard" },
    { key: "color_name", label: "Color", getter: (s) => s.color_name || "" },
    { key: "qty", label: "Qty", getter: (s) => s.qty ?? 1 },
    { key: "cost_per_gram", label: "₱/g", getter: (s) => {
        const price = s.purchase_price || 0;
        const net = s.initial_net_weight_g || 1000;
        return price > 0 ? price / net : null;
    } },
    { key: "location", label: "Location", getter: (s) => s.location || "" },
    { key: "percent_remaining", label: "Remaining", getter: (s) => s.percent_remaining ?? 0 },
];

function renderInventory() {
    const q = ($("#inventory-filter")?.value || "").toLowerCase();
    const brand = $("#inventory-brand-filter")?.value || "";
    let filtered = allSpools.filter((s) => {
        if (brand && s.brand !== brand) return false;
        if (q) {
            const hay = `${s.spool_id} ${s.brand} ${s.product_line || ""} ${s.material} ${s.filament_kind || ""} ${s.color_name} ${s.location || ""}`.toLowerCase();
            if (!hay.includes(q)) return false;
        }
        return true;
    });

    // Duplicate detection mode: keep only rows whose (brand + material + color) appears more than once.
    if (inventoryDuplicateMode) {
        const counts = new Map();
        filtered.forEach((s) => {
            const key = `${s.brand}|${s.material}|${s.color_name}`.toLowerCase();
            counts.set(key, (counts.get(key) || 0) + 1);
        });
        filtered = filtered.filter((s) => {
            const key = `${s.brand}|${s.material}|${s.color_name}`.toLowerCase();
            return counts.get(key) > 1;
        });
    }

    // Printer filter: show only spools currently loaded in printers
    if (inventoryFilterPrinter) {
        filtered = filtered.filter((s) => !!machineAssignments[s.spool_id]);
    }

    // Sort
    if (inventorySort.column) {
        const col = INVENTORY_COLUMNS.find((c) => c.key === inventorySort.column);
        if (col) {
            const dir = inventorySort.direction === "asc" ? 1 : -1;
            filtered = [...filtered].sort((a, b) => {
                const av = col.getter(a);
                const bv = col.getter(b);
                if (typeof av === "number" && typeof bv === "number") {
                    return (av - bv) * dir;
                }
                return String(av).toLowerCase().localeCompare(String(bv).toLowerCase()) * dir;
            });
        }
    }

    const container = $("#inventory-list");
    if (!filtered.length) {
        container.innerHTML = `<div class="empty-state">No spools found.</div>`;
        return;
    }

    if (inventoryCardView) {
        renderInventoryCards(filtered, container);
    } else {
        renderInventoryTable(filtered, container);
    }
}

function renderInventoryTable(filtered, container) {
    const headerCells = INVENTORY_COLUMNS.map((c) => {
        const active = inventorySort.column === c.key;
        const arrow = active ? (inventorySort.direction === "asc" ? " ▲" : " ▼") : "";
        return `<th class="sortable-header ${active ? "sorted" : ""}" data-sort="${c.key}" style="cursor:pointer;user-select:none;"">${c.label}${arrow}</th>`;
    }).join("") + `<th></th>`;

    container.innerHTML = `
    <div class="table-wrap">
    <table class="inventory-table"><thead><tr>${headerCells}</tr></thead><tbody>
    ${filtered.map((s) => {
        const pct = s.percent_remaining ?? 0;
        const barClass = pct <= 10 ? "critical" : pct <= 25 ? "low" : "";
        const swatch = s.color_hex || "#94a3b8";
        const line = s.product_line ? `${s.brand} ${s.product_line}` : s.brand;
        return `
        <tr>
            <td><strong>${s.spool_id}</strong></td>
            <td>${line}<br><span class="hint">${s.material}</span></td>
            <td>${s.filament_kind || "Standard"}</td>
            <td><span class="color-swatch" style="background:${swatch}" title="${s.color_name}"></span> ${s.color_name}</td>
            <td>${s.qty ?? 1}</td>
            <td>${s.purchase_price && s.purchase_price > 0 ? '₱' + (s.purchase_price / (s.initial_net_weight_g || 1000)).toFixed(4) : '—'}</td>
            <td>${s.location || "—"}${machineAssignments[s.spool_id] ? ` <span class="badge badge-info" style="font-size:0.7rem;padding:2px 6px;">🖨️ ${machineAssignments[s.spool_id]}</span>` : ''}</td>
            <td>
                <div class="progress-bar-sm"><div class="${barClass}" style="width:${pct}%"></div></div>
                <span class="hint">${fmt(s.current_net_weight_g)}g / ${s.initial_net_weight_g}g (${pct}%)</span>
            </td>
            <td>
                <button class="btn btn-secondary" onclick="openEditSpoolModal('${s.spool_id}')">Edit</button>
                <button class="btn btn-secondary" onclick="openSpoolModal('${s.spool_id}')">Actions</button>
            </td>
        </tr>`;
    }).join("")}
    </tbody></table>
    </div>`;

    // Attach sort handlers to rendered headers
    container.querySelectorAll(".sortable-header").forEach((th) => {
        th.addEventListener("click", () => {
            const key = th.dataset.sort;
            if (inventorySort.column === key) {
                inventorySort.direction = inventorySort.direction === "asc" ? "desc" : "asc";
            } else {
                inventorySort.column = key;
                inventorySort.direction = "asc";
            }
            renderInventory();
        });
    });
}

function renderInventoryCards(filtered, container) {
    container.innerHTML = `
    <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:1rem;margin-top:0.75rem;">
    ${filtered.map((s) => {
        const pct = s.percent_remaining ?? 0;
        const barClass = pct <= 10 ? "critical" : pct <= 25 ? "low" : "";
        const swatch = s.color_hex || "#94a3b8";
        const pricePerGram = s.purchase_price && s.purchase_price > 0 ? (s.purchase_price / (s.initial_net_weight_g || 1000)).toFixed(2) : null;
        const inPrinter = machineAssignments[s.spool_id];
        return `
        <div class="card" style="padding:1rem;display:flex;flex-direction:column;gap:0.5rem;">
            <div style="display:flex;align-items:center;gap:0.5rem;">
                <span class="color-swatch" style="width:32px;height:32px;border-radius:50%;background:${swatch};"></span>
                <div style="flex:1;min-width:0;">
                    <p style="margin:0;font-weight:600;font-size:0.9rem;">${s.brand} ${s.color_name}</p>
                    <p style="margin:0;color:#64748b;font-size:0.75rem;">${s.material} · ${s.filament_kind || "Standard"}</p>
                </div>
            </div>
            <div class="progress-bar-sm"><div class="${barClass}" style="width:${pct}%"></div></div>
            <p style="margin:0;font-size:0.75rem;color:#64748b;">${s.current_net_weight_g}g / ${s.initial_net_weight_g}g (${pct}%)</p>
            <div style="display:flex;justify-content:space-between;font-size:0.8rem;">
                <span>Qty: ${s.qty ?? 1}</span>
                ${pricePerGram ? `<span style="color:#1a7f37;font-weight:600;">₱${pricePerGram}/g</span>` : ''}
            </div>
            <div style="display:flex;justify-content:space-between;align-items:center;">
                <span style="font-size:0.75rem;color:#64748b;">${s.location || "—"}</span>
                ${inPrinter ? `<span class="badge badge-info" style="font-size:0.65rem;">🖨️ ${inPrinter}</span>` : ''}
            </div>
            <div style="display:flex;gap:0.5rem;margin-top:auto;">
                <button class="btn btn-secondary" style="flex:1;padding:4px;font-size:0.75rem;" onclick="openEditSpoolModal('${s.spool_id}')">Edit</button>
                <button class="btn btn-secondary" style="flex:1;padding:4px;font-size:0.75rem;" onclick="openSpoolModal('${s.spool_id}')">Actions</button>
            </div>
        </div>`;
    }).join("")}
    </div>`;
}

$("#inventory-filter")?.addEventListener("input", renderInventory);
$("#inventory-brand-filter")?.addEventListener("change", renderInventory);
$("#refresh-inventory")?.addEventListener("click", loadInventory);

$("#inventory-printer-filter-btn")?.addEventListener("click", () => {
    inventoryFilterPrinter = !inventoryFilterPrinter;
    const btn = $("#inventory-printer-filter-btn");
    if (btn) {
        btn.textContent = inventoryFilterPrinter ? "Show All" : "In Printers";
        btn.classList.toggle("btn-primary", !inventoryFilterPrinter);
        btn.classList.toggle("btn-ghost", inventoryFilterPrinter);
    }
    renderInventory();
});

$("#inventory-duplicate-btn")?.addEventListener("click", () => {
    inventoryDuplicateMode = !inventoryDuplicateMode;
    const btn = $("#inventory-duplicate-btn");
    if (btn) {
        btn.textContent = inventoryDuplicateMode ? "Show All" : "Find Duplicates";
        btn.classList.toggle("btn-primary", inventoryDuplicateMode);
        btn.classList.toggle("btn-secondary", !inventoryDuplicateMode);
    }
    renderInventory();
});

$("#inventory-view-toggle")?.addEventListener("click", () => {
    inventoryCardView = !inventoryCardView;
    const btn = $("#inventory-view-toggle");
    if (btn) {
        btn.textContent = inventoryCardView ? "📋 Table" : "🗂️ Cards";
    }
    renderInventory();
});

// Open add inventory modal
$("#open-add-inventory")?.addEventListener("click", () => {
    resetSpoolForm();
    $("#preprint-spool-id").value = "";
    $("#preprint-status").textContent = "";
    openModal("add-inventory-modal");
    refreshHealth();
});

// If the user abandons the Add Inventory modal, do NOT write anything to the database.
// The form only POSTs when the Save button is clicked.
$("#add-inventory-modal")?.addEventListener("modal:close", () => {
    // Nothing is saved until the user clicks Save Inventory / Save Changes.
});
$("#add-inventory-modal")?.addEventListener("modal:open", () => {
    // Refresh shelf dropdown from DB every time modal opens
    window.populateSpoolShelfSelects?.();
});
$("#batch-add-modal")?.addEventListener("modal:open", () => {
    // Refresh shelf dropdown for batch add
    window.populateBatchShelfSelects?.();
});
$("#print-pending-btn")?.addEventListener("click", async () => {
    const idInput = $("#preprint-spool-id");
    const spoolId = idInput.value.trim();
    if (!spoolId) {
        showToast("Enter or generate a spool ID first.", "error");
        return;
    }
    const status = $("#preprint-status");
    status.textContent = "Printing…";
    try {
        await api(`/spools/${spoolId}/print-pending`, { method: "POST" });
        showToast(`Blank label printed for ${spoolId}.`, "success");
        status.textContent = `Pending label reserved for ${spoolId}. Stick it on the spool and scan later.`;
    } catch (err) {
        showToast(err.message, "error");
        status.textContent = "";
    }
});

// Print shelf/bin location label
$("#print-shelf-btn")?.addEventListener("click", async () => {
    const input = $("#shelf-location-input");
    const location = input.value.trim();
    const status = $("#shelf-print-status");
    if (!location) {
        showToast("Enter a shelf or bin name first.", "error");
        return;
    }
    status.textContent = "Printing…";
    try {
        const r = await api(`/print/shelf/${encodeURIComponent(location)}`, { method: "POST" });
        showToast(`Shelf label printed for ${r.location}.`, "success");
        status.textContent = `Shelf QR label printed: ${r.location}`;
    } catch (err) {
        showToast(err.message, "error");
        status.textContent = "";
    }
});

// --------------------------------------------------------------------------- //
// Spool card (used on dashboard)
// --------------------------------------------------------------------------- //
function renderSpoolCard(s) {
    const pct = s.percent_remaining ?? 0;
    const barClass = pct <= 10 ? "critical" : pct <= 25 ? "low" : "";
    const swatch = s.color_hex || "#94a3b8";
    const statusClass = s.status === "archived" ? "archived" : "";
    return `
    <div class="spool-card ${statusClass}">
        <div class="spool-swatch" style="background:${swatch}"></div>
        <div class="spool-id">${s.spool_id}</div>
        <div class="spool-meta">${s.brand} ${s.product_line || ""} · ${s.material} · ${s.filament_kind || "Standard"}</div>
        <div class="spool-meta">${s.color_name} · ${s.location || "Shelf"}</div>
        <div class="spool-bar"><div class="spool-bar-fill ${barClass}" style="width:${pct}%"></div></div>
        <div class="spool-meta">${fmt(s.current_net_weight_g)}g / ${s.initial_net_weight_g}g (${pct}%)</div>
        <div class="spool-actions">
            <button class="btn btn-secondary" onclick="openSpoolModal('${s.spool_id}')">Actions</button>
            <button class="btn btn-secondary" onclick="printLabel('${s.spool_id}')">Print</button>
        </div>
    </div>`;
}

// --------------------------------------------------------------------------- //
// Brand-first flow + catalog picker
// --------------------------------------------------------------------------- //
let availableCatalogs = [];
let currentCatalogBrand = "";
let currentCatalogResults = [];

// Map catalog brand names to a short ID prefix. Generic/non-catalog brands use "FIL".
const BRAND_PREFIXES = {
    "Polymaker": "PM",
    "Prusament": "PR",
    "Hatchbox": "HB",
    "Overture": "OV",
    "eSUN": "ES",
    // Add more as crawlers are built.
};

async function loadBrandCatalogs() {
    const select = $("#brand-select");
    const brandDatalist = $("#brand-options");
    if (!select) return;
    try {
        const data = await api("/catalogs");
        availableCatalogs = data.catalogs || [];
        const catalogBrands = availableCatalogs.map((c) => c.brand);

        // Main brand selector: catalog brands + generic option
        select.innerHTML =
            `<option value="" disabled selected>Select brand…</option>` +
            availableCatalogs
                .map((c) => `<option value="${c.brand}" data-catalog="true">${c.brand} (catalog)</option>`)
                .join("") +
            `<option value="__generic__">Other / Generic (no catalog)</option>`;

        // Datalist for the manual brand input (used by generic + AI fallback)
        if (brandDatalist) {
            brandDatalist.innerHTML = catalogBrands.map((b) => `<option value="${b}">`).join("");
        }
    } catch (err) {
        console.error("Failed to load catalogs:", err);
    }
}

function brandPrefix(brand) {
    if (!brand || brand === "__generic__") return "FIL";
    return BRAND_PREFIXES[brand] || brand.slice(0, 2).toUpperCase();
}

function updateBrandFlow() {
    const select = $("#brand-select");
    const brand = select.value;
    const catalogArea = $("#catalog-picker-area");
    const catalogDivider = $("#catalog-divider");
    const brandInput = $("#spool-brand");
    const prefixInput = $("#brand-prefix");
    const spoolIdInput = $("[name=spool_id]");

    const isCatalog = brand && brand !== "__generic__";
    currentCatalogBrand = isCatalog ? brand : "";

    // Show catalog search only for catalog brands
    catalogArea?.classList.toggle("hidden", !isCatalog);
    catalogDivider?.classList.toggle("hidden", !isCatalog);

    // Set brand input and prefix display
    brandInput.value = isCatalog ? brand : "";
    prefixInput.value = brandPrefix(brand);

    // Auto-generate a spool ID with the brand prefix if the field is empty
    if (spoolIdInput && !spoolIdInput.value.trim()) {
        spoolIdInput.value = generateSpoolId(brandPrefix(brand));
    }

    if (isCatalog) {
        $("#catalog-results").innerHTML = "";
        $("#catalog-status").textContent = "";
        $("#catalog-search").value = "";
        searchCatalog("");
    }
}

$("#brand-select")?.addEventListener("change", updateBrandFlow);

let _catalogDebounce;
$("#catalog-search")?.addEventListener("input", () => {
    clearTimeout(_catalogDebounce);
    _catalogDebounce = setTimeout(() => {
        searchCatalog($("#catalog-search").value.trim());
    }, 250);
});

async function searchCatalog(query) {
    const resultsEl = $("#catalog-results");
    const status = $("#catalog-status");
    if (!currentCatalogBrand) return;
    status.textContent = "Searching…";
    try {
        const data = await api(`/catalogs/${encodeURIComponent(currentCatalogBrand)}?q=${encodeURIComponent(query)}`);
        currentCatalogResults = data.entries || [];
        renderCatalogResults();
        status.textContent = `${currentCatalogResults.length} result(s)`;
    } catch (err) {
        status.textContent = "Error: " + err.message;
        resultsEl.innerHTML = "";
    }
}

function renderCatalogResults() {
    const el = $("#catalog-results");
    if (!currentCatalogResults.length) {
        el.innerHTML = `<div class="empty-state" style="padding:0.75rem">No matches.</div>`;
        return;
    }
    el.innerHTML = currentCatalogResults.map((e) => `
        <div class="catalog-item" data-sku="${e.sku}" onclick="selectCatalogEntry('${e.sku}')">
            <span class="catalog-swatch" style="background:${e.color_hex || '#94a3b8'}"></span>
            <div>
                <div class="catalog-title">${e.brand} ${e.product_line || ""} ${e.material || ""}</div>
                <div class="catalog-meta">${e.color_name || "—"} · ${e.sku} · ${e.filament_kind || "Standard"} · ${e.weight_g ? e.weight_g + "g" : ""}</div>
            </div>
        </div>
    `).join("");
}

window.selectCatalogEntry = (sku) => {
    const entry = currentCatalogResults.find((e) => e.sku === sku);
    if (!entry) return;
    const form = $("#add-spool-form");
    const set = (name, value) => {
        const el = form.querySelector(`[name="${name}"]`);
        if (!el) return;
        if (el.tagName === "SELECT") el.value = value || "";
        else el.value = value == null ? "" : value;
    };
    set("spool_id", generateSpoolId(brandPrefix(entry.brand)));
    set("brand", entry.brand);
    set("product_line", entry.product_line || "");
    set("material", entry.material || "");
    set("filament_kind", entry.filament_kind || "Standard");
    set("color_name", entry.color_name || "");
    set("color_hex", entry.color_hex || "#4b5320");
    set("initial_net_weight_g", entry.initial_net_weight_g || entry.weight_g || 1000);
    showToast(`Filled from catalog: ${entry.sku}`, "success");
};

// --------------------------------------------------------------------------- //
// Pre-print blank label helpers
// --------------------------------------------------------------------------- //
function generateSpoolId(prefix = "FIL") {
    const today = new Date();
    const mm = String(today.getMonth() + 1).padStart(2, "0");
    const dd = String(today.getDate()).padStart(2, "0");
    const yy = String(today.getFullYear()).slice(-2);
    const rand = Math.floor(10 + Math.random() * 90); // 2 digits
    return `${prefix}-${mm}${dd}${yy}-${rand}`;
}
window.generateSpoolId = generateSpoolId;

$("#generate-id-btn")?.addEventListener("click", () => {
    const brand = $("#brand-select")?.value;
    const prefix = brand ? brandPrefix(brand) : "FIL";
    $("#preprint-spool-id").value = generateSpoolId(prefix);
    $("#preprint-status").textContent = "";
});

// --------------------------------------------------------------------------- //
// Add / edit inventory form
// --------------------------------------------------------------------------- //
function resetSpoolForm() {
    const form = $("#add-spool-form");
    if (!form) return;
    form.reset();
    form.dataset.mode = "add";
    form.dataset.editId = "";
    $("#spool-form-section-title").textContent = "Spool Details";
    $("#spool-form-submit-btn").textContent = "Save Inventory";
    const colorInput = form.querySelector('[name="color_hex"]');
    if (colorInput) colorInput.value = "#4b5320";
    const idInput = form.querySelector('[name="spool_id"]');
    if (idInput) idInput.disabled = false;

    // Reset brand-first flow
    const brandSelect = $("#brand-select");
    if (brandSelect) brandSelect.value = "";
    $("#catalog-picker-area")?.classList.add("hidden");
    $("#catalog-divider")?.classList.add("hidden");
    $("#catalog-results").innerHTML = "";
    $("#catalog-status").textContent = "";
    $("#catalog-search").value = "";
    $("#brand-prefix").value = "";
    currentCatalogBrand = "";
}
window.resetSpoolForm = resetSpoolForm;

async function setSpoolFormValues(spool) {
    const form = $("#add-spool-form");
    const set = (name, value) => {
        const el = form.querySelector(`[name="${name}"]`);
        if (!el) return;
        if (el.tagName === "SELECT") el.value = value || "";
        else el.value = value == null ? "" : value;
    };
    set("spool_id", spool.spool_id);
    set("brand", spool.brand);
    set("product_line", spool.product_line || "");
    set("material", spool.material);
    set("filament_kind", spool.filament_kind || "Standard");
    set("color_name", spool.color_name);
    set("color_hex", spool.color_hex || "#4b5320");
    set("initial_net_weight_g", spool.initial_net_weight_g);
    set("empty_spool_weight_g", spool.empty_spool_weight_g);
    set("location", spool.location || "Shelf");
    set("quantity", spool.qty || 1);
    set("purchase_price", spool.purchase_price || "");
    set("print_setting_id", spool.print_setting_id || "");
    set("gross_weight_g", "");

    // Sync shelf assignment fields if the spool is on a shelf.
    const shelfInfo = spool.shelf || await api(`/spools/${spool.spool_id}/shelf`).catch(() => null);
    const shelfSelect = form.querySelector('[name="shelf_id"]');
    if (shelfSelect && shelfInfo) {
        shelfSelect.value = String(shelfInfo.shelf_id || "");
        if (form.elements.row_ref) form.elements.row_ref.value = shelfInfo.row_ref || "";
        if (form.elements.slot_ref) form.elements.slot_ref.value = shelfInfo.slot_ref || "";
    } else if (shelfSelect) {
        shelfSelect.value = "";
        if (form.elements.row_ref) form.elements.row_ref.value = "";
        if (form.elements.slot_ref) form.elements.slot_ref.value = "";
    }

    // Sync the brand-first selector for edit mode
    const brandSelect = $("#brand-select");
    if (brandSelect) {
        const isCatalog = availableCatalogs.some((c) => c.brand === spool.brand);
        brandSelect.value = isCatalog ? spool.brand : "__generic__";
        updateBrandFlow();
        // Fix: updateBrandFlow() clears brand input for generic brands;
        // restore the saved brand and spool ID in edit mode.
        if (!isCatalog) {
            $("#spool-brand").value = spool.brand;
            const spoolIdInput = $("[name=spool_id]");
            if (spoolIdInput) spoolIdInput.value = spool.spool_id;
        }
    }

    form.dataset.mode = "edit";
    form.dataset.editId = spool.spool_id;
    $("#spool-form-section-title").textContent = "Edit Spool";
    $("#spool-form-submit-btn").textContent = "Save Changes";
    const idInput = form.querySelector('[name="spool_id"]');
    if (idInput) idInput.disabled = true;
}

window.openEditSpoolModal = async (spoolId) => {
    const spool = allSpools.find((s) => s.spool_id === spoolId);
    if (!spool) return;
    await setSpoolFormValues(spool);
    openModal("add-inventory-modal");
};

$("#add-spool-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const form = e.target;
    const fd = new FormData(form);
    const payload = Object.fromEntries(fd.entries());
    const isEdit = form.dataset.mode === "edit";
    const editId = form.dataset.editId;

    if (isEdit) {
        delete payload.spool_id;
    }
    ["initial_net_weight_g", "empty_spool_weight_g", "gross_weight_g"].forEach((k) => {
        if (payload[k] === "") delete payload[k];
        else             payload[k] = parseFloat(payload[k]);
    });
    if (payload.purchase_price === "") delete payload.purchase_price;
    else if (payload.purchase_price) payload.purchase_price = parseFloat(payload.purchase_price);
    if (payload.print_setting_id === "") delete payload.print_setting_id;
    else payload.print_setting_id = parseInt(payload.print_setting_id, 10);
    if (payload.product_line === "") delete payload.product_line;

    // Normalize quantity → qty for both add and edit
    if (payload.quantity !== undefined) {
        payload.qty = parseInt(payload.quantity || "1", 10);
        delete payload.quantity;
    }

    // Shelf assignment fields are handled after the spool is created/updated.
    const shelfId = payload.shelf_id ? parseInt(payload.shelf_id, 10) : null;
    const rowRef = payload.row_ref?.trim() || null;
    const slotRef = payload.slot_ref?.trim() || null;
    delete payload.shelf_id;
    delete payload.row_ref;
    delete payload.slot_ref;

    try {
        if (isEdit) {
            await api(`/spools/${editId}`, { method: "PATCH", body: payload });
            if (shelfId) await window.assignSpoolToShelfFromForm?.(editId);
            showToast("Spool updated.", "success");
            closeModal("add-inventory-modal");
            loadDashboard();
            loadInventory();
            if (window.loadShelves) loadShelves();
            return;
        }

        const qty = parseInt(fd.get("quantity") || "1", 10);
        payload.qty = qty;
        delete payload.quantity;
        const created = await api("/spools", { method: "POST", body: payload });
        if (shelfId) await window.assignSpoolToShelfFromForm?.(created.spool_id);
        showToast(`${qty} spool(s) saved.`, "success");
        showAddSuccessActions(created);
        loadDashboard();
        loadInventory();
        if (window.loadPending) loadPending();
        if (window.loadShelves) loadShelves();
    } catch (err) { showToast(err.message, "error"); }
});

// --------------------------------------------------------------------------- //
// Post-save action popup for Add Inventory
// --------------------------------------------------------------------------- //
function showAddSuccessActions(spool) {
    const body = $("#add-success-body");
    if (!body) return;
    const ids = String(spool.spool_id).split(", ");
    const isMulti = ids.length > 1;
    body.innerHTML = `
        <p class="help-text">${isMulti ? ids.length + " spools" : ids[0]} saved.</p>
        <p class="help-text">${spool.brand} ${spool.product_line || ""} · ${spool.material} · ${spool.color_name}</p>
        ${isMulti ? `<p class="hint">IDs: ${ids.join(", ")}</p>` : ""}
        <div class="modal-footer" style="justify-content:center; flex-wrap:wrap; gap:0.5rem; padding-top:1rem;">
            <button type="button" class="btn btn-primary" id="add-success-print-btn">Print ${isMulti ? "All Labels" : "Label"}</button>
            <button type="button" class="btn btn-secondary" id="add-success-another-btn">Add Another</button>
            <button type="button" class="btn btn-ghost" id="add-success-close-btn">Close</button>
        </div>
    `;
    openModal("add-success-modal");

    body.querySelector("#add-success-print-btn")?.addEventListener("click", async () => {
        let ok = 0;
        let failed = [];
        for (const spoolId of ids) {
            try {
                const r = await api(`/print/${spoolId}`, { method: "POST" });
                if (r.ok) ok++;
                else failed.push(spoolId);
            } catch (err) { failed.push(spoolId); }
        }
        showToast(`Printed ${ok}/${ids.length} labels.${failed.length ? " Failed: " + failed.join(", ") : ""}`, failed.length ? "error" : "success");
    });

    body.querySelector("#add-success-another-btn")?.addEventListener("click", () => {
        closeModal("add-success-modal");
        resetSpoolForm();
        $("#preprint-spool-id").value = "";
        $("#preprint-status").textContent = "";
    });

    body.querySelector("#add-success-close-btn")?.addEventListener("click", () => {
        closeModal("add-success-modal");
        closeModal("add-inventory-modal");
        resetSpoolForm();
        $("#preprint-spool-id").value = "";
        $("#preprint-status").textContent = "";
    });
}

// --------------------------------------------------------------------------- //
// Spool actions modal
// --------------------------------------------------------------------------- //
window.openSpoolModal = async (spoolId) => {
    const spool = allSpools.find((s) => s.spool_id === spoolId);
    if (!spool) return;
    
    // Fetch shelf info for this spool
    let shelfInfo = null;
    try {
        shelfInfo = await api(`/spools/${spoolId}/shelf`);
    } catch (e) {
        // Not on any shelf
    }
    
    const title = $("#modal-title");
    if (title) title.textContent = spool.spool_id;
    const body = $("#modal-body");
    
    const pct = spool.percent_remaining ?? 0;
    const barClass = pct <= 10 ? "critical" : pct <= 25 ? "low" : "";
    const swatch = spool.color_hex || "#94a3b8";
    
    // Build shelf/location HTML
    let locationHtml = "";
    if (shelfInfo) {
        const position = [shelfInfo.row_ref, shelfInfo.slot_ref].filter(Boolean).join(" / ");
        locationHtml = `
            <div class="spool-modal-location">
                <span class="location-icon">📍</span>
                <div>
                    <p class="location-name">${shelfInfo.name}</p>
                    ${position ? `<p class="location-detail">${position}</p>` : ""}
                </div>
            </div>`;
    } else {
        locationHtml = `
            <div class="spool-modal-location">
                <span class="location-icon">📍</span>
                <div>
                    <p class="location-name">${spool.location || "Shelf"}</p>
                </div>
            </div>`;
    }
    
    body.innerHTML = `
        <div class="spool-modal-header">
            <center><span class="spool-modal-swatch" style="background:${swatch}"></span></center>
            <center><p class="spool-modal-brand">${spool.brand} ${spool.product_line || ""}</p></center>
            <center><p class="spool-modal-material">${spool.material} · ${spool.filament_kind || "Standard"}</p></center>
            <center><p class="spool-modal-color">${spool.color_name}</p></center>
            <center><p class="spool-modal-id">${spool.spool_id}</p></center>
        </div>
        ${locationHtml}
        <div class="spool-modal-remaining">
            <p class="remaining-text">${fmt(spool.current_net_weight_g)}g remaining</p>
            <div class="progress-bar-sm"><div class="${barClass}" style="width:${pct}%"></div></div>
            <p class="remaining-detail">${pct}% · ${fmt(spool.current_net_weight_g)}g / ${spool.initial_net_weight_g}g</p>
        </div>
        <hr class="divider">

        <button class="btn btn-secondary" id="edit-spool-btn">Edit Spool</button>

        <hr class="divider">

        <p class="eyebrow">Log Print Usage</p>
        <form id="usage-form" class="form-grid">
            <label class="form-field">
                <span class="label-text">Weight Used (g)</span>
                <input type="number" step="0.01" name="weight_used_g" required>
            </label>
            <label class="form-field">
                <span class="label-text">Project Name</span>
                <input name="project_name" placeholder="Iron Man Helmet">
            </label>
            <div class="form-field full-width">
                <button type="submit" class="btn btn-primary">Deduct</button>
            </div>
        </form>

        <hr class="divider">
        <p class="eyebrow">Manual Reweigh</p>
        <form id="reweigh-form">
            <label class="form-field">
                <span class="label-text">New Gross Weight (g)</span>
                <input type="number" step="0.01" name="new_gross_weight_g" required>
            </label>
            <button type="submit" class="btn btn-secondary">Update</button>
        </form>

        <hr class="divider">
        <p class="eyebrow">Label</p>
        <button class="btn btn-secondary" id="print-spool-btn">Print Label</button>

        <hr class="divider">
        <button class="btn btn-danger" id="delete-spool-btn">Archive Spool</button>
    `;
    openModal("spool-modal");

    body.querySelector("#edit-spool-btn").addEventListener("click", () => {
        closeModal("spool-modal");
        openEditSpoolModal(spoolId);
    });

    body.querySelector("#usage-form").addEventListener("submit", async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        try {
            await api(`/spools/${spoolId}/usage`, {
                method: "POST",
                body: {
                    weight_used_g: parseFloat(fd.get("weight_used_g")),
                    project_name: fd.get("project_name") || null,
                },
            });
            showToast("Usage logged.", "success");
            await Promise.all([loadDashboard(), loadInventory()]);
            closeModal("spool-modal");
        } catch (err) { showToast(err.message, "error"); }
    });

    body.querySelector("#reweigh-form").addEventListener("submit", async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        try {
            await api(`/spools/${spoolId}/reweigh`, {
                method: "POST",
                body: { new_gross_weight_g: parseFloat(fd.get("new_gross_weight_g")) },
            });
            showToast("Spool reweighed.", "success");
            await Promise.all([loadDashboard(), loadInventory()]);
            closeModal("spool-modal");
        } catch (err) { showToast(err.message, "error"); }
    });

    body.querySelector("#print-spool-btn").addEventListener("click", async () => {
        try {
            const r = await api(`/print/${spoolId}`, { method: "POST" });
            showToast(r.ok ? "Label sent to printer." : "Print failed.", r.ok ? "success" : "error");
        } catch (err) { showToast(err.message, "error"); }
    });

    body.querySelector("#delete-spool-btn").addEventListener("click", async () => {
        if (!confirm(`Archive ${spoolId}? You can restore it later from the Archive page.`)) return;
        try {
            await api(`/spools/${spoolId}`, { method: "DELETE" });
            showToast("Spool archived.", "success");
            await Promise.all([loadDashboard(), loadInventory()]);
            closeModal("spool-modal");
        } catch (err) { showToast(err.message, "error"); }
    });
};

window.printLabel = async (spoolId) => {
    try {
        const r = await api(`/print/${spoolId}`, { method: "POST" });
        showToast(r.ok ? "Label sent to printer." : "Print failed.", r.ok ? "success" : "error");
    } catch (e) { showToast(e.message, "error"); }
};

// --------------------------------------------------------------------------- //
// Archive page
// --------------------------------------------------------------------------- //
let archivedSpools = [];

async function loadArchive() {
    try {
        archivedSpools = await api("/spools?status=archived");
        renderArchive();
    } catch (e) {
        $("#archive-list").innerHTML = `<div class="empty-state">Error: ${e.message}</div>`;
    }
}
window.loadArchive = loadArchive;

function renderArchive() {
    const q = ($("#archive-filter")?.value || "").toLowerCase();
    const filtered = archivedSpools.filter((s) => {
        if (q) {
            const hay = `${s.spool_id} ${s.brand} ${s.product_line || ""} ${s.material} ${s.filament_kind || ""} ${s.color_name} ${s.location || ""}`.toLowerCase();
            if (!hay.includes(q)) return false;
        }
        return true;
    });

    const container = $("#archive-list");
    const empty = $("#archive-empty");
    if (!filtered.length) {
        container.innerHTML = "";
        empty?.classList.remove("hidden");
        return;
    }
    empty?.classList.add("hidden");

    container.innerHTML = `
    <div class="table-wrap">
    <table class="inventory-table"><thead><tr>
        <th>ID</th><th>Brand / Line / Material</th><th>Kind</th><th>Color</th>
        <th>Archived At</th><th>Remaining</th><th></th>
    </tr></thead><tbody>
    ${filtered.map((s) => {
        const pct = s.percent_remaining ?? 0;
        const swatch = s.color_hex || "#94a3b8";
        const line = s.product_line ? `${s.brand} ${s.product_line}` : s.brand;
        return `
        <tr>
            <td><strong>${s.spool_id}</strong></td>
            <td>${line}<br><span class="hint">${s.material}</span></td>
            <td>${s.filament_kind || "Standard"}</td>
            <td><span class="color-swatch" style="background:${swatch}" title="${s.color_name}"></span> ${s.color_name}</td>
            <td>${new Date(s.created_at).toLocaleDateString()}</td>
            <td><span class="hint">${fmt(s.current_net_weight_g)}g / ${s.initial_net_weight_g}g (${pct}%)</span></td>
            <td>
                <button class="btn btn-secondary" onclick="restoreSpool('${s.spool_id}')">Restore</button>
                <button class="btn btn-danger" onclick="permanentlyDeleteSpool('${s.spool_id}')">Delete</button>
            </td>
        </tr>`;
    }).join("")}
    </tbody></table>
    </div>`;
}

window.restoreSpool = async (spoolId) => {
    if (!confirm(`Restore ${spoolId} to active inventory?`)) return;
    try {
        await api(`/spools/${spoolId}/restore`, { method: "POST" });
        showToast("Spool restored.", "success");
        await Promise.all([loadArchive(), loadInventory(), loadDashboard()]);
    } catch (err) { showToast(err.message, "error"); }
};

window.permanentlyDeleteSpool = async (spoolId) => {
    if (!confirm(`Permanently delete ${spoolId}? This cannot be undone.`)) return;
    try {
        await api(`/spools/${spoolId}/permanent`, { method: "DELETE" });
        showToast("Spool permanently deleted.", "success");
        await loadArchive();
    } catch (err) { showToast(err.message, "error"); }
};

$("#archive-filter")?.addEventListener("input", renderArchive);
$("#refresh-archive")?.addEventListener("click", loadArchive);

// --------------------------------------------------------------------------- //
// Init
// --------------------------------------------------------------------------- //
loadProductLineCatalog();
loadBrandCatalogs();
loadDashboard();
loadInventory();
loadArchive();
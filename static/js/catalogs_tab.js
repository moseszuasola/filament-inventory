/* catalogs_tab.js — Browse brand catalogs and add to inventory */

let catalogEntries = [];
let catalogBrands = [];
let catalogFilters = { brand: "", material: "", kind: "", query: "" };

async function loadCatalogs() {
    try {
        const data = await api("/catalogs");
        catalogBrands = data.catalogs || [];
        populateCatalogBrandSelect();
        $("#catalog-status").textContent = `${catalogBrands.length} brand catalogs available. Select one to browse.`;
    } catch (err) {
        console.error("Failed to load catalogs:", err);
        $("#catalog-status").textContent = "Error loading catalogs.";
    }
}

function populateCatalogBrandSelect() {
    const sel = $("#catalog-brand-select");
    if (!sel) return;
    sel.innerHTML = '<option value="">All brands</option>' +
        catalogBrands.map((b) => `<option value="${b.brand}">${b.brand} (${b.count})</option>`).join("");
}

async function fetchCatalogEntries(brand, query) {
    try {
        const url = query
            ? `/catalogs/${encodeURIComponent(brand)}?q=${encodeURIComponent(query)}`
            : `/catalogs/${encodeURIComponent(brand)}`;
        const data = await api(url);
        catalogEntries = data.entries || [];
        $("#catalog-status").textContent = `${catalogEntries.length} entries from ${brand}`;
        populateCatalogFilters();
        renderCatalogResults();
    } catch (err) {
        console.error("Failed to fetch catalog:", err);
        $("#catalog-status").textContent = "Error fetching catalog entries.";
    }
}

function populateCatalogFilters() {
    const matSel = $("#catalog-material-select");
    const kindSel = $("#catalog-kind-select");
    if (!matSel || !kindSel) return;

    const materials = Array.from(new Set(catalogEntries.map((e) => e.material).filter(Boolean))).sort();
    const kinds = Array.from(new Set(catalogEntries.map((e) => e.filament_kind).filter(Boolean))).sort();

    const currentMat = matSel.value;
    const currentKind = kindSel.value;

    matSel.innerHTML = '<option value="">All materials</option>' + materials.map((m) => `<option value="${m}">${m}</option>`).join("");
    kindSel.innerHTML = '<option value="">All kinds</option>' + kinds.map((k) => `<option value="${k}">${k}</option>`).join("");

    if (materials.includes(currentMat)) matSel.value = currentMat;
    if (kinds.includes(currentKind)) kindSel.value = currentKind;
}

function renderCatalogResults() {
    const container = $("#catalog-results-grid");
    const empty = $("#catalog-empty");
    if (!container) return;

    let filtered = catalogEntries;
    if (catalogFilters.material) filtered = filtered.filter((e) => e.material === catalogFilters.material);
    if (catalogFilters.kind) filtered = filtered.filter((e) => e.filament_kind === catalogFilters.kind);
    if (catalogFilters.query) {
        const q = catalogFilters.query.toLowerCase();
        filtered = filtered.filter((e) => {
            const hay = `${e.sku || ""} ${e.color_name || ""} ${e.product_line || ""} ${e.material || ""}`.toLowerCase();
            return hay.includes(q);
        });
    }

    if (!filtered.length) {
        container.innerHTML = "";
        empty?.classList.remove("hidden");
        return;
    }
    empty?.classList.add("hidden");

    container.innerHTML = filtered.map((e) => {
        const swatch = e.color_hex || "#94a3b8";
        const weight = e.initial_net_weight_g || e.weight_g || 1000;
        return `
        <div class="catalog-card" data-sku="${e.sku}" data-brand="${e.brand}"
            style="border:1px solid #e2e8f0;border-radius:12px;padding:1rem;background:#fff;cursor:pointer;transition:border-color 0.15s;">
            <div style="display:flex;align-items:center;gap:0.75rem;margin-bottom:0.5rem;">
                <span class="color-swatch" style="width:28px;height:28px;border-radius:50%;background:${swatch};border:1px solid #e2e8f0;"></span>
                <div style="flex:1;min-width:0;">
                    <p style="margin:0;font-weight:600;font-size:0.9rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${e.brand} ${e.color_name}</p>
                    <p style="margin:0;color:#64748b;font-size:0.75rem;">${e.product_line || ''} ${e.material} · ${e.filament_kind || 'Standard'} · ${weight}g</p>
                </div>
            </div>
            <div style="display:flex;justify-content:space-between;align-items:center;">
                <span style="font-size:0.75rem;color:#94a3b8;">SKU: ${e.sku}</span>
                <button class="btn btn-primary" style="padding:4px 10px;font-size:0.75rem;"
                    onclick="event.stopPropagation(); addCatalogToInventory('${e.brand}', '${e.sku}')"
                >Add to Inventory</button>
            </div>
        </div>`;
    }).join("");

    container.querySelectorAll(".catalog-card").forEach((card) => {
        card.addEventListener("mouseenter", () => { card.style.borderColor = "#1a7f37"; });
        card.addEventListener("mouseleave", () => { card.style.borderColor = "#e2e8f0"; });
    });
}

async function addCatalogToInventory(brand, sku) {
    try {
        const entry = await api(`/catalogs/${encodeURIComponent(brand)}/${encodeURIComponent(sku)}`);
        if (!entry || entry.error) {
            showToast("Catalog entry not found.", "error");
            return;
        }
        // Open add inventory modal
        openModal("add-inventory-modal");
        // Wait for modal to render then populate
        await new Promise((r) => setTimeout(r, 100));
        const form = $("#add-spool-form");
        if (!form) return;

        // Reset and set to add mode
        if (window.resetSpoolForm) resetSpoolForm();
        form.dataset.mode = "add";
        form.dataset.editId = "";
        $("#spool-form-section-title").textContent = "Spool Details";
        $("#spool-form-submit-btn").textContent = "Save Inventory";
        const idInput = form.querySelector('[name="spool_id"]');
        if (idInput) idInput.disabled = false;

        // Set brand select
        const brandSelect = $("#brand-select");
        if (brandSelect) {
            const isCatalog = window.availableCatalogs?.some((c) => c.brand === entry.brand);
            brandSelect.value = isCatalog ? entry.brand : "__generic__";
            if (window.updateBrandFlow) updateBrandFlow();
        }

        // Fill form fields
        const set = (name, value) => {
            const el = form.querySelector(`[name="${name}"]`);
            if (!el) return;
            if (el.tagName === "SELECT") el.value = value || "";
            else el.value = value == null ? "" : value;
        };
        set("spool_id", window.generateSpoolId ? window.generateSpoolId(window.brandPrefix?.(entry.brand) || "FIL") : "");
        set("brand", entry.brand);
        set("product_line", entry.product_line || "");
        set("material", entry.material || "");
        set("filament_kind", entry.filament_kind || "Standard");
        set("color_name", entry.color_name || "");
        set("color_hex", entry.color_hex || "#4b5320");
        set("initial_net_weight_g", entry.initial_net_weight_g || entry.weight_g || 1000);
        set("empty_spool_weight_g", entry.empty_spool_weight_g || 200);
        set("location", "Shelf");
        set("quantity", 1);
        set("purchase_price", "");  // Catalog doesn't include price; user fills this in

        // Hide catalog picker area since we already picked
        $("#catalog-picker-area")?.classList.add("hidden");
        $("#catalog-divider")?.classList.add("hidden");

        showToast(`Pre-filled from ${entry.brand} ${entry.sku}. Review and save.`, "success");
    } catch (err) {
        showToast(err.message || "Failed to load catalog entry.", "error");
    }
}

// Event listeners
$("#catalog-brand-select")?.addEventListener("change", (e) => {
    catalogFilters.brand = e.target.value;
    if (catalogFilters.brand) {
        fetchCatalogEntries(catalogFilters.brand, catalogFilters.query);
    } else {
        catalogEntries = [];
        $("#catalog-status").textContent = "Select a brand to browse.";
        renderCatalogResults();
    }
});

$("#catalog-material-select")?.addEventListener("change", (e) => {
    catalogFilters.material = e.target.value;
    renderCatalogResults();
});

$("#catalog-kind-select")?.addEventListener("change", (e) => {
    catalogFilters.kind = e.target.value;
    renderCatalogResults();
});

$("#catalog-search-input")?.addEventListener("input", (e) => {
    catalogFilters.query = e.target.value;
    if (catalogFilters.brand) {
        // Debounce catalog API search
        clearTimeout(window._catalogSearchDebounce);
        window._catalogSearchDebounce = setTimeout(() => {
            fetchCatalogEntries(catalogFilters.brand, catalogFilters.query);
        }, 400);
    } else {
        renderCatalogResults();
    }
});

window.loadCatalogs = loadCatalogs;
window.addCatalogToInventory = addCatalogToInventory;

/* batch_scanner.js — Batch add workflow: create spools directly, print labels at the end */

const BATCH_PREFIXES = {
  Polymaker: "PM",
};

let batchCreatedIds = [];
let batchApproved = [];
let currentBatchId = "";
let lastBatchScanData = null;
let currentBatchCatalogResults = [];
let batchFillMethod = "ai";

function batchPrefix(brand) {
  return BATCH_PREFIXES[brand] || brand.slice(0, 2).toUpperCase() || "FIL";
}

window.loadBatchBrands = async () => {
  const select = $("#batch-brand-select");
  if (!select) return;
  try {
    const data = await api("/catalogs");
    const catalogs = data.catalogs || [];
    select.innerHTML =
      `<option value="" disabled selected>Select brand…</option>` +
      catalogs.map((c) => `<option value="${c.brand}">${c.brand} (catalog)</option>`).join("") +
      `<option value="__generic__">Other / Generic</option>`;
  } catch (err) {
    console.error("Failed to load batch brands:", err);
  }
  updateBatchPrefix();
};

$("#batch-brand-select")?.addEventListener("change", updateBatchPrefix);
$("#batch-step1-fill-method")?.addEventListener("change", () => {
  batchFillMethod = $("#batch-step1-fill-method").value;
});

function updateBatchPrefix() {
  const brand = $("#batch-brand-select")?.value;
  const prefix = batchPrefix(brand === "__generic__" ? "" : brand);
  $("#batch-prefix").value = prefix;
}

function generateLocalId(prefix) {
  const today = new Date();
  const mm = String(today.getMonth() + 1).padStart(2, "0");
  const dd = String(today.getDate()).padStart(2, "0");
  const yy = String(today.getFullYear()).slice(-2);
  const rand = Math.floor(10 + Math.random() * 90);
  return `${prefix}-${mm}${dd}${yy}-${rand}`;
}

$("#batch-print-btn")?.addEventListener("click", async () => {
  const brand = $("#batch-brand-select").value;
  const quantity = parseInt($("#batch-quantity").value, 10);
  const prefix = $("#batch-prefix").value;
  const status = $("#batch-print-status");
  batchFillMethod = $("#batch-step1-fill-method").value;

  if (!brand || quantity < 1 || quantity > 50) {
    status.textContent = "Select a brand and quantity between 1 and 50.";
    return;
  }
  status.textContent = "Reserving spool IDs…";

  try {
    const result = await api("/spools/batch-pending", {
      method: "POST",
      body: { quantity, prefix, print_labels: false },
    });
    batchCreatedIds = result.created || [];
    batchApproved = [];
    status.textContent = `Reserved ${batchCreatedIds.length} IDs. Fill each spool in Step 2; labels print in Step 3.`;

    showBatchStep(2);
    syncFillMethodPanels();
    loadBatchPendingSelect();
  } catch (err) {
    status.textContent = "Error: " + err.message;
  }
});

async function populateBatchShelfSelects() {
  try {
    const shelves = await api("/shelves");
    const shelfSelect = $("#batch-scan-shelf-select");
    if (shelfSelect) {
      const current = shelfSelect.value;
      shelfSelect.innerHTML =
        `<option value="">— No shelf —</option>` +
        shelves.map((s) => `<option value="${s.shelf_id}">${s.name}</option>`).join("");
      if (shelves.some((s) => String(s.shelf_id) === current)) shelfSelect.value = current;
    }
  } catch (err) {
    console.error("Failed to load shelves for batch form:", err);
  }
}
window.populateBatchShelfSelects = populateBatchShelfSelects;

function showBatchStep(step) {
  $("#batch-step-1").classList.toggle("hidden", step !== 1);
  $("#batch-step-2").classList.toggle("hidden", step !== 2);
  $("#batch-step-3").classList.toggle("hidden", step !== 3);
  if (step === 2) populateBatchShelfSelects();
}

function loadBatchPendingSelect() {
  const select = $("#batch-pending-select");
  const remaining = batchCreatedIds.filter((id) => !batchApproved.includes(id));
  select.innerHTML =
    `<option value="" disabled ${currentBatchId ? "" : "selected"}>Select spool…</option>` +
    remaining.map((id) => `<option value="${id}" ${id === currentBatchId ? "selected" : ""}>${id}</option>`).join("");
  if (remaining.length === 0 && batchCreatedIds.length > 0) {
    showBatchSummary();
  }
}

function resetBatchScanFields() {
  lastBatchScanData = null;
  $("#batch-scan-file").value = "";
  $("#batch-scan-result").textContent = "";
  $("#batch-scan-brand").value = "";
  $("#batch-scan-material").value = "";
  $("#batch-scan-product-line").value = "";
  $("#batch-scan-kind").value = "Standard";
  $("#batch-scan-color").value = "";
  $("#batch-scan-color-hex").value = "#4b5320";
  $("#batch-scan-weight").value = "";
  $("#batch-scan-empty-weight").value = "";
  $("#batch-scan-location").value = "Shelf";
  $("#batch-scan-shelf-select").value = "";
  $("#batch-scan-row").value = "";
  $("#batch-scan-slot").value = "";
  $("#batch-catalog-search").value = "";
  $("#batch-catalog-results").innerHTML = "";
  $("#batch-catalog-status").textContent = "";
  $("#batch-scan-fields").classList.add("hidden");
}
window.resetBatchScanFields = resetBatchScanFields;

$("#batch-pending-select")?.addEventListener("change", () => {
  currentBatchId = $("#batch-pending-select").value;
  resetBatchScanFields();
});

function syncFillMethodPanels() {
  $("#batch-ai-panel")?.classList.toggle("hidden", batchFillMethod !== "ai");
  $("#batch-catalog-panel")?.classList.toggle("hidden", batchFillMethod !== "catalog");
  $("#batch-manual-panel")?.classList.toggle("hidden", batchFillMethod !== "manual");
  $("#batch-scan-fields")?.classList.add("hidden");
}

let _batchCatalogDebounce;
$("#batch-catalog-search")?.addEventListener("input", () => {
  clearTimeout(_batchCatalogDebounce);
  _batchCatalogDebounce = setTimeout(() => {
    searchBatchCatalog($("#batch-catalog-search").value.trim());
  }, 250);
});

async function searchBatchCatalog(query) {
  const resultsEl = $("#batch-catalog-results");
  const status = $("#batch-catalog-status");
  const brand = $("#batch-brand-select")?.value;
  if (!brand || brand === "__generic__") {
    status.textContent = "Select a catalog brand in Step 1.";
    resultsEl.innerHTML = "";
    currentBatchCatalogResults = [];
    return;
  }
  status.textContent = "Searching…";
  try {
    const data = await api(`/catalogs/${encodeURIComponent(brand)}?q=${encodeURIComponent(query)}`);
    currentBatchCatalogResults = data.entries || [];
    renderBatchCatalogResults();
    status.textContent = `${currentBatchCatalogResults.length} result(s)`;
  } catch (err) {
    status.textContent = "Error: " + err.message;
    resultsEl.innerHTML = "";
  }
}

function renderBatchCatalogResults() {
  const el = $("#batch-catalog-results");
  if (!currentBatchCatalogResults.length) {
    el.innerHTML = `<div class="empty-state" style="padding:0.75rem">No matches.</div>`;
    return;
  }
  el.innerHTML = currentBatchCatalogResults.map((e) => `
    <div class="catalog-item" data-sku="${e.sku}" onclick="selectBatchCatalogEntry('${e.sku}')">
      <span class="catalog-swatch" style="background:${e.color_hex || '#94a3b8'}"></span>
      <div>
        <div class="catalog-title">${e.brand} ${e.product_line || ""} ${e.material || ""}</div>
        <div class="catalog-meta">${e.color_name || "—"} · ${e.sku} · ${e.filament_kind || "Standard"} · ${e.weight_g ? e.weight_g + "g" : ""}</div>
      </div>
    </div>
  `).join("");
}

window.selectBatchCatalogEntry = (sku) => {
  const entry = currentBatchCatalogResults.find((e) => e.sku === sku);
  if (!entry) return;
  lastBatchScanData = { ...entry, initial_net_weight_g: entry.weight_g || entry.initial_net_weight_g || 1000 };
  $("#batch-scan-brand").value = entry.brand || "";
  $("#batch-scan-material").value = entry.material || "";
  $("#batch-scan-product-line").value = entry.product_line || "";
  $("#batch-scan-kind").value = entry.filament_kind || "Standard";
  $("#batch-scan-color").value = entry.color_name || "";
  $("#batch-scan-color-hex").value = entry.color_hex || "#4b5320";
  $("#batch-scan-weight").value = entry.weight_g || entry.initial_net_weight_g || "";
  $("#batch-scan-fields").classList.remove("hidden");
  showToast(`Filled from catalog: ${entry.sku}`, "success");
};

$("#batch-scan-btn")?.addEventListener("click", async () => {
  const fileInput = $("#batch-scan-file");
  const select = $("#batch-pending-select");
  const resultBox = $("#batch-scan-result");
  const fields = $("#batch-scan-fields");

  currentBatchId = select.value;
  if (!currentBatchId) {
    showToast("Select a spool first.", "error");
    return;
  }
  if (!fileInput.files.length) {
    showToast("Choose a label photo.", "error");
    return;
  }

  resultBox.textContent = "Extracting…";
  fields.classList.add("hidden");
  try {
    const fd = new FormData();
    fd.append("image", fileInput.files[0]);
    const res = await fetch(API + "/ai/extract", { method: "POST", body: fd });
    const data = await res.json();
    resultBox.textContent = JSON.stringify(data, null, 2);

    if (!res.ok) {
      showToast(data.error || "AI extract failed", "error");
      return;
    }

    lastBatchScanData = data;
    $("#batch-scan-brand").value = data.brand || "";
    $("#batch-scan-material").value = data.material || "";
    $("#batch-scan-product-line").value = data.product_line || "";
    $("#batch-scan-kind").value = data.filament_kind || "Standard";
    $("#batch-scan-color").value = data.color_name || "";
    $("#batch-scan-color-hex").value = data.color_hex || "#4b5320";
    $("#batch-scan-weight").value = data.initial_net_weight_g || "";
    $("#batch-scan-empty-weight").value = data.empty_spool_weight_g || "";
    fields.classList.remove("hidden");

    if (data._catalog_match) {
      showToast(`Catalog match: ${data.brand} ${data.sku}`, "success");
    }
  } catch (err) {
    resultBox.textContent = "Error: " + err.message;
    showToast(err.message, "error");
  }
});

$("#batch-approve-btn")?.addEventListener("click", async () => {
  if (!currentBatchId) return;
  const data = lastBatchScanData || {};
  const payload = {
    spool_id: currentBatchId,
    brand: data.brand || $("#batch-scan-brand").value,
    material: data.material || $("#batch-scan-material").value,
    color_name: data.color_name || $("#batch-scan-color").value,
    initial_net_weight_g: parseFloat($("#batch-scan-weight").value) || data.initial_net_weight_g,
    color_hex: $("#batch-scan-color-hex").value || data.color_hex,
    filament_kind: $("#batch-scan-kind").value || data.filament_kind || "Standard",
    product_line: $("#batch-scan-product-line").value || data.product_line || null,
    empty_spool_weight_g: $("#batch-scan-empty-weight").value ? parseFloat($("#batch-scan-empty-weight").value) : data.empty_spool_weight_g,
    location: $("#batch-scan-location").value || "Shelf",
  };

  if (!payload.brand || !payload.material || !payload.color_name || !payload.initial_net_weight_g) {
    showToast("Brand, material, color, and net weight are required.", "error");
    return;
  }

  try {
    await api("/spools", { method: "POST", body: payload });
    // Assign to shelf if selected
    const batchShelfSelect = $("#batch-scan-shelf-select");
    if (batchShelfSelect && batchShelfSelect.value) {
      const shelfId = parseInt(batchShelfSelect.value, 10);
      const rowRef = $("#batch-scan-row")?.value?.trim() || null;
      const slotRef = $("#batch-scan-slot")?.value?.trim() || null;
      try {
        await api(`/shelves/${shelfId}/spools/${currentBatchId}`, {
          method: "POST",
          body: { row_ref: rowRef, slot_ref: slotRef },
        });
        // sync location field
        const shelves = await api("/shelves");
        const shelf = shelves.find((s) => String(s.shelf_id) === String(shelfId));
        const name = shelf?.name || "";
        const pos = [rowRef, slotRef].filter(Boolean).join(" ");
        const loc = [name, pos].filter(Boolean).join(" ");
        if (loc) {
          await api(`/spools/${currentBatchId}/location`, { method: "PATCH", body: { location: loc } });
          $("#batch-scan-location").value = loc;
        }
      } catch (err) {
        console.error("Batch shelf assignment failed:", err);
      }
    }
    batchApproved.push(currentBatchId);
    showToast(`${currentBatchId} added to inventory.`, "success");
    resetBatchScanFields();
    loadBatchPendingSelect();
    if (window.loadDashboard) loadDashboard();
    if (window.loadInventory) loadInventory();
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("#batch-skip-btn")?.addEventListener("click", async () => {
  if (!currentBatchId) return;
  // Skipping leaves an empty ID behind. Remove it so we don't create incomplete records.
  try {
    await api(`/pending-spools/${currentBatchId}`, { method: "DELETE" });
  } catch {
    // Ignore errors; the ID may already be gone.
  }
  batchApproved.push(currentBatchId); // mark as handled so it doesn't reappear
  resetBatchScanFields();
  loadBatchPendingSelect();
});

function showBatchSummary() {
  const summary = $("#batch-summary");
  summary.innerHTML = `
    <p><strong>${batchApproved.length}</strong> spools added to inventory.</p>
    <p class="hint">Skipped IDs were deleted to avoid incomplete records.</p>
    <p class="hint">Click "Print All Labels" below to print final labels with ID, brand, material, and color.</p>
  `;
  showBatchStep(3);
  $("#batch-print-approved-btn")?.addEventListener("click", printApprovedBatchLabels);
}

async function printApprovedBatchLabels() {
  const progress = $("#batch-print-progress");
  if (!batchApproved.length) {
    progress.textContent = "No spools to print.";
    return;
  }
  progress.textContent = "Printing…";
  let ok = 0;
  let failed = [];
  for (const spoolId of batchApproved) {
    try {
      const r = await api(`/print/${spoolId}`, { method: "POST" });
      if (r.ok) ok++;
      else failed.push(spoolId);
    } catch (err) {
      failed.push(spoolId);
    }
  }
  progress.textContent = `Printed ${ok} of ${batchApproved.length} labels.${failed.length ? " Failed: " + failed.join(", ") : ""}`;
  showToast(`Batch print complete: ${ok} OK${failed.length ? ", " + failed.length + " failed" : ""}`, failed.length ? "error" : "success");
}

window.batchReset = () => {
  batchCreatedIds = [];
  batchApproved = [];
  currentBatchId = "";
  lastBatchScanData = null;
  currentBatchCatalogResults = [];
  batchFillMethod = "ai";
  $("#batch-brand-select").value = "";
  $("#batch-quantity").value = "5";
  $("#batch-prefix").value = "FIL";
  $("#batch-step1-fill-method").value = "ai";
  $("#batch-print-status").textContent = "";
  $("#batch-pending-select").innerHTML = "";
  $("#batch-scan-file").value = "";
  $("#batch-scan-result").textContent = "";
  $("#batch-catalog-search").value = "";
  $("#batch-catalog-results").innerHTML = "";
  $("#batch-catalog-status").textContent = "";
  $("#batch-scan-fields").classList.add("hidden");
  $("#batch-scan-shelf-select").value = "";
  $("#batch-scan-row").value = "";
  $("#batch-scan-slot").value = "";
  $("#batch-print-progress").textContent = "";
  showBatchStep(1);
};

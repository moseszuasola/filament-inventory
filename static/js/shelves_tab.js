/* shelves_tab.js — Shelves management, spool assignment, QR scan, detail view */

let allShelves = [];
let allSpoolsForShelves = [];
let currentShelfId = null;
let currentShelfSpools = [];

async function loadShelves() {
    try {
        [allShelves, allSpoolsForShelves] = await Promise.all([
            api("/shelves"),
            api("/spools?status=active"),
        ]);
        renderShelves();
    } catch (e) {
        $("#shelves-list").innerHTML = `<div class="empty-state">Error: ${e.message}</div>`;
    }
}
window.loadShelves = loadShelves;

function renderShelves() {
    const q = ($("#shelves-filter")?.value || "").toLowerCase();
    const filtered = allShelves.filter((s) => {
        const hay = `${s.name} ${s.description || ""}`.toLowerCase();
        return !q || hay.includes(q);
    });

    const container = $("#shelves-list");
    const empty = $("#shelves-empty");
    if (!filtered.length) {
        container.innerHTML = "";
        empty?.classList.remove("hidden");
        return;
    }
    empty?.classList.add("hidden");

    container.innerHTML = `
    <div class="table-wrap">
    <table class="inventory-table"><thead><tr>
        <th>Shelf</th><th>Description</th><th>Spools</th><th></th>
    </tr></thead><tbody>
    ${filtered.map((s) => `
        <tr>
            <td><strong>${s.name}</strong></td>
            <td>${s.description || "—"}</td>
            <td>${s.spool_count || 0}</td>
            <td>
                <button class="btn btn-secondary" onclick="openShelfDetail(${s.shelf_id})">View</button>
                <button class="btn btn-secondary" onclick="printShelfQR(${s.shelf_id})">Print QR</button>
                <button class="btn btn-secondary" onclick="editShelf(${s.shelf_id})">Edit</button>
                <button class="btn btn-danger" onclick="deleteShelf(${s.shelf_id})">Delete</button>
            </td>
        </tr>`).join("")}
    </tbody></table>
    </div>`;
}

$("#shelves-filter")?.addEventListener("input", renderShelves);
$("#refresh-shelves")?.addEventListener("click", loadShelves);
$("#open-add-shelf")?.addEventListener("click", () => {
    const form = $("#shelf-form");
    if (form) form.reset();
    $("#shelf-id").value = "";
    $("#shelf-modal-title").textContent = "Add Shelf";
    openModal("shelf-modal");
});

$("#shelf-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const payload = Object.fromEntries(fd.entries());
    const id = $("#shelf-id").value;
    try {
        if (id) {
            await api(`/shelves/${id}`, { method: "PATCH", body: payload });
            showToast("Shelf updated.", "success");
        } else {
            await api("/shelves", { method: "POST", body: payload });
            showToast("Shelf created.", "success");
        }
        closeModal("shelf-modal");
        await loadShelves();
        populateSpoolShelfSelects();
    } catch (err) {
        showToast(err.message, "error");
    }
});

window.editShelf = async (shelfId) => {
    const shelf = allShelves.find((s) => String(s.shelf_id) === String(shelfId));
    if (!shelf) return;
    $("#shelf-id").value = shelf.shelf_id;
    $("#shelf-name").value = shelf.name || "";
    $("#shelf-description").value = shelf.description || "";
    $("#shelf-modal-title").textContent = "Edit Shelf";
    openModal("shelf-modal");
};

window.deleteShelf = async (shelfId) => {
    const shelf = allShelves.find((s) => String(s.shelf_id) === String(shelfId));
    if (!shelf) return;
    if (!confirm(`Delete shelf "${shelf.name}"? Spools on it will keep their location text but will no longer be linked to this shelf.`)) return;
    try {
        await api(`/shelves/${shelfId}`, { method: "DELETE" });
        showToast("Shelf deleted.", "success");
        await loadShelves();
        populateSpoolShelfSelects();
    } catch (err) {
        showToast(err.message, "error");
    }
};

window.printShelfQR = async (shelfId) => {
    const shelf = allShelves.find((s) => String(s.shelf_id) === String(shelfId));
    if (!shelf) return;
    try {
        const r = await api(`/print/shelf/${encodeURIComponent(shelf.name)}`, { method: "POST" });
        showToast(`Shelf QR label printed: ${r.location}`, "success");
    } catch (err) {
        showToast(err.message, "error");
    }
};

window.openShelfDetailByName = async (name) => {
    try {
        const data = await api(`/shelves/by-name/${encodeURIComponent(name)}`);
        currentShelfId = data.shelf.shelf_id;
        currentShelfSpools = data.spools || [];
        renderShelfDetail(data.shelf, currentShelfSpools);
        openModal("shelf-detail-modal");
    } catch (err) {
        showToast(err.message, "error");
    }
};

window.openShelfDetail = async (shelfId) => {
    currentShelfId = shelfId;
    try {
        const data = await api(`/shelves/${shelfId}`);
        currentShelfSpools = data.spools || [];
        renderShelfDetail(data.shelf, currentShelfSpools);
        openModal("shelf-detail-modal");
    } catch (err) {
        showToast(err.message, "error");
    }
};

function renderShelfDetail(shelf, spools) {
    $("#shelf-detail-title").textContent = shelf.name;
    $("#shelf-detail-description").textContent = shelf.description || "No description.";
    $("#print-shelf-qr-btn")?.addEventListener("click", () => printShelfQR(shelf.shelf_id));

    const q = ($("#shelf-spools-filter")?.value || "").toLowerCase();
    const filtered = spools.filter((s) => {
        const hay = `${s.spool_id} ${s.brand} ${s.product_line || ""} ${s.material} ${s.color_name} ${s.row_ref || ""} ${s.slot_ref || ""}`.toLowerCase();
        return !q || hay.includes(q);
    });

    const container = $("#shelf-spools-list");
    const empty = $("#shelf-spools-empty");
    if (!filtered.length) {
        container.innerHTML = "";
        empty?.classList.remove("hidden");
    } else {
        empty?.classList.add("hidden");
        container.innerHTML = `
        <div class="table-wrap">
        <table class="inventory-table"><thead><tr>
            <th>Row</th><th>Slot</th><th>Spool</th><th>Brand / Material</th><th>Color</th><th></th>
        </tr></thead><tbody>
        ${filtered.map((s) => `
            <tr>
                <td>${s.row_ref || "—"}</td>
                <td>${s.slot_ref || "—"}</td>
                <td><strong>${s.spool_id}</strong></td>
                <td>${s.brand} ${s.product_line || ""}<br><span class="hint">${s.material}</span></td>
                <td><span class="color-swatch" style="background:${s.color_hex || '#94a3b8'}" title="${s.color_name}"></span> ${s.color_name}</td>
                <td><button class="btn btn-danger" onclick="removeSpoolFromShelf('${s.spool_id}', ${shelf.shelf_id})">Remove</button></td>
            </tr>`).join("")}
        </tbody></table>
        </div>`;
    }

    // Populate assign-spool dropdown with spools not already on this shelf.
    const assignedIds = new Set(spools.map((s) => s.spool_id));
    const available = allSpoolsForShelves.filter((s) => !assignedIds.has(s.spool_id));
    const select = $("#assign-spool-select");
    select.innerHTML =
        `<option value="" disabled selected>Select spool…</option>` +
        available.map((s) => `<option value="${s.spool_id}">${s.spool_id} · ${s.brand} ${s.material} · ${s.color_name}</option>`).join("");
}

$("#shelf-spools-filter")?.addEventListener("input", () => {
    if (currentShelfId) {
        const shelf = allShelves.find((s) => String(s.shelf_id) === String(currentShelfId));
        if (shelf) renderShelfDetail(shelf, currentShelfSpools);
    }
});

$("#assign-spool-btn")?.addEventListener("click", async () => {
    const select = $("#assign-spool-select");
    const spoolId = select.value;
    if (!spoolId || !currentShelfId) return;
    const rowRef = $("#assign-row").value.trim() || null;
    const slotRef = $("#assign-slot").value.trim() || null;
    try {
        await api(`/shelves/${currentShelfId}/spools/${spoolId}`, {
            method: "POST",
            body: { row_ref: rowRef, slot_ref: slotRef },
        });
        showToast(`${spoolId} assigned to shelf.`, "success");
        $("#assign-row").value = "";
        $("#assign-slot").value = "";
        select.value = "";
        await openShelfDetail(currentShelfId);
        if (window.loadInventory) loadInventory();
    } catch (err) {
        showToast(err.message, "error");
    }
});

window.removeSpoolFromShelf = async (spoolId, shelfId) => {
    if (!confirm(`Remove ${spoolId} from this shelf?`)) return;
    try {
        await api(`/shelves/${shelfId}/spools/${spoolId}`, { method: "DELETE" });
        showToast(`${spoolId} removed from shelf.`, "success");
        await openShelfDetail(shelfId);
        if (window.loadInventory) loadInventory();
    } catch (err) {
        showToast(err.message, "error");
    }
};

// Populate shelf selects in the Add/Edit spool form and batch scanner.
async function populateSpoolShelfSelects() {
    try {
        const shelves = await api("/shelves");
        const shelfSelect = $("#spool-shelf-select");
        if (shelfSelect) {
            const current = shelfSelect.value;
            shelfSelect.innerHTML =
                `<option value="">— No shelf —</option>` +
                shelves.map((s) => `<option value="${s.shelf_id}">${s.name}</option>`).join("");
            if (shelves.some((s) => String(s.shelf_id) === current)) shelfSelect.value = current;
        }
    } catch (err) {
        console.error("Failed to load shelves for spool form:", err);
    }
}
window.populateSpoolShelfSelects = populateSpoolShelfSelects;

// After a spool is saved, handle shelf assignment from the form fields.
window.assignSpoolToShelfFromForm = async (spoolId) => {
    const shelfSelect = $("#spool-shelf-select");
    const rowInput = $("#spool-row");
    const slotInput = $("#spool-slot");
    const locationInput = $("#spool-location");
    if (!shelfSelect || !shelfSelect.value) return;

    const shelfId = parseInt(shelfSelect.value, 10);
    const rowRef = rowInput?.value.trim() || null;
    const slotRef = slotInput?.value.trim() || null;

    try {
        await api(`/shelves/${shelfId}/spools/${spoolId}`, {
            method: "POST",
            body: { row_ref: rowRef, slot_ref: slotRef },
        });
        // Keep location in sync.
        const shelf = allShelves.find((s) => String(s.shelf_id) === String(shelfId));
        const name = shelf?.name || "";
        const position = [rowRef, slotRef].filter(Boolean).join(" ");
        const location = [name, position].filter(Boolean).join(" ");
        if (locationInput) locationInput.value = location;
        await api(`/spools/${spoolId}/location`, { method: "PATCH", body: { location } });
    } catch (err) {
        console.error("Shelf assignment failed:", err);
        showToast(err.message, "error");
    }
};

loadShelves();

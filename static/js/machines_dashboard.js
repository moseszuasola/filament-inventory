/* machines_dashboard.js — Printer fleet cards on Dashboard */

let allMachines = [];
let allSpoolsForSlots = [];
let slotAssignMachineId = null;
let slotAssignSlotNumber = null;
let slotFilterBrand = "";
let slotFilterMaterial = "";
let slotFilterQuery = "";

async function loadMachines() {
    try {
        allMachines = await api("/machines");
        renderMachines();
    } catch (err) {
        console.error("Failed to load machines:", err);
        $("#machines-grid").innerHTML = '<div class="empty-state">Error loading printers.</div>';
    }
}

function renderMachines() {
    const container = $("#machines-grid");
    if (!allMachines.length) {
        container.innerHTML = '<p class="hint">No printers configured yet. Click "Add Printer" to get started.</p>';
        return;
    }
    container.innerHTML = allMachines.map((m) => {
        const slotsHtml = (m.slots_data || []).map((slot) => {
            const s = slot;
            const hasSpool = !!s.spool_id;
            const swatch = s.color_hex || "#94a3b8";
            const pct = s.initial_net_weight_g && s.current_net_weight_g
                ? Math.round((s.current_net_weight_g / s.initial_net_weight_g) * 100)
                : 0;
            const barClass = pct <= 10 ? "critical" : pct <= 25 ? "low" : "";
            return `
            <div style="border:1px solid #e2e8f0;border-radius:8px;padding:0.5rem;background:#f8fafc;cursor:pointer;display:flex;flex-direction:column;height:100%;min-width:0;"
                onclick="openSlotAssign(${m.machine_id}, ${s.slot_number})"
            >
                <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:0.25rem;">
                    <span style="font-size:0.75rem;font-weight:600;color:#64748b;">Slot ${s.slot_number}</span>
                    ${hasSpool ? `<span style="font-size:0.7rem;color:#1a7f37;font-weight:600;">${pct}%</span>` : ''}
                </div>
                ${hasSpool ? `
                <div style="display:flex;align-items:center;gap:0.4rem;">
                    <span class="color-swatch" style="width:14px;height:14px;border-radius:50%;background:${swatch};"></span>
                    <span style="font-size:0.8rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${s.brand || ''} ${s.color_name || ''}</span>
                </div>
                <div class="progress-bar-sm" style="margin-top:0.25rem;">
                    <div class="${barClass}" style="width:${pct}%"></div>
                </div>
                ${s.home_location ? `<div style="margin-top:0.25rem;font-size:0.7rem;color:#64748b;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;" title="${s.home_location}"><span style="opacity:0.7;">Home:</span> ${s.home_location}</div>` : ''}
                ` : `
                <div style="text-align:center;padding:0.5rem 0;flex:1;display:flex;align-items:center;justify-content:center;">
                    <span style="font-size:0.75rem;color:#94a3b8;white-space:nowrap;">Empty — tap to assign</span>
                </div>
                `}
            </div>`;
        }).join("");

        return `
        <div class="card" style="padding:1rem; height:100%; display:flex; flex-direction:column; min-width:0; overflow:hidden;">
            <div style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:0.75rem;">
                <div>
                    <p style="margin:0;font-size:0.75rem;color:#64748b;">${m.brand} ${m.model}</p>
                    <h4 style="margin:0;font-size:1.1rem;">${m.name}</h4>
                </div>
                <button class="btn btn-ghost" style="padding:4px 8px;font-size:0.75rem;"
                    onclick="deleteMachine(${m.machine_id})"
                >Delete</button>
            </div>
            <div style="display:grid;grid-template-columns:repeat(2,1fr);grid-template-rows:repeat(2,1fr);gap:0.75rem;min-width:0;align-items:stretch;flex:1;">${slotsHtml}</div>
        </div>`;
    }).join("");
}

async function openSlotAssign(machineId, slotNumber) {
    slotAssignMachineId = machineId;
    slotAssignSlotNumber = slotNumber;
    slotFilterBrand = "";
    slotFilterMaterial = "";
    slotFilterQuery = "";
    $("#slot-assign-search").value = "";
    $("#slot-assign-brand-filter").value = "";
    $("#slot-assign-material-filter").value = "";
    $("#slot-assign-title").textContent = `Assign Spool — Slot ${slotNumber}`;
    $("#slot-assign-hint").textContent = `Select a spool from inventory for Slot ${slotNumber}`;

    if (!allSpoolsForSlots.length) {
        try {
            allSpoolsForSlots = await api("/spools?status=active");
            populateSlotAssignFilters();
        } catch (err) {
            showToast("Failed to load spools", "error");
            return;
        }
    }
    renderSlotAssignResults();
    openModal("slot-assign-modal");
}

function populateSlotAssignFilters() {
    const brandSelect = $("#slot-assign-brand-filter");
    const materialSelect = $("#slot-assign-material-filter");
    if (!brandSelect || !materialSelect) return;
    const brands = Array.from(new Set(allSpoolsForSlots.map((s) => s.brand).filter(Boolean))).sort();
    const materials = Array.from(new Set(allSpoolsForSlots.map((s) => s.material).filter(Boolean))).sort();
    brandSelect.innerHTML = '<option value="">All brands</option>' + brands.map((b) => `<option value="${b}">${b}</option>`).join("");
    materialSelect.innerHTML = '<option value="">All materials</option>' + materials.map((m) => `<option value="${m}">${m}</option>`).join("");
}

function renderSlotAssignResults() {
    const container = $("#slot-assign-results");
    const empty = $("#slot-assign-empty");
    if (!container) return;

    let filtered = allSpoolsForSlots;
    if (slotFilterBrand) filtered = filtered.filter((s) => s.brand === slotFilterBrand);
    if (slotFilterMaterial) filtered = filtered.filter((s) => s.material === slotFilterMaterial);
    if (slotFilterQuery) {
        const q = slotFilterQuery.toLowerCase();
        filtered = filtered.filter((s) => {
            const hay = `${s.spool_id} ${s.brand} ${s.color_name} ${s.material} ${s.filament_kind || ""}`.toLowerCase();
            return hay.includes(q);
        });
    }

    if (!filtered.length) {
        container.innerHTML = "";
        empty?.classList.remove("hidden");
        return;
    }
    empty?.classList.add("hidden");

    container.innerHTML = filtered.map((s) => {
        const swatch = s.color_hex || "#94a3b8";
        const pct = s.percent_remaining ?? 0;
        const barClass = pct <= 10 ? "critical" : pct <= 25 ? "low" : "";
        return `
        <div class="picker-card" data-sid="${s.spool_id}" style="cursor:pointer;border:1px solid #e2e8f0;border-radius:8px;padding:0.6rem;background:#fff;">
            <div style="display:flex;align-items:center;gap:0.5rem;margin-bottom:0.25rem;">
                <span class="color-swatch" style="width:22px;height:22px;border-radius:50%;background:${swatch};"></span>
                <div style="flex:1;min-width:0;">
                    <p style="margin:0;font-weight:600;font-size:0.8rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${s.brand} ${s.color_name}</p>
                    <p style="margin:0;color:#64748b;font-size:0.7rem;">${s.material} · ${s.current_net_weight_g}g/${s.initial_net_weight_g}g (${pct}%)</p>
                </div>
            </div>
            <div class="progress-bar-sm"><div class="${barClass}" style="width:${pct}%"></div></div>
        </div>`;
    }).join("");

    container.querySelectorAll(".picker-card").forEach((card) => {
        card.addEventListener("click", async () => {
            const sid = card.dataset.sid;
            try {
                const res = await fetch(`/api/machines/${slotAssignMachineId}/slots/${slotAssignSlotNumber}`, {
                    method: "PUT",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ spool_id: sid }),
                });
                if (!res.ok) throw new Error("Assign failed");
                showToast("Spool assigned!", "success");
                closeModal("slot-assign-modal");
                loadMachines();
            } catch (err) {
                showToast(err.message, "error");
            }
        });
        card.addEventListener("mouseenter", () => { card.style.borderColor = "#1a7f37"; });
        card.addEventListener("mouseleave", () => { card.style.borderColor = "#e2e8f0"; });
    });
}

async function clearSlot() {
    if (!slotAssignMachineId || !slotAssignSlotNumber) return;
    try {
        const res = await fetch(`/api/machines/${slotAssignMachineId}/slots/${slotAssignSlotNumber}`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ spool_id: null }),
        });
        if (!res.ok) throw new Error("Clear failed");
        showToast("Slot cleared.", "success");
        closeModal("slot-assign-modal");
        loadMachines();
    } catch (err) {
        showToast(err.message, "error");
    }
}

$("#add-machine-btn")?.addEventListener("click", () => {
    $("#machine-modal-title").textContent = "Add Printer";
    $("#m-name").value = "";
    $("#m-brand").value = "";
    $("#m-model").value = "";
    $("#m-slots").value = "4";
    $("#machine-modal").dataset.mode = "add";
    openModal("machine-modal");
});

$("#save-machine-btn")?.addEventListener("click", async () => {
    const name = $("#m-name")?.value.trim();
    const brand = $("#m-brand")?.value.trim();
    const model = $("#m-model")?.value.trim();
    const slots = parseInt($("#m-slots")?.value || "4", 10);
    if (!name || !brand || !model) {
        showToast("Name, Brand, and Model are required.", "error");
        return;
    }
    try {
        const res = await fetch("/api/machines", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ name, brand, model, slots }),
        });
        if (!res.ok) throw new Error("Save failed");
        showToast("Printer added!", "success");
        closeModal("machine-modal");
        loadMachines();
    } catch (err) {
        showToast(err.message, "error");
    }
});

async function deleteMachine(machineId) {
    if (!confirm("Delete this printer?")) return;
    try {
        const res = await fetch(`/api/machines/${machineId}`, { method: "DELETE" });
        if (!res.ok) throw new Error("Delete failed");
        showToast("Printer deleted.", "success");
        loadMachines();
    } catch (err) {
        showToast(err.message, "error");
    }
}

// Slot assign filter events
$("#slot-assign-search")?.addEventListener("input", (e) => {
    slotFilterQuery = e.target.value;
    renderSlotAssignResults();
});
$("#slot-assign-brand-filter")?.addEventListener("change", (e) => {
    slotFilterBrand = e.target.value;
    renderSlotAssignResults();
});
$("#slot-assign-material-filter")?.addEventListener("change", (e) => {
    slotFilterMaterial = e.target.value;
    renderSlotAssignResults();
});
$("#clear-slot-btn")?.addEventListener("click", clearSlot);

window.loadMachines = loadMachines;
window.openSlotAssign = openSlotAssign;
window.deleteMachine = deleteMachine;

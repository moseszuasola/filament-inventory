/* settings.js — Print preset manager */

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

async function loadPresets() {
    try {
        const presets = await api("/presets");
        const sel = document.querySelector('select[name="print_setting_id"]');
        if (sel) {
            const current = sel.value;
            sel.innerHTML = '<option value="">None</option>' +
                presets.map((p) => `<option value="${p.id}">${p.preset_name}</option>`).join("");
            sel.value = current;
        }

        const list = $("#preset-list");
        if (!presets.length) {
            list.innerHTML = `<div class="empty-state">No presets yet.</div>`;
            return;
        }
        list.innerHTML = `
        <table class="inventory-table"><thead><tr>
            <th>Name</th><th>Nozzle</th><th>Bed</th><th>Fan</th><th>Speed</th><th>Notes</th><th></th>
        </tr></thead><tbody>
        ${presets.map((p) => `
            <tr>
                <td><strong>${p.preset_name}</strong></td>
                <td>${p.nozzle_temp_c}°C</td>
                <td>${p.bed_temp_c}°C</td>
                <td>${p.fan_speed_pct || "—"}%</td>
                <td>${p.print_speed_mm_s || "—"}</td>
                <td class="hint">${p.notes || "—"}</td>
                <td>
                    <button class="btn btn-secondary" onclick="editPreset(${p.id})">Edit</button>
                    <button class="btn btn-danger" onclick="deletePreset(${p.id})">Delete</button>
                </td>
            </tr>`).join("")}
        </tbody></table>`;
    } catch (e) {
        $("#preset-list").innerHTML = `<div class="empty-state">Error: ${e.message}</div>`;
    }
}
window.loadPresets = loadPresets;

// Open modal for new preset
$("#open-add-preset")?.addEventListener("click", () => {
    const form = $("#preset-form");
    if (form) form.reset();
    $("#preset-id").value = "";
    $("#preset-modal-title").textContent = "Add Preset";
    openModal("preset-modal");
});

// Save (create or update)
$("#preset-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const payload = Object.fromEntries(fd.entries());
    const id = payload.id;
    delete payload.id;
    if (payload.print_speed_mm_s === "") delete payload.print_speed_mm_s;
    if (payload.fan_speed_pct === "") delete payload.fan_speed_pct;
    if (payload.notes === "") delete payload.notes;
    try {
        if (id) {
            await api(`/presets/${id}`, { method: "PUT", body: payload });
            window.showToast?.("Preset updated.", "success");
        } else {
            await api("/presets", { method: "POST", body: payload });
            window.showToast?.("Preset created.", "success");
        }
        e.target.reset();
        closeModal("preset-modal");
        await loadPresets();
    } catch (err) { window.showToast?.(err.message, "error"); }
});

window.editPreset = async (id) => {
    try {
        const presets = await api("/presets");
        const p = presets.find((x) => String(x.id) === String(id));
        if (!p) return;
        const form = $("#preset-form");
        form.elements.preset_name.value = p.preset_name || "";
        form.elements.nozzle_temp_c.value = p.nozzle_temp_c || "";
        form.elements.bed_temp_c.value = p.bed_temp_c || "";
        form.elements.fan_speed_pct.value = p.fan_speed_pct != null ? p.fan_speed_pct : "";
        form.elements.print_speed_mm_s.value = p.print_speed_mm_s != null ? p.print_speed_mm_s : "";
        form.elements.notes.value = p.notes || "";
        $("#preset-id").value = p.id;
        $("#preset-modal-title").textContent = "Edit Preset";
        openModal("preset-modal");
    } catch (e) { window.showToast?.(e.message, "error"); }
};

window.deletePreset = async (id) => {
    if (!confirm("Delete this preset?")) return;
    try {
        await api(`/presets/${id}`, { method: "DELETE" });
        window.showToast?.("Preset deleted.", "success");
        await loadPresets();
    } catch (e) { window.showToast?.(e.message, "error"); }
};

loadPresets();
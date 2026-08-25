/* spool_picker.js — Reusable modal for selecting a spool with search/filters */

let pickerSpools = [];
let pickerCallback = null;
let pickerFilterBrand = "";
let pickerFilterMaterial = "";
let pickerFilterQuery = "";

async function openSpoolPicker(callback) {
    pickerCallback = callback;
    pickerFilterBrand = "";
    pickerFilterMaterial = "";
    pickerFilterQuery = "";
    $("#picker-search").value = "";
    $("#picker-brand-filter").value = "";
    $("#picker-material-filter").value = "";

    if (!pickerSpools.length) {
        try {
            pickerSpools = await api("/spools?status=active");
            populatePickerFilters();
        } catch (err) {
            console.error("Failed to load spools for picker:", err);
            showToast("Failed to load spools", "error");
            return;
        }
    }
    renderPickerResults();
    openModal("spool-picker-modal");
}

function populatePickerFilters() {
    const brandSelect = $("#picker-brand-filter");
    const materialSelect = $("#picker-material-filter");
    if (!brandSelect || !materialSelect) return;

    const brands = Array.from(new Set(pickerSpools.map((s) => s.brand).filter(Boolean))).sort();
    const materials = Array.from(new Set(pickerSpools.map((s) => s.material).filter(Boolean))).sort();

    brandSelect.innerHTML = '<option value="">All brands</option>' + brands.map((b) => `<option value="${b}">${b}</option>`).join("");
    materialSelect.innerHTML = '<option value="">All materials</option>' + materials.map((m) => `<option value="${m}">${m}</option>`).join("");
}

function renderPickerResults() {
    const container = $("#picker-results");
    const empty = $("#picker-empty");
    if (!container) return;

    let filtered = pickerSpools;
    if (pickerFilterBrand) filtered = filtered.filter((s) => s.brand === pickerFilterBrand);
    if (pickerFilterMaterial) filtered = filtered.filter((s) => s.material === pickerFilterMaterial);
    if (pickerFilterQuery) {
        const q = pickerFilterQuery.toLowerCase();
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
        const price = s.purchase_price > 0 ? `₱${(s.purchase_price / (s.initial_net_weight_g || 1000)).toFixed(2)}/g` : "";
        return `
        <div class="picker-card" data-sid="${s.spool_id}" style="cursor:pointer; border:1px solid #e2e8f0; border-radius:8px; padding:0.75rem; background:#fff; display:flex; align-items:center; gap:0.75rem; transition:border-color 0.15s;">
            <span class="color-swatch" style="width:28px;height:28px;border-radius:50%;background:${swatch};flex-shrink:0;border:1px solid #e2e8f0;"></span>
            <div style="flex:1;min-width:0;">
                <p style="margin:0;font-weight:600;font-size:0.9rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${s.brand} ${s.color_name}</p>
                <p style="margin:0;color:#64748b;font-size:0.8rem;">${s.material} ${s.filament_kind || "Standard"} · ${s.initial_net_weight_g}g</p>
                <p style="margin:0;color:#1a7f37;font-size:0.8rem;font-weight:600;">${price}</p>
            </div>
        </div>`;
    }).join("");

    container.querySelectorAll(".picker-card").forEach((card) => {
        card.addEventListener("click", () => {
            const sid = card.dataset.sid;
            if (pickerCallback) pickerCallback(sid);
            closeModal("spool-picker-modal");
        });
        card.addEventListener("mouseenter", () => { card.style.borderColor = "#1a7f37"; });
        card.addEventListener("mouseleave", () => { card.style.borderColor = "#e2e8f0"; });
    });
}

$("#picker-search")?.addEventListener("input", (e) => {
    pickerFilterQuery = e.target.value;
    renderPickerResults();
});
$("#picker-brand-filter")?.addEventListener("change", (e) => {
    pickerFilterBrand = e.target.value;
    renderPickerResults();
});
$("#picker-material-filter")?.addEventListener("change", (e) => {
    pickerFilterMaterial = e.target.value;
    renderPickerResults();
});

window.openSpoolPicker = openSpoolPicker;

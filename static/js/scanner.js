/* scanner.js — AI vision extraction for the Add Inventory modal */

// --------------------------------------------------------------------------- //
// File picker feedback
// --------------------------------------------------------------------------- //
$("#ai-image-input")?.addEventListener("change", () => {
    const input = $("#ai-image-input");
    const nameEl = $("#ai-file-name");
    if (input.files.length) {
        nameEl.textContent = `Selected: ${input.files[0].name}`;
    } else {
        nameEl.textContent = "";
    }
});

// --------------------------------------------------------------------------- //
// QR payload parsing (shared with backend format)
// --------------------------------------------------------------------------- //
function parseQRPayload(text) {
    if (!text || typeof text !== "string") return {};
    const t = text.trim();
    // URL-based QR codes: full public links
    if (t.toLowerCase().startsWith("http://") || t.toLowerCase().startsWith("https://")) {
        try {
            const url = new URL(t);
            const parts = url.pathname.split("/").filter(Boolean);
            if (parts.length >= 2) {
                const kind = parts[parts.length - 2].toLowerCase();
                const value = decodeURIComponent(parts[parts.length - 1]);
                if (kind === "spool") return { spool_id: value, _url: t };
                if (kind === "shelf") return { location: value, _url: t };
            }
            if (parts.length) return { spool_id: parts[parts.length - 1], _url: t };
        } catch (e) { /* invalid URL */ }
        return {};
    }
    // Shelf QR codes: LOC:<location>
    if (text.startsWith("LOC:")) {
        return { location: text.slice(4).trim() };
    }
    // 3-line human-readable format: ID\nBrand · Material\nColor
    if (text.includes("\n")) {
        const lines = text.split("\n").map(l => l.trim()).filter(Boolean);
        if (lines.length >= 3) {
            return { spool_id: lines[0] };
        }
        return { spool_id: lines[0] || text.trim() };
    }
    if (!text.includes("|") && !text.startsWith("FIL:")) {
        return { spool_id: text.trim() };
    }
    const out = {};
    text.split("|").forEach((part) => {
        if (part.startsWith("FIL:")) out.spool_id = part.slice(4);
        else if (part.startsWith("B:")) out.brand = part.slice(2);
        else if (part.startsWith("M:")) out.material = part.slice(2).toUpperCase();
        else if (part.startsWith("C:")) out.color_name = part.slice(2);
        else if (part.startsWith("H:")) out.color_hex = part.slice(2);
    });
    return out;
}

// --------------------------------------------------------------------------- //
// AI extract
// --------------------------------------------------------------------------- //
$("#ai-extract-btn")?.addEventListener("click", async () => {
    const input = $("#ai-image-input");
    const urlInput = $("#ai-url-input");
    const out = $("#ai-result");
    const file = input.files[0];
    const url = urlInput.value.trim();

    if (!file && !url) {
        window.showToast?.("Choose an image or paste a Google Drive link first.", "info");
        return;
    }

    out.textContent = "Extracting…";
    try {
        let body;
        if (file) {
            const fd = new FormData();
            fd.append("image", file);
            body = fd;
        } else {
            const fd = new FormData();
            fd.append("url", url);
            body = fd;
        }
        const res = await fetch(API + "/ai/extract", { method: "POST", body });
        const data = await res.json();
        if (res.ok) {
            out.textContent = JSON.stringify(data, null, 2);
            if (data.error) {
                window.showToast?.(data.error, "error");
                return;
            }

            // Merge any structured QR payload embedded in spool_id.
            // QR fields take priority over AI-extracted nulls because they are
            // authoritative for what is encoded on the label.
            const qrText = data.qr_data || data.spool_id;
            const qrFields = parseQRPayload(qrText);
            const merged = { ...data };
            Object.entries(qrFields).forEach(([key, value]) => {
                if (value && !merged[key]) {
                    merged[key] = value;
                }
            });
            if (qrFields.spool_id) {
                merged.spool_id = qrFields.spool_id;
            }

            // Shelf QR scan: open shelf detail if available, otherwise just fill Location.
            if (qrFields.location) {
                const locInput = document.querySelector('[name="location"]');
                if (locInput) locInput.value = qrFields.location;
                window.showToast?.(`Location set to ${qrFields.location}`, "success");
                if (window.openShelfDetailByName) {
                    window.openShelfDetailByName(qrFields.location);
                }
                return;
            }

            if (merged._catalog_match) {
                window.showToast?.(`Catalog match: ${merged.brand} ${merged.sku}. Form auto-filled.`, "success");
            } else if (merged.sku) {
                window.showToast?.(`Extracted SKU ${merged.sku} (no catalog match). Review and save.`, "info");
            }
            fillAddForm(merged);
            if (merged.spool_id) {
                verifyPendingSpool(merged.spool_id, merged);
            } else if (!merged._catalog_match) {
                window.showToast?.("Label extracted. Review and save.", "success");
            }
        } else if (data.needs_setup) {
            out.textContent = "AI not configured.";
            window.goToSettings?.();
        } else {
            out.textContent = `Error: ${data.error || res.statusText}`;
        }
    } catch (e) {
        out.textContent = `Error: ${e.message}`;
    }
});

// --------------------------------------------------------------------------- //
// Map AI output → form fields
// --------------------------------------------------------------------------- //
function fillAddForm(data) {
    const form = $("#add-spool-form");
    if (!form) return;
    const map = {
        spool_id: "spool_id",
        brand: "brand",
        material: "material",
        product_line: "product_line",
        filament_kind: "filament_kind",
        color_name: "color_name",
        color_hex: "color_hex",
        initial_net_weight_g: "initial_net_weight_g",
        empty_spool_weight_g: "empty_spool_weight_g",
    };
    Object.entries(map).forEach(([key, field]) => {
        if (data[key] != null && form.elements[field]) {
            form.elements[field].value = data[key];
        }
    });
    if (form.elements.material && form.elements.material.value) {
        form.elements.material.value = form.elements.material.value.toUpperCase();
    }
    // If AI returns a kind not in the dropdown, fall back to Standard
    const kindSelect = form.elements.filament_kind;
    if (kindSelect && data.filament_kind) {
        const exists = Array.from(kindSelect.options).some((o) => o.value === data.filament_kind);
        if (!exists) kindSelect.value = "Standard";
    }
}

// --------------------------------------------------------------------------- //
// Pending spool verification
// --------------------------------------------------------------------------- //
async function verifyPendingSpool(spoolId, extracted) {
    const status = $("#preprint-status");
    status.textContent = `Checking ${spoolId} against pending records…`;
    try {
        const pending = await api(`/pending-spools`);
        const found = pending.find((p) => p.spool_id === spoolId);
        if (!found) {
            status.textContent = `${spoolId} is not a pending pre-printed label. You can still save it manually.`;
            window.showToast?.("Spool ID not found in pending labels. Save manually if correct.", "info");
            return;
        }
        const confirmed = confirm(
            `Found pending label ${spoolId}.\n\nAI extracted:\n` +
            `Brand: ${extracted.brand || "—"}\n` +
            `Material: ${extracted.material || "—"}\n` +
            `Color: ${extracted.color_name || "—"}\n\n` +
            `Approve and save this spool to inventory?`
        );
        if (!confirmed) {
            status.textContent = "Approval cancelled — review the form and save manually if needed.";
            return;
        }
        const payload = {
            brand: extracted.brand || "",
            material: extracted.material || "",
            color_name: extracted.color_name || "",
            initial_net_weight_g: extracted.initial_net_weight_g,
            color_hex: extracted.color_hex,
            filament_kind: extracted.filament_kind || "Standard",
            product_line: extracted.product_line || null,
            empty_spool_weight_g: extracted.empty_spool_weight_g,
            location: "Shelf",
        };
        await api(`/pending-spools/${spoolId}/promote`, { method: "POST", body: payload });
        status.textContent = `${spoolId} approved and saved to inventory.`;
        window.showToast?.("Pending spool approved and saved.", "success");
        window.loadDashboard?.();
        window.loadInventory?.();
        window.loadPending?.();
        window.closeModal?.("add-inventory-modal");
    } catch (err) {
        status.textContent = `Approval failed: ${err.message}`;
        window.showToast?.(err.message, "error");
    }
}

// --------------------------------------------------------------------------- //
// Show/hide AI upload based on health
// --------------------------------------------------------------------------- //
async function refreshAIMode() {
    try {
        const h = await fetch(API + "/health").then((r) => r.json());
        window.refreshAIBanner?.(h.ai);
    } catch {
        window.refreshAIBanner?.(false);
    }
}
refreshAIMode();
window.refreshAIMode = refreshAIMode;
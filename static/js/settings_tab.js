/* settings_tab.js — Settings tab: AI provider, printer, backup/restore */

// --------------------------------------------------------------------------- //
// API helper
// --------------------------------------------------------------------------- //
async function saveSettings(payload) {
    const res = await fetch(API + "/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
    });
    if (!res.ok) {
        const err = await res.json().catch(() => ({ error: res.statusText }));
        throw new Error(err.error || `HTTP ${res.status}`);
    }
    return res.json();
}

// --------------------------------------------------------------------------- //
// Load current settings
// --------------------------------------------------------------------------- //
async function loadSettings() {
    try {
        const s = await fetch(API + "/settings").then((r) => r.json());

        // AI
        const aiSel = $("#ai-provider-select");
        if (aiSel) aiSel.value = s.ai_provider || "none";
        $("#gemini-config")?.classList.toggle("hidden", (s.ai_provider || "none") !== "gemini");
        $("#ollama-config")?.classList.toggle("hidden", (s.ai_provider || "none") !== "ollama");
        const geminiInput = $("#settings-ai-form [name='gemini_api_key']");
        if (geminiInput) {
            if (s.gemini_api_key) {
                geminiInput.placeholder = s.gemini_api_key.slice(0, 6) + "…" + s.gemini_api_key.slice(-4) + " (saved)";
                geminiInput.dataset.saved = "true";
            } else {
                geminiInput.placeholder = "AIzaSy…";
                geminiInput.dataset.saved = "";
            }
        }
        const geminiModel = $("#gemini-model-select");
        if (geminiModel && s.gemini_model) {
            // Options are populated async; remember the saved value.
            geminiModel.dataset.savedValue = s.gemini_model;
        }
        const ollamaHost = $("#ollama-host-input");
        if (ollamaHost && s.ollama_host) ollamaHost.value = s.ollama_host;
        const ollamaModel = $("#ollama-model-select");
        if (ollamaModel && s.ollama_model) {
            ollamaModel.dataset.savedValue = s.ollama_model;
        }

        // Printer
        const printerSel = $("#printer-driver-select");
        if (printerSel) printerSel.value = s.printer_driver || "image";
        $("#niimbot-config")?.classList.toggle("hidden", (s.printer_driver || "image") !== "niimbot");
        const macInput = $("#settings-printer-form [name='niimbot_mac']");
        if (macInput && s.niimbot_mac) macInput.value = s.niimbot_mac;
        const labelSize = $("#niimbot-label-size");
        if (labelSize && s.niimbot_label_size) labelSize.value = s.niimbot_label_size;
        const density = $("#niimbot-density");
        if (density && s.niimbot_density != null) density.value = String(s.niimbot_density);

        // Backup
        const daysInput = $("#backup-reminder-days");
        if (daysInput && s.backup_reminder_days != null) daysInput.value = s.backup_reminder_days;
        const lastBackup = $("#last-backup-info");
        if (lastBackup && s.last_backup_at) {
            lastBackup.textContent = "Last backup: " + new Date(s.last_backup_at).toLocaleString();
        }

        // Tunnel
        const tunnelSel = $("#tunnel-type-select");
        if (tunnelSel) tunnelSel.value = s.tunnel_type || "";
        $("#cloudflared-config")?.classList.toggle("hidden", (s.tunnel_type || "") !== "cloudflared");
        const tunnelName = $("#tunnel-name-input");
        if (tunnelName && s.tunnel_name) tunnelName.value = s.tunnel_name;
        const baseUrl = $("#base-url-input");
        if (baseUrl && s.base_url) baseUrl.value = s.base_url;
        const tunnelPort = $("#tunnel-port-input");
        if (tunnelPort && s.tunnel_port != null) tunnelPort.value = s.tunnel_port;
        const lastTunnelUrl = $("#last-tunnel-url");
        if (lastTunnelUrl && s.last_tunnel_url) {
            lastTunnelUrl.innerHTML = `Last known URL: <a href="${s.last_tunnel_url}" target="_blank" class="link">${s.last_tunnel_url}</a>`;
        }
    } catch (e) {
        console.error("Failed to load settings:", e);
    }
}
loadSettings();

// --------------------------------------------------------------------------- //
// Model discovery
// --------------------------------------------------------------------------- //
async function loadGeminiModels() {
    const select = $("#gemini-model-select");
    const status = $("#gemini-model-status");
    if (!select) return;
    select.innerHTML = `<option value="">Loading models…</option>`;
    select.disabled = true;
    try {
        const res = await fetch(API + "/ai/models/gemini");
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || "Failed to load models");
        const models = data.models || [];
        if (!models.length) {
            select.innerHTML = `<option value="">No Gemini models found</option>`;
            status.textContent = "No vision models available for this key.";
            return;
        }
        select.innerHTML = models.map((m) =>
            `<option value="${m.id}" title="${m.description || ""}">${m.display}</option>`
        ).join("");
        select.disabled = false;
        if (select.dataset.savedValue) {
            const exists = Array.from(select.options).some((o) => o.value === select.dataset.savedValue);
            select.value = exists ? select.dataset.savedValue : models[0].id;
        } else {
            select.value = models[0].id;
        }
        status.textContent = `${models.length} model(s) available.`;
    } catch (err) {
        select.innerHTML = `<option value="">Could not load models</option>`;
        status.textContent = "Error: " + err.message;
    }
}

async function loadOllamaModels() {
    const select = $("#ollama-model-select");
    const status = $("#ollama-model-status");
    const hostInput = $("#ollama-host-input");
    if (!select || !hostInput) return;
    const host = hostInput.value.trim() || "http://localhost:11434";
    select.innerHTML = `<option value="">Loading models from ${host}…</option>`;
    select.disabled = true;
    try {
        const res = await fetch(API + "/ai/models/ollama");
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || "Failed to load models");
        const models = data.models || [];
        if (!models.length) {
            select.innerHTML = `<option value="">No models on ${host}</option>`;
            status.textContent = "Pull a vision model (e.g. ollama pull minicpm-v).";
            return;
        }
        select.innerHTML = models.map((m) =>
            `<option value="${m.id}">${m.display}</option>`
        ).join("");
        select.disabled = false;
        if (select.dataset.savedValue) {
            const exists = Array.from(select.options).some((o) => o.value === select.dataset.savedValue);
            select.value = exists ? select.dataset.savedValue : models[0].id;
        } else {
            select.value = models[0].id;
        }
        status.textContent = `${models.length} model(s) on ${data.host || host}.`;
    } catch (err) {
        select.innerHTML = `<option value="">Could not reach ${host}</option>`;
        status.textContent = "Error: " + err.message;
    }
}

// --------------------------------------------------------------------------- //
// Show/hide provider config sections
// --------------------------------------------------------------------------- //
$("#ai-provider-select")?.addEventListener("change", (e) => {
    const val = e.target.value;
    $("#gemini-config")?.classList.toggle("hidden", val !== "gemini");
    $("#ollama-config")?.classList.toggle("hidden", val !== "ollama");
    if (val === "gemini") loadGeminiModels();
});

$("#printer-driver-select")?.addEventListener("change", (e) => {
    $("#niimbot-config")?.classList.toggle("hidden", e.target.value !== "niimbot");
});

$("#tunnel-type-select")?.addEventListener("change", (e) => {
    $("#cloudflared-config")?.classList.toggle("hidden", e.target.value !== "cloudflared");
});

$("#refresh-ollama-models")?.addEventListener("click", (e) => {
    e.preventDefault();
    loadOllamaModels();
});

// --------------------------------------------------------------------------- //
// BLE printer scan
// --------------------------------------------------------------------------- //
$("#scan-printers-btn")?.addEventListener("click", async () => {
    const select = $("#discovered-printers");
    const status = $("#scan-status");
    const input = $("#niimbot-mac-input");
    status.textContent = "Scanning… ensure the printer is on and near this device.";
    select.disabled = true;
    try {
        const res = await fetch(API + "/printer/scan");
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || "Scan failed");
        const printers = data.printers || [];
        if (!printers.length) {
            select.innerHTML = `<option value="">No Niimbot printers found</option>`;
            status.textContent = "No Niimbot printers found. Make sure it is powered on and not connected to another device.";
        } else {
            select.innerHTML = printers.map((p) =>
                `<option value="${p.address}">${p.name} (${p.address}) — ${p.rssi} dBm</option>`
            ).join("");
            select.disabled = false;
            status.textContent = `${printers.length} printer(s) found. Select one to fill the MAC address.`;
        }
    } catch (err) {
        status.textContent = "Error: " + err.message;
        select.innerHTML = `<option value="">Scan error</option>`;
    }
});

$("#discovered-printers")?.addEventListener("change", (e) => {
    const input = $("#niimbot-mac-input");
    if (input && e.target.value) input.value = e.target.value;
});

// --------------------------------------------------------------------------- //
// Save AI settings
// --------------------------------------------------------------------------- //
$("#settings-ai-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const payload = { ai_provider: fd.get("ai_provider") };
    const key = fd.get("gemini_api_key");
    const keyInput = $("#settings-ai-form [name='gemini_api_key']");
    const keySaved = keyInput?.dataset.saved === "true";
    if (key && !keySaved) payload.gemini_api_key = key;
    const geminiModel = fd.get("gemini_model");
    if (geminiModel) payload.gemini_model = geminiModel;
    const host = fd.get("ollama_host");
    if (host) payload.ollama_host = host;
    const model = fd.get("ollama_model");
    if (model) payload.ollama_model = model;

    const status = $("#ai-save-status");
    status.textContent = "Saving…";
    try {
        await saveSettings(payload);
        status.textContent = "Saved successfully.";
        window.showToast?.("AI settings saved.", "success");
        window.refreshAIMode?.();
        window.refreshHealth?.();
    } catch (err) {
        status.textContent = "Error: " + err.message;
    }
});

// --------------------------------------------------------------------------- //
// Save printer settings
// --------------------------------------------------------------------------- //
$("#settings-printer-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const payload = {
        printer_driver: fd.get("printer_driver"),
        niimbot_mac: fd.get("niimbot_mac") || "",
        niimbot_label_size: fd.get("niimbot_label_size") || "50x30",
        niimbot_density: parseInt(fd.get("niimbot_density") || "3", 10),
    };
    const status = $("#printer-save-status");
        status.textContent = "Saving…";
        try {
            await saveSettings(payload);
            status.textContent = "Saved successfully.";
            window.showToast?.("Printer settings saved.", "success");
            window.refreshHealth?.();
        } catch (err) {
            status.textContent = "Error: " + err.message;
        }
    });

    // --------------------------------------------------------------------------- //
    // Save tunnel settings
    // --------------------------------------------------------------------------- //
    $("#settings-tunnel-form")?.addEventListener("submit", async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        const payload = {
            tunnel_type: fd.get("tunnel_type") || "",
            tunnel_name: fd.get("tunnel_name") || "filament",
            tunnel_port: fd.get("tunnel_port") || "5001",
            base_url: fd.get("base_url") || "",
        };
        const status = $("#tunnel-save-status");
        status.textContent = "Saving…";
        try {
            await saveSettings(payload);
            status.textContent = "Saved successfully.";
            window.showToast?.("Tunnel settings saved.", "success");
        } catch (err) {
            status.textContent = "Error: " + err.message;
        }
    });

    // --------------------------------------------------------------------------- //
    // Backup export
    // --------------------------------------------------------------------------- //
    $("#backup-export-btn")?.addEventListener("click", async () => {
    const status = $("#backup-status");
    status.textContent = "Preparing backup…";
    try {
        const res = await fetch(API + "/backup/export");
        if (!res.ok) throw new Error("Export failed");
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `filament_backup_${new Date().toISOString().slice(0, 10)}.db`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
        status.textContent = "Backup downloaded.";
        $("#last-backup-info").textContent = "Last backup: " + new Date().toLocaleString();
        window.showToast?.("Backup downloaded.", "success");
    } catch (err) {
        status.textContent = "Error: " + err.message;
    }
});

// --------------------------------------------------------------------------- //
// Backup import
// --------------------------------------------------------------------------- //
$("#backup-import-input")?.addEventListener("change", async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    if (!confirm("Importing will replace all current data. Continue?")) {
        e.target.value = "";
        return;
    }
    const status = $("#backup-status");
    status.textContent = "Importing…";
    try {
        const fd = new FormData();
        fd.append("file", file);
        const res = await fetch(API + "/backup/import", { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || "Import failed");
        status.textContent = "Import complete. Reloading…";
        window.showToast?.("Backup imported. Reloading…", "success");
        setTimeout(() => location.reload(), 1500);
    } catch (err) {
        status.textContent = "Error: " + err.message;
    }
});

// --------------------------------------------------------------------------- //
// Save reminder setting
// --------------------------------------------------------------------------- //
$("#save-reminder-btn")?.addEventListener("click", async () => {
    const days = parseInt($("#backup-reminder-days").value) || 0;
    try {
        await saveSettings({ backup_reminder_days: days });
        $("#backup-status").textContent = "Reminder saved.";
        window.showToast?.("Backup reminder saved.", "success");
        setTimeout(() => { $("#backup-status").textContent = ""; }, 2000);
    } catch (err) {
        $("#backup-status").textContent = "Error: " + err.message;
    }
});
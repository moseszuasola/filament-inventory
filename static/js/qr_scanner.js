/* qr_scanner.js — Browser camera QR code scanner using jsQR */

let qrStream = null;
let qrScanInterval = null;
let lastScannedPayload = null;

// --------------------------------------------------------------------------- //
// Start / Stop
// --------------------------------------------------------------------------- //
async function startQrScanner() {
    const status = $("#qr-scanner-status");
    const parsed = $("#qr-scanner-parsed");
    const video = $("#qr-scanner-video");

    lastScannedPayload = null;
    if (parsed) parsed.style.display = "none";
    if (status) status.textContent = "Initializing camera…";

    try {
        qrStream = await navigator.mediaDevices.getUserMedia({
            video: { facingMode: "environment" },
            audio: false,
        });
        video.srcObject = qrStream;
        await video.play();
        if (status) status.textContent = "Point camera at QR code…";

        // Scan loop
        qrScanInterval = setInterval(() => {
            if (video.readyState !== video.HAVE_ENOUGH_DATA) return;
            const canvas = document.createElement("canvas");
            canvas.width = video.videoWidth;
            canvas.height = video.videoHeight;
            const ctx = canvas.getContext("2d", { willReadFrequently: true });
            ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
            const imageData = ctx.getImageData(0, 0, canvas.width, canvas.height);
            const code = jsQR(imageData.data, imageData.width, imageData.height, {
                inversionAttempts: "attemptBoth",
            });
            if (code) {
                handleQrDetection(code.data);
            }
        }, 200);
    } catch (err) {
        console.error("QR scanner error:", err);
        if (status) status.textContent = "Camera error: " + (err.message || err);
    }
}
window.startQrScanner = startQrScanner;

function stopQrScanner() {
    if (qrScanInterval) {
        clearInterval(qrScanInterval);
        qrScanInterval = null;
    }
    if (qrStream) {
        qrStream.getTracks().forEach((t) => t.stop());
        qrStream = null;
    }
    const video = $("#qr-scanner-video");
    if (video) {
        video.pause();
        video.srcObject = null;
    }
}
window.stopQrScanner = stopQrScanner;

// --------------------------------------------------------------------------- //
// Handle decoded payload
// --------------------------------------------------------------------------- //
function handleQrDetection(text) {
    lastScannedPayload = text;
    const parsed = parseQRPayload(text);

    const parsedEl = $("#qr-scanner-parsed");
    const payloadPre = $("#qr-scanner-payload");
    const lookupBtn = $("#qr-scanner-lookup-btn");
    const assignBtn = $("#qr-scanner-assign-btn");
    const status = $("#qr-scanner-status");

    if (!payloadPre || !parsedEl) return;
    payloadPre.textContent = text;
    parsedEl.style.display = "block";

    if (status) status.textContent = "Code detected!";

    // Shelf QR
    if (parsed.location) {
        if (lookupBtn) {
            lookupBtn.textContent = "Open Shelf Detail";
            lookupBtn.onclick = () => {
                closeModal("qr-scanner-modal");
                stopQrScanner();
                if (window.openShelfDetailByName) {
                    window.openShelfDetailByName(parsed.location);
                }
            };
        }
        if (assignBtn) assignBtn.style.display = "none";
        return;
    }

    // Normal spool QR
    if (lookupBtn) {
        lookupBtn.style.display = "";
        lookupBtn.textContent = "Lookup in Inventory";
        lookupBtn.onclick = () => {
            closeModal("qr-scanner-modal");
            stopQrScanner();
            // Switch to inventory and search for spool_id ONLY
            if (window.switchTab) window.switchTab("inventory");
            const filterInput = $("#inventory-filter");
            if (filterInput && parsed.spool_id) {
                filterInput.value = parsed.spool_id;
                if (window.renderInventory) window.renderInventory();
            }
            // If spool_id known, open actions modal
            if (parsed.spool_id && window.openSpoolModal) {
                window.openSpoolModal(parsed.spool_id);
            }
        };
    }
    if (assignBtn) {
        assignBtn.style.display = "";
        assignBtn.onclick = () => {
            closeModal("qr-scanner-modal");
            stopQrScanner();
            // Navigate to dashboard, show printers
            if (window.switchTab) window.switchTab("dashboard");
            window.showToast?.("Click a printer slot to assign this spool.", "info");
        };
    }
}

// Re-use parseQRPayload from scanner.js (it is loaded earlier)
// Fallback re-declaration in case scanner.js isn't loaded:
if (typeof parseQRPayload !== "function") {
    function parseQRPayload(text) {
        if (!text || typeof text !== "string") return {};
        // URL-based QR codes
        const t = text.trim();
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
        // Shelf QR codes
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
        // Legacy pipe-delimited
        if (text.includes("|")) {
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
        // Plain ID
        return { spool_id: text.trim() };
    }
}

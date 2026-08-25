"""QR payload helpers.

Labels encode a human-readable string that can be scanned by the app to
quickly recover the spool ID and basic metadata. The format is stacked
in three lines so it displays cleanly in a phone QR scanner preview:

    PM-080526-77
    Polymaker · PLA
    Red

When a public base_url is configured, QR codes encode full URLs instead,
making them scannable by any phone camera/browser and viewable without
needing the app installed.

The parser accepts:
  - Full URLs (e.g. https://example.com/spool/PM-080526-77)
  - The current 3-line format
  - Previous 4-line tagged / pipe-delimited format
  - Legacy plain IDs
  - LOC: prefixed shelf codes
"""

from __future__ import annotations

from typing import Any, Dict, Optional


def _clean_base_url(url: str) -> str:
    """Strip trailing slash from base URL."""
    return (url or "").rstrip("/")


def build_qr_payload(spool: Dict[str, Any], *, base_url: Optional[str] = None) -> str:
    """Build a QR payload for a spool.

    If base_url is provided, returns a full public URL like:
        https://filament.example.com/spool/PM-080526-77
    Otherwise returns the compact 3-line human-readable format.
    """
    spool_id = spool.get("spool_id", "")
    if base_url:
        return f"{_clean_base_url(base_url)}/spool/{spool_id}"
    brand = spool.get("brand") or "—"
    material = spool.get("material") or "—"
    color = spool.get("color_name") or "—"
    return "\n".join([
        spool_id,
        f"{brand} · {material}",
        color,
    ])


def build_shelf_qr(location: str, *, base_url: Optional[str] = None) -> str:
    """Build a QR payload for a shelf/bin location.

    If base_url is provided, returns a full public URL.
    Otherwise uses the LOC: prefix for local-app scanning.
    """
    if base_url:
        encoded = location.replace("/", "%2F")
        return f"{_clean_base_url(base_url)}/shelf/{encoded}"
    return f"LOC:{location}"


def is_url(text: str) -> bool:
    """Quick check if a QR payload looks like a URL."""
    if not text:
        return False
    return text.strip().lower().startswith(("http://", "https://"))


def parse_url_qr(text: str) -> Optional[Dict[str, Any]]:
    """Parse a URL-formatted QR payload.

    Returns {"spool_id": ...} or {"location": ...} or None.
    Handles paths like /spool/PM-080526-77 or /shelf/Shelf%20A3.
    """
    if not is_url(text):
        return None
    from urllib.parse import urlparse, unquote
    parsed = urlparse(text.strip())
    path = parsed.path or ""
    parts = [p for p in path.split("/") if p]
    if len(parts) >= 2:
        kind = parts[-2].lower()
        value = unquote(parts[-1])
        if kind == "spool":
            return {"spool_id": value}
        if kind == "shelf":
            return {"location": value}
    # Fallback: treat last path segment as spool_id
    if parts:
        return {"spool_id": parts[-1]}
    return None


def parse_shelf_qr(payload: str) -> Optional[str]:
    """Parse a shelf QR payload. Returns the location, or None if not a shelf QR."""
    if not payload or not isinstance(payload, str):
        return None
    payload = payload.strip()
    if payload.startswith("LOC:"):
        return payload[4:]
    return None


def _looks_like_tagged(parts: list[str]) -> bool:
    """Detect old tagged/pipe-delimited payloads."""
    for part in parts:
        if part.startswith(("FIL:", "B:", "M:", "C:", "H:")):
            return True
    return False


def parse_qr_payload(payload: str, *, allow_shelf: bool = False) -> Dict[str, Any]:
    """Parse a QR payload back into a dict of spool/shelf fields.

    Accepts full URLs, the current 3-line format, the previous 4-line tagged
    format, the older pipe-delimited format, and legacy plain IDs.
    If allow_shelf is True, a LOC: payload returns {"location": ...}.
    """
    if not payload or not isinstance(payload, str):
        return {}

    out: Dict[str, Any] = {}
    stripped = payload.strip()

    # URL-based QR codes (public shareable links)
    url_parsed = parse_url_qr(stripped)
    if url_parsed:
        return url_parsed

    # Shelf QR codes: handled only when explicitly allowed.
    if allow_shelf and stripped.startswith("LOC:"):
        out["location"] = stripped[4:]
        return out

    # Legacy plain-ID QR codes: no tags and no newlines.
    if "\n" not in stripped and "|" not in stripped and not _looks_like_tagged([stripped]):
        out["spool_id"] = stripped
        return out

    # Split on newlines first; fall back to pipes for older labels.
    if "\n" in stripped:
        parts = [p.strip() for p in stripped.split("\n") if p.strip()]
    else:
        parts = stripped.split("|")

    # Tagged format (previous newline or pipe-delimited versions).
    if _looks_like_tagged(parts):
        for part in parts:
            if part.startswith("FIL:"):
                out["spool_id"] = part[4:]
            elif part.startswith("B:"):
                out["brand"] = part[2:]
            elif part.startswith("M:"):
                out["material"] = part[2:].upper()
            elif part.startswith("C:"):
                out["color_name"] = part[2:]
            elif part.startswith("H:"):
                out["color_hex"] = part[2:]
        return out

    # Current 3-line human-readable format:
    #   PM-080526-68
    #   Polymaker · PLA
    #   Red
    if len(parts) >= 3:
        out["spool_id"] = parts[0]
        line2 = parts[1]
        if "·" in line2:
            brand, material = line2.split("·", 1)
            out["brand"] = brand.strip()
            out["material"] = material.strip().upper()
        else:
            out["brand"] = line2
        out["color_name"] = parts[2]
    elif parts:
        # Fallback: first line is the ID.
        out["spool_id"] = parts[0]

    return out

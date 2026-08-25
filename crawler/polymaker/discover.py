"""Discover Polymaker product URLs from the Shopify sitemap.

The real product data lives on shop.polymaker.com, so we use the Shopify
product sitemap instead of the marketing-site sitemap.

Saves:
  - crawler/polymaker/product_urls.txt

Usage:
    python3 -m crawler.polymaker.discover
"""

from __future__ import annotations

import re
from pathlib import Path

import requests

ROOT = Path(__file__).parent
SHOP_SITEMAP_INDEX = "https://shop.polymaker.com/sitemap.xml"
SHOP_PRODUCT_SITEMAP = "https://shop.polymaker.com/sitemap_products_1.xml"


def _fetch(url: str) -> str:
    resp = requests.get(url, timeout=30, headers={
        "User-Agent": "Mozilla/5.0 (compatible; FilamentInventoryBot/1.0)"
    })
    resp.raise_for_status()
    return resp.text


def _extract_urls(xml: str) -> set:
    return set(re.findall(r"<loc>([^<]+)</loc>", xml))


def discover() -> None:
    print("Discovering Shopify product URLs…")
    # The parent sitemap is a sitemap index. Pick the main products sitemap.
    index_xml = _fetch(SHOP_SITEMAP_INDEX)
    product_sitemap_urls = [u for u in _extract_urls(index_xml) if "sitemap_products" in u]
    print(f"Found product sitemaps: {len(product_sitemap_urls)}")

    product_urls: set[str] = set()
    for sm_url in product_sitemap_urls:
        # Use only the default locale (no /es/, /fr/, etc.) to avoid duplicates.
        if not sm_url.startswith("https://shop.polymaker.com/sitemap_products"):
            continue
        xml = _fetch(sm_url)
        urls = _extract_urls(xml)
        product_urls.update(urls)
        print(f"  {sm_url}: {len(urls)} URLs")

    product_urls = sorted(product_urls)
    (ROOT / "product_urls.txt").write_text("\n".join(product_urls), encoding="utf-8")
    print(f"\nSaved {len(product_urls)} product URLs → {ROOT / 'product_urls.txt'}")


if __name__ == "__main__":
    discover()

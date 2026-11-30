"""Partner gateway factory (ARC-TOP-002, BKG-API-001).

Run: set PARTNER_SITE_ID=dental, then
     uvicorn partners.gateway:create_app --factory --host 127.0.0.1 --port 8101

A booking or shop partner with partners/sites/<id>/site.json gets its template's pages
and REST routes. Partners not built yet keep the Phase 0 placeholder page + chat.
"""

from __future__ import annotations

import html
import os
from pathlib import Path

from fastapi import FastAPI

from common.config import get_site, load_config
from common.gateway import create_gateway
from partners.booking import api as booking_api
from partners.booking.api import BANNER
from partners.booking.site import has_site_data, load_site
from partners.booking.store import BookingStore, data_dir
from partners.combined import api as combined_api
from partners.shop import api as shop_api
from partners.shop.site import load_shop_site
from partners.shop.store import ShopStore


def placeholder_page(site: dict) -> str:
    name = html.escape(site["name"])
    banner = html.escape(BANNER.format(name=site["name"]))
    return f"""<!doctype html>
<html lang="en-GB">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{name}</title>
  <link rel="stylesheet" href="/common/base.css">
</head>
<body>
  <div class="demo-banner" role="note">{banner}</div>
  <header class="site-header"><h1>{name}</h1><p>Coming in a later phase</p></header>
  <main>
    <section class="card" aria-labelledby="ask-title">
      <h2 id="ask-title">Ask {name}</h2>
      <div data-chat data-placeholder="Type ping"
           data-greeting="This placeholder only answers connectivity checks."></div>
      <p class="muted">Your messages are sent to the AI provider this site uses.</p>
    </section>
  </main>
  <script type="module" src="/common/chat.js"></script>
</body>
</html>"""


def create_app(site_id: str | None = None, *, data_path: Path | str | None = None, **kwargs) -> FastAPI:
    site_id = site_id or os.environ["PARTNER_SITE_ID"]
    config = kwargs.pop("config", None) or load_config()
    reg = get_site(config, site_id)
    if reg["kind"] == "hub":
        raise ValueError("partners.gateway serves partner sites only")
    if reg["kind"] == "booking" and has_site_data(site_id):
        site = load_site(site_id, config)
        store = BookingStore(data_path or data_dir() / f"{site_id}.db")
        return create_gateway(site_id, None, config=config,
                              setup=lambda app: booking_api.install(app, site, store), **kwargs)
    if reg["kind"] == "booking+shop" and has_site_data(site_id):
        bsite, ssite = load_site(site_id, config), load_shop_site(site_id, config)
        path = data_path or data_dir() / f"{site_id}.db"
        return create_gateway(site_id, None, config=config,
                              setup=lambda app: combined_api.install(app, bsite, ssite, path), **kwargs)
    if reg["kind"] == "shop" and has_site_data(site_id):
        shop = load_shop_site(site_id, config)
        shop_store = ShopStore(data_path or data_dir() / f"{site_id}.db")
        return create_gateway(site_id, None, config=config,
                              setup=lambda app: shop_api.install(app, shop, shop_store), **kwargs)
    return create_gateway(site_id, None, config=config,
                          index_html=lambda: placeholder_page(reg), **kwargs)

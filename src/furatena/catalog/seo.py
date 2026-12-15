"""SEO helpers — JSON-LD, canonical URLs, Open Graph images."""

from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from kida.template import Markup

from furatena.catalog.freeze_documents import publication_date
from furatena.catalog.preview_security import PreviewEnvironment
from furatena.catalog.seo_cards import OG_HEIGHT, WIDTH, SocialCard

if TYPE_CHECKING:
    from furatena.catalog.models import DocNode


def docs_base_url(request_host: str | None = None) -> str:
    """Resolve the public docs origin for canonical and OG URLs."""
    preview = PreviewEnvironment.from_environment()
    if preview is not None:
        # PR environments must never inherit a production canonical origin.
        return preview.origin
    configured = os.environ.get("FURA_BASE_URL", "").strip().rstrip("/")
    if configured:
        return configured
    railway_domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "").strip().rstrip("/")
    if railway_domain:
        if "://" in railway_domain:
            return railway_domain
        return f"https://{railway_domain}"
    host = request_host or "127.0.0.1:8001"
    return f"http://{host}"


def canonical_url(base: str, path: str) -> str:
    """Build an absolute canonical URL from base origin and doc path."""
    normalized = path if path.startswith("/") else f"/{path}"
    clean_base = base.rstrip("/")
    base_path = urlsplit(clean_base).path.rstrip("/")
    if base_path and (normalized == base_path or normalized.startswith(f"{base_path}/")):
        normalized = normalized.removeprefix(base_path) or "/"
    return f"{clean_base}{normalized}"


def _image_tags(*, base: str, card: SocialCard) -> dict[str, str]:
    """Platform fields not shared with the basic document tags."""
    origin = f"{base.rstrip('/')}/og/{card.stem}"
    return {
        "og:image": f"{origin}.png",
        "og:image:type": "image/png",
        "og:image:width": str(WIDTH),
        "og:image:height": str(OG_HEIGHT),
        "og:image:alt": card.alt,
        "twitter:card": "summary_large_image",
        "twitter:image": f"{origin}.jpg",
        "twitter:image:alt": card.alt,
    }


def json_ld_article(*, node: DocNode, page_url: str, site_name: str = "Furatena") -> dict[str, Any]:
    """Build schema.org TechArticle JSON-LD for a doc page."""
    payload: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "TechArticle",
        "headline": node.title,
        "url": page_url,
        "isPartOf": {
            "@type": "WebSite",
            "name": site_name,
            "url": page_url.rsplit("/", max(1, node.url.strip("/").count("/") + 1))[0] + "/",
        },
    }
    description = (node.description or "").strip()
    if description:
        payload["description"] = description
    if day := publication_date(node.meta.get("date")):
        payload["datePublished"] = day
    if node.tags:
        payload["keywords"] = sorted(node.tags)
    return payload


def json_ld_script(payload: dict[str, Any]) -> Markup:
    """Serialize JSON-LD for embedding in ``<script type=\"application/ld+json\">``."""
    serialized = json.dumps(payload, indent=2, ensure_ascii=False)
    serialized = (
        serialized.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )
    return Markup(serialized)


def page_metadata(
    *,
    base: str,
    page_url: str,
    title: str,
    description: str,
    card: SocialCard | None,
    structured: dict[str, Any],
) -> dict[str, Any]:
    """Keep crawler tags and JSON-LD aligned on documents and public tools."""
    social = _image_tags(base=base, card=card) if card else {}
    structured.update(url=page_url, description=description)
    if social:
        structured["image"] = social["og:image"]
    return {
        "canonical_url": page_url,
        "page_title": title,
        "page_description": description,
        "og_type": "article" if structured["@type"] == "TechArticle" else "website",
        "og_image_url": social.get("og:image", ""),
        "social_tags": [
            {
                "id": field.replace(":", "-"),
                "field": field,
                "value": value,
                "open_graph": field.startswith("og:"),
            }
            for field, value in social.items()
        ],
        "json_ld": json_ld_script(structured),
    }

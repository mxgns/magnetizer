"""Full-contents XML export of every post and special page (build.py --export)."""

import xml.etree.ElementTree as ET

from magnetizer.content import resized_filename as _resized_filename


def export_filename(generated):
    return f"full-contents-{generated.isoformat()}.xml"


def _add_entry(root, tag, post, site_url, attrs):
    el = ET.SubElement(root, tag, {k: v for k, v in attrs.items() if v is not None})
    el.set("url", f"{site_url}/{post.url}")
    for key in ("date", "updated"):
        value = getattr(post, key)
        if value:
            el.set(key, value)
    if post.title:
        ET.SubElement(el, "title").text = post.title
    if post.name:
        ET.SubElement(el, "name").text = post.name
    if post.images:
        images = ET.SubElement(el, "images")
        for img in post.images:
            ET.SubElement(images, "image", {
                "src": f"{site_url}/{_resized_filename(img.filename)}",
                "alt": img.alt,
            })
    ET.SubElement(el, "content").text = post.body_html


def render_export(posts, special_pages, config, generated):
    site_url = config["site_url"].rstrip("/")
    root = ET.Element("export", {
        "site_name": config["site_name"],
        "site_url": site_url,
        "generated": generated.isoformat(),
    })
    for post in posts:
        _add_entry(root, "post", post, site_url, {
            "id": str(post.id),
            "type": post.post_type,
            "category": post.category,
            "draft": "true" if post.is_draft else None,
        })
    for page in special_pages:
        _add_entry(root, "page", page, site_url, {"name": str(page.id)})
    ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"

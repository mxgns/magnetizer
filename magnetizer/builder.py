import re
import shutil
import sys
import time
from dataclasses import replace as _replace
from datetime import datetime as _datetime
from pathlib import Path

from magnetizer.config import load_config
from magnetizer.metadata import load_metadata
from magnetizer.content import (
    _IMAGE_EXT_RE,
    _strip_scripts_bytes,
    parse_comment,
    parse_post,
    resized_filename,
    special_page_comment_pattern,
    special_page_image_pattern,
    thumbnail_filename,
)
from magnetizer.dynamic import compute_base_values, compute_word_count, expand_shortcodes, format_int, wrap_scalar
from magnetizer.image import image_dimensions, resize_image, source_image_dimensions
from magnetizer.manifest import (
    get_changed_post_ids,
    get_changed_resource_filenames,
    is_file_changed,
    load_manifest,
    save_manifest,
)
from magnetizer.render import (
    canonical_url,
    category_page_url,
    gallery_page_url,
    index_page_url,
    post_display_text,
    render_archive_page_content,
    render_category_page_content,
    render_gallery_page_content,
    render_index_page_content,
    render_navigation,
    render_page_meta_description,
    render_page_title,
    render_post_page_content,
    render_random_page_content,
    render_random_page_script,
    render_search_page_content,
    render_template,
)
from magnetizer.export import export_filename, render_export
from magnetizer.feed import render_feed
from magnetizer.linkcheck import check_internal_links
from magnetizer.posts_index import render_posts_index
from magnetizer.sitemap import render_sitemap, render_robots_txt
from magnetizer.validate import validate_config, validate_content, validate_metadata, validate_project

_FLUSH_PRESERVE = {'.git', 'CNAME', '.nojekyll'}


def _error(msg):
    print(f"\033[31mERROR\033[0m: {msg}", file=sys.stderr)
    sys.exit(1)


def _check_no_invalid_posts(published_posts_sorted_desc, special_page_posts, not_found_post=None):
    for post in published_posts_sorted_desc:
        if post.post_type is None:
            _error(f"post {post.id} has no title, no images and no content — it needs at least one")
    for post in special_page_posts:
        if post.post_type is None:
            _error(f"special page '{post.id}' has no title, no images and no content — it needs at least one")
    if not_found_post is not None and not_found_post.post_type is None:
        _error(f"the 404 page '{not_found_post.id}' has no title, no images and no content — it needs at least one")


def _not_found_page_name(config):
    """The 404 page's content-file stem (e.g. "error-404" for
    404-page-input-filename: error-404.md), or None if not configured."""
    input_filename = config.get("404-page-input-filename")
    return Path(input_filename).stem if input_filename else None


def _lastmod(paths):
    mtimes = [p.stat().st_mtime for p in paths if p.exists()]
    if not mtimes:
        return None
    return _datetime.fromtimestamp(max(mtimes)).strftime('%Y-%m-%d')


def _post_ids_in_content(content_dir):
    ids = set()
    for f in content_dir.iterdir():
        m = re.match(r'^(\d+)', f.name)
        if m:
            ids.add(int(m.group(1)))
    return ids


def _image_filenames_for_post(content_dir, post_id):
    pattern = re.compile(rf'^{post_id}-image-\d{{2}}\.({_IMAGE_EXT_RE})$')
    return sorted(
        f.name for f in content_dir.iterdir() if pattern.match(f.name)
    )


_ORPHAN_COMMENT_PATTERN = re.compile(r'^([1-9]\d*)-comment-\d{2}\.md$')


def _comment_filenames_for_post(content_dir, post_id):
    pattern = re.compile(rf'^{post_id}-comment-\d{{2}}\.md$')
    return sorted(
        f.name for f in content_dir.iterdir() if pattern.match(f.name)
    )


def _load_comments(content_dir, filenames, site_url=""):
    return [
        parse_comment((content_dir / name).read_text(), name, site_url)
        for name in filenames
    ]


def _orphan_comment_warnings(content_dir, published_post_ids):
    warnings = []
    for f in sorted(content_dir.iterdir(), key=lambda f: f.name):
        m = _ORPHAN_COMMENT_PATTERN.match(f.name)
        if m and int(m.group(1)) not in published_post_ids:
            warnings.append(("build", f"Comment '{f.name}' has no matching post {m.group(1)}.md in content/"))
    return warnings


_IMAGE_ROW_RE = re.compile(
    r'<div class="image-row">'
    r'<figure><img src="([^"]+)"([^>]*)></figure>'
    r'<figure><img src="([^"]+)"([^>]*)></figure>'
    r'</div>'
)


def _image_row_aspect_ratio(resized_src, originals_by_resized_name, content_dir):
    """The real aspect ratio (width/height) of a paired image, keyed by the
    resized filename its <img src> uses -- or None if it can't be determined
    (an SVG, whose vector dimensions aren't comparable to a raster image's
    pixel ones), in which case the pair falls back to an even split."""
    original = originals_by_resized_name.get(resized_src)
    if original is None or original.lower().endswith('.svg'):
        return None
    w, h = source_image_dimensions(content_dir / original)
    return w / h


def _apply_image_row_ratios(body_html, images, content_dir):
    """Weight each figure in a paired {{ image N }} {{ image M }} row by its
    image's own aspect ratio, so -- since height = row_width * ratio /
    (ratio1 + ratio2) for both figures alike -- the two end up exactly the
    same height with no cropping, the narrower-ratio image simply rendering
    narrower. Left alone (even split, via the row's own CSS default) when
    either image's ratio can't be determined, e.g. an SVG in the pair."""
    if not body_html or '<div class="image-row">' not in body_html:
        return body_html
    originals_by_resized_name = {resized_filename(image.filename): image.filename for image in images}

    def _replace(m):
        src1, attrs1, src2, attrs2 = m.groups()
        ratio1 = _image_row_aspect_ratio(src1, originals_by_resized_name, content_dir)
        ratio2 = _image_row_aspect_ratio(src2, originals_by_resized_name, content_dir)
        if ratio1 is None or ratio2 is None:
            return m.group(0)
        return (
            f'<div class="image-row">'
            f'<figure style="flex-grow:{ratio1:.4f}"><img src="{src1}"{attrs1}></figure>'
            f'<figure style="flex-grow:{ratio2:.4f}"><img src="{src2}"{attrs2}></figure>'
            f'</div>'
        )

    return _IMAGE_ROW_RE.sub(_replace, body_html)


def _load_post(content_dir, post_id, site_url=""):
    md_path = content_dir / f"{post_id}.md"
    md_text = md_path.read_text()
    images = _image_filenames_for_post(content_dir, post_id)
    comments = _load_comments(content_dir, _comment_filenames_for_post(content_dir, post_id), site_url)
    post = parse_post(md_text, post_id, images, site_url, comments=comments)
    post.body_html = _apply_image_row_ratios(post.body_html, post.images, content_dir)
    if post.excerpt_html is not None:
        post.excerpt_html = _apply_image_row_ratios(post.excerpt_html, post.images, content_dir)
    return post


def _delete_post_files(dist_dir, post_id):
    for f in list(dist_dir.iterdir()):
        if re.match(rf'^{post_id}[-.]', f.name):
            f.unlink()


def _delete_special_page_image_files(dist_dir, name):
    pattern = re.compile(rf'^{re.escape(name)}-image-')
    for f in list(dist_dir.iterdir()):
        if pattern.match(f.name):
            f.unlink()


def _delete_paginated_files(dist_dir, prefix):
    """Delete every existing {prefix}.html / {prefix}-{N}.html in dist_dir, for
    any N -- called before rewriting a listing kind's current page range, so a
    page beyond the new total (or the listing's own page 1, if it has no
    pages at all any more) never lingers once it's no longer being written."""
    pattern = re.compile(rf'^{re.escape(prefix)}(-\d+)?\.html$')
    for f in list(dist_dir.iterdir()):
        if pattern.match(f.name):
            f.unlink()


def _build_post_images(images, content_dir, dist_dir, config):
    for image in images:
        if image.filename.lower().endswith('.svg'):
            svg = (content_dir / image.filename).read_bytes()
            (dist_dir / image.filename).write_bytes(_strip_scripts_bytes(svg))
        else:
            stem, _, ext = image.filename.rpartition('.')
            resize_image(
                content_dir / image.filename,
                dist_dir / f"{stem}-resized.{ext}",
                max_dimension=config["image_max_dimension"],
                quality=config["image_quality"],
            )
            resize_image(
                content_dir / image.filename,
                dist_dir / f"{stem}-thumb.{ext}",
                max_dimension=config["thumbnail_max_dimension"],
                quality=config["thumbnail_quality"],
            )


def _build_post(post, dist_dir, content_dir, config):
    _delete_post_files(dist_dir, post.id)
    _build_post_images(post.images, content_dir, dist_dir, config)


def _neighbor_post_ids(post_id, all_post_ids_sorted_desc):
    if post_id in all_post_ids_sorted_desc:
        pos = all_post_ids_sorted_desc.index(post_id)
        neighbors = []
        if pos > 0:
            neighbors.append(all_post_ids_sorted_desc[pos - 1])
        if pos + 1 < len(all_post_ids_sorted_desc):
            neighbors.append(all_post_ids_sorted_desc[pos + 1])
        return neighbors
    else:
        # Deleted post: find its closest neighbors by value in the remaining list.
        # all_post_ids_sorted_desc is descending, so the first id found scanning in
        # that order that's below post_id is the *largest* such id -- the closest
        # one -- and symmetrically the first found scanning in reverse (ascending)
        # that's above post_id is the *smallest* such id, again the closest one.
        newer = next((p for p in reversed(all_post_ids_sorted_desc) if p > post_id), None)
        older = next((p for p in all_post_ids_sorted_desc if p < post_id), None)
        return [p for p in [newer, older] if p is not None]


def _warn_if_missing_category(post, categories):
    if categories and not post.category:
        return "No category"
    return None


def _warn_if_invalid_category(post, categories):
    if categories and post.category and post.category not in categories:
        return f"Unknown category: '{post.category}'"
    return None


def _warn_if_missing_alt_texts(post):
    if post.images and any(not img.alt for img in post.images):
        return "Missing alt text"
    return None


def _warn_if_title_and_name_set(post):
    if post.title and post.name:
        return "Title and name both set"
    return None


def _warn_if_title_without_image_or_content(post):
    has_content = bool(post.body_html and post.body_html.strip())
    if post.title and not post.images and not has_content:
        return "Title but no image or content"
    return None


_DEEP_HEADING_PATTERN = re.compile(r'<h([3-6])[ >]', re.IGNORECASE)


def _warn_if_heading_too_deep(post):
    levels = sorted({int(m.group(1)) for m in _DEEP_HEADING_PATTERN.finditer(post.body_html)})
    if levels:
        tags = ", ".join(f"<h{level}>" for level in levels)
        return f"Deep headings: {tags}"
    return None


def _make_related_resolver(posts_cache, special_page_posts_by_name, values):
    """Returns resolve(post) -> (related Post objects, warnings) for a post's
    `related` front matter. Numeric ids look up posts, names look up special
    pages; missing ids and drafts are skipped with a warning; a self-reference
    resolves to the post itself (rendered unlinked).

    Each target is returned as a copy with its body's shortcodes expanded, so
    an untitled target's excerpt-based link text never shows a literal
    shortcode -- cached bodies are only expanded for pages rebuilt this run
    (and special pages' never are), so this can't rely on build order."""
    def resolve(post):
        resolved, ws = [], []
        for ref in post.related:
            if ref == post.id:
                target = post
            elif isinstance(ref, int):
                target = posts_cache.get(ref)
                if target is None:
                    ws.append(f"Related posts: post {ref} not found, skipped")
                    continue
                if target.is_draft:
                    ws.append(f"Related posts: post {ref} is a draft, skipped")
                    continue
            else:
                target = special_page_posts_by_name.get(ref)
                if target is None:
                    ws.append(f"Related posts: page '{ref}' not found, skipped")
                    continue
            expanded_body, _ = expand_shortcodes(target.body_html, values, f"{target.id}.md", None)
            resolved.append(_replace(target, body_html=expanded_body))
        return resolved, ws
    return resolve


def _no_related(post):
    return [], []


def _adjacent_post_urls(post_id, post_ids_sorted_desc):
    pos = post_ids_sorted_desc.index(post_id)
    newer_url = f"{post_ids_sorted_desc[pos - 1]}.html" if pos > 0 else None
    older_url = f"{post_ids_sorted_desc[pos + 1]}.html" if pos + 1 < len(post_ids_sorted_desc) else None
    return newer_url, older_url


def _page_id(filename):
    return filename.rsplit('.', 1)[0]


def _metadata_title(metadata, key, default):
    return (metadata or {}).get(key, {}).get("title") or default


def _metadata_description(metadata, key):
    return (metadata or {}).get(key, {}).get("description")


def _write_paginated_page(dist_dir, config, template, filename, title, content_html, description, page_num):
    """Render and write one page of a paginated listing (index/category/gallery)
    -- the single source of truth for the canonical/meta_description/navigation
    plumbing shared by all three, which otherwise differ only in how title and
    content_html are computed."""
    html = render_template(
        template, title=title, content=content_html,
        canonical=canonical_url(config["site_url"], filename),
        meta_description=render_page_meta_description(description, page_num),
        navigation=render_navigation(config["navigation"], filename),
        page_id=_page_id(filename),
    )
    (dist_dir / filename).write_text(html)


def _write_post_html(post, dist_dir, config, template, newer_url=None, older_url=None, categories=None, related_posts=None):
    content_html = render_post_page_content(post, newer_url=newer_url, older_url=older_url, categories=categories, ai_disclosure_html=config["ai_disclosure_html"], related_posts=related_posts)
    title = render_page_title(config["site_name"], post_display_text(post), page_num=None)
    filename = f"{post.id}.html"
    html = render_template(template, title=title, content=content_html,
                           canonical=canonical_url(config["site_url"], filename),
                           meta_description=post.meta_description,
                           navigation=render_navigation(config["navigation"], filename),
                           is_noindex=(post.is_noindex or post.is_draft), page_id=_page_id(filename))
    (dist_dir / filename).write_text(html)


def _write_index_pages(posts_sorted_desc, dist_dir, config, template, categories=None, metadata=None):
    per_page = config["posts_per_page"]
    total = len(posts_sorted_desc)
    total_pages = max(1, (total + per_page - 1) // per_page)
    index_title = _metadata_title(metadata, "index", None)
    index_description = _metadata_description(metadata, "index")

    _delete_paginated_files(dist_dir, "index")
    for page_num in range(1, total_pages + 1):
        slice_ = posts_sorted_desc[(page_num - 1) * per_page: page_num * per_page]
        content_html = render_index_page_content(slice_, page_num, total_pages, categories=categories, ai_disclosure_html=config["ai_disclosure_html"], images_per_post=config["images_per_post"])
        title = render_page_title(config["site_name"], None, page_num=page_num, index_title=index_title)
        filename = index_page_url(page_num)
        _write_paginated_page(dist_dir, config, template, filename, title, content_html, index_description, page_num)


def _category_pages(posts_sorted_desc, categories, per_page):
    """Yield (slug, display_name, category_posts, total_pages) for each configured
    category with at least one matching post — the single source of truth for
    category pagination, shared by rendering, build logging, and the sitemap."""
    for slug, category in categories.items():
        category_posts = [p for p in posts_sorted_desc if p.category == slug]
        if not category_posts:
            continue
        total_pages = max(1, (len(category_posts) + per_page - 1) // per_page)
        yield slug, category["name"], category_posts, total_pages


def _write_category_pages(posts_sorted_desc, dist_dir, config, template, metadata=None):
    categories = config["categories"]
    if not categories:
        return
    per_page = config["posts_per_page"]
    # Every configured slug, not just ones with posts this build -- a category
    # that just became empty still needs its own stale page 1 (and beyond)
    # cleaned up, even though the loop below has nothing to write back for it.
    for slug in categories:
        _delete_paginated_files(dist_dir, slug)
    for slug, display_name, category_posts, total_pages in _category_pages(posts_sorted_desc, categories, per_page):
        title_text = _metadata_title(metadata, slug, display_name)
        description = _metadata_description(metadata, slug)
        for page_num in range(1, total_pages + 1):
            slice_ = category_posts[(page_num - 1) * per_page: page_num * per_page]
            content_html = render_category_page_content(
                slice_, display_name, slug, page_num, total_pages, categories=categories,
                ai_disclosure_html=config["ai_disclosure_html"], images_per_post=config["images_per_post"]
            )
            title = render_page_title(config["site_name"], title_text, page_num=None)
            filename = category_page_url(slug, page_num)
            _write_paginated_page(dist_dir, config, template, filename, title, content_html, description, page_num)


def _gallery_photos(posts_sorted_desc, dist_dir):
    """Every raster photo across all published posts (top-level and inline
    alike — see the Gallery page spec), newest post first, image number
    descending within a post (surfacing each post's highest-numbered photo
    first). Special-page images never contribute, since posts_sorted_desc
    only ever holds published posts."""
    photos = []
    for post in posts_sorted_desc:
        for image in reversed(post.images):
            if image.filename.lower().endswith('.svg'):
                continue
            thumb_name = thumbnail_filename(image.filename)
            width, height = image_dimensions(dist_dir / thumb_name)
            photos.append({
                "post_id": post.id,
                "post_url": post.url,
                "source": image.filename,
                "full": resized_filename(image.filename),
                "thumb": thumb_name,
                "alt": image.alt,
                "width": width,
                "height": height,
            })
    return photos


def _gallery_pages(photos, per_page):
    """Yield (page_num, photos_slice, total_pages) for each gallery page —
    the single source of truth for gallery pagination, shared by rendering,
    build logging, the sitemap and posts.json. Paginates strictly by photo
    count, so a post's photos can straddle a page boundary."""
    total = len(photos)
    if not total:
        return
    total_pages = max(1, (total + per_page - 1) // per_page)
    for page_num in range(1, total_pages + 1):
        yield page_num, photos[(page_num - 1) * per_page: page_num * per_page], total_pages


def _write_gallery_pages(photos, dist_dir, config, template, metadata=None):
    per_page = config["gallery_per_page"]
    title_text = _metadata_title(metadata, "gallery", "Photo archive")
    description = _metadata_description(metadata, "gallery")
    _delete_paginated_files(dist_dir, "gallery")
    for page_num, slice_, total_pages in _gallery_pages(photos, per_page):
        content_html = render_gallery_page_content(slice_, page_num, total_pages)
        title = render_page_title(config["site_name"], title_text, page_num=None)
        filename = gallery_page_url(page_num)
        _write_paginated_page(dist_dir, config, template, filename, title, content_html, description, page_num)


def _special_page_image_filenames(content_dir, name):
    pattern = special_page_image_pattern(name)
    return sorted(f.name for f in content_dir.iterdir() if pattern.match(f.name))


def _special_page_comment_filenames(content_dir, name):
    pattern = special_page_comment_pattern(name)
    return sorted(f.name for f in content_dir.iterdir() if pattern.match(f.name))


def _load_special_page_post(content_dir, name, site_url=""):
    md_text = (content_dir / f"{name}.md").read_text()
    images = _special_page_image_filenames(content_dir, name)
    comments = _load_comments(content_dir, _special_page_comment_filenames(content_dir, name), site_url)
    post = parse_post(md_text, name, images, site_url, comments=comments)
    post.body_html = _apply_image_row_ratios(post.body_html, post.images, content_dir)
    if post.excerpt_html is not None:
        post.excerpt_html = _apply_image_row_ratios(post.excerpt_html, post.images, content_dir)
    # draft only applies to regular posts -- parse_post doesn't know the
    # difference, so force it off here rather than leave a stray `draft: true`
    # in a special page's frontmatter silently doing something.
    post.is_draft = False
    return post


def _build_special_page(name, content_dir, dist_dir, config, template, values, warn, output_filename=None, skip_images=False, resolve_related=_no_related):
    post = _load_special_page_post(content_dir, name, config["site_url"])
    ws = [
        w for w in [
            _warn_if_heading_too_deep(post),
            _warn_if_missing_alt_texts(post),
            _warn_if_title_and_name_set(post),
            _warn_if_title_without_image_or_content(post),
        ] if w
    ]
    related_posts, related_ws = resolve_related(post)
    ws.extend(related_ws)

    expanded_body, used_names = expand_shortcodes(post.body_html, values, f"{name}.md", warn)
    post.body_html = expanded_body
    dynamic_flag = bool(used_names)

    if not skip_images:
        _delete_special_page_image_files(dist_dir, name)
        _build_post_images(post.images, content_dir, dist_dir, config)

    content_html = render_post_page_content(post, ai_disclosure_html=config["ai_disclosure_html"], related_posts=related_posts)
    title = render_page_title(config["site_name"], post_display_text(post), page_num=None)
    filename = output_filename or f"{name}.html"
    html = render_template(template, title=title, content=content_html,
                           canonical=canonical_url(config["site_url"], filename),
                           meta_description=post.meta_description,
                           navigation=render_navigation(config["navigation"], filename),
                           is_noindex=post.is_noindex, page_id=_page_id(filename))
    (dist_dir / filename).write_text(html)
    return ws, dynamic_flag


def _special_page_changed(content_dir, manifest, md_name, patterns=()):
    relevant = {md_name}
    for pattern in patterns:
        for f in content_dir.iterdir():
            if pattern.match(f.name):
                relevant.add(f.name)
        for name in manifest:
            if pattern.match(name):
                relevant.add(name)
    for name in relevant:
        if is_file_changed(manifest, name, content_dir / name):
            return True
    return False


def _sync_resources(resources_dir, dist_dir, changed_filenames, replace=False):
    src = Path(resources_dir)
    dest = dist_dir / "resources"
    if replace:
        if dest.exists():
            shutil.rmtree(dest)
        if src.exists():
            shutil.copytree(src, dest)
            return sorted(f.name for f in dest.iterdir() if not f.name.startswith('.')), []
        return [], []
    if not dest.exists():
        dest.mkdir()
    copied, deleted = [], []
    for name in sorted(changed_filenames):
        src_file = src / name
        dest_file = dest / name
        if src_file.exists():
            shutil.copy2(src_file, dest_file)
            copied.append(name)
        elif dest_file.exists():
            dest_file.unlink()
            deleted.append(name)
    return copied, deleted


def _flush_dist(dist_dir, manifest_path):
    for item in dist_dir.iterdir():
        if item.name in _FLUSH_PRESERVE:
            continue
        if item.is_dir():
            shutil.rmtree(item)
        else:
            item.unlink()
    if manifest_path.exists():
        manifest_path.unlink()


def _load_content(content_dir, config):
    all_post_ids_sorted_desc = sorted(_post_ids_in_content(content_dir), reverse=True)

    posts_cache = {}
    for pid in all_post_ids_sorted_desc:
        if (content_dir / f"{pid}.md").exists():
            posts_cache[pid] = _load_post(content_dir, pid, config["site_url"])

    # Every post that has a real .md file, draft or not -- build mechanics (the
    # invalid-post check, orphan-comment matching, --refresh's scope) treat a
    # draft as a completely normal post.
    buildable_post_ids_sorted_desc = [
        pid for pid in all_post_ids_sorted_desc
        if pid in posts_cache
    ]
    buildable_posts_sorted_desc = [posts_cache[pid] for pid in buildable_post_ids_sorted_desc]

    # Narrows buildable to exclude drafts -- every public-facing listing (index,
    # category, feed, gallery, sitemap, archive, posts.json, dynamic
    # counts) and next/previous navigation are scoped to this list instead.
    published_post_ids_sorted_desc = [
        pid for pid in buildable_post_ids_sorted_desc
        if not posts_cache[pid].is_draft
    ]
    published_posts_sorted_desc = [posts_cache[pid] for pid in published_post_ids_sorted_desc]

    # {{ ai_post_list }} also draws on ai_assisted special pages (e.g. an About page) —
    # every other dynamic value stays scoped to published posts only.
    special_page_posts = [
        _load_special_page_post(content_dir, name, config["site_url"])
        for name in config["special_pages"]
        if (content_dir / f"{name}.md").exists()
    ]
    special_page_posts_by_name = {p.id: p for p in special_page_posts}

    not_found_name = _not_found_page_name(config)
    not_found_post = (
        _load_special_page_post(content_dir, not_found_name, config["site_url"])
        if not_found_name else None
    )

    return (
        all_post_ids_sorted_desc, posts_cache,
        buildable_post_ids_sorted_desc, buildable_posts_sorted_desc,
        published_post_ids_sorted_desc, published_posts_sorted_desc,
        special_page_posts, special_page_posts_by_name, not_found_post,
    )


def _compute_dynamic_values(published_posts_sorted_desc, special_page_posts, build_date, build_datetime, warnings):
    base_values = compute_base_values(
        published_posts_sorted_desc, build_date, build_datetime,
        warn=lambda msg: warnings.append(("build", msg)),
        ai_post_list_candidates=published_posts_sorted_desc + special_page_posts,
        favourite_post_list_candidates=published_posts_sorted_desc + special_page_posts,
    )
    total_words = compute_word_count(published_posts_sorted_desc, base_values)
    return {**base_values, "word_count": wrap_scalar("word_count", format_int(total_words))}


def _determine_full_build_scope(changed_post_ids, content_dir, manifest, prev_pages, config, all_post_ids_sorted_desc, published_post_ids_sorted_desc, posts_cache=None, special_pages_by_name=None):
    neighbor_ids = {
        n
        for pid in changed_post_ids
        for n in _neighbor_post_ids(pid, published_post_ids_sorted_desc)
    }
    # Dynamic-flagged pages are only pulled in when something that could have
    # changed their computed values actually changed this build (a post or a
    # special page) — otherwise a build with zero changes anywhere would still
    # needlessly rebuild every dynamic page, every single time.
    special_page_checks = [(name, f"{name}.md") for name in config["special_pages"]]
    not_found_name = _not_found_page_name(config)
    if not_found_name:
        special_page_checks.append((not_found_name, config["404-page-input-filename"]))
    changed_special_names = {
        name for name, md_name in special_page_checks
        if _special_page_changed(content_dir, manifest, md_name, [special_page_image_pattern(name), special_page_comment_pattern(name)])
    }
    any_relevant_change = bool(changed_post_ids) or bool(changed_special_names)
    if any_relevant_change:
        forced_dynamic_ids = {
            pid for pid in all_post_ids_sorted_desc
            if prev_pages.get(f"{pid}.html", {}).get("dynamic")
        }
    else:
        forced_dynamic_ids = set()
    # Related posts are one-way: a page linking to a changed (or deleted) post
    # or special page shows its display text, so it has to be rebuilt too.
    # A deleted special page has also left config, so it isn't in
    # special_page_checks -- spot it as a non-numeric .md the last build saw.
    deleted_special_names = {
        key[:-3] for key in manifest
        if key.endswith(".md") and not key[:-3].isdecimal() and not (content_dir / key).exists()
    }
    changed_refs = set(changed_post_ids) | changed_special_names | deleted_special_names
    related_linker_ids = {
        pid for pid, post in (posts_cache or {}).items()
        if changed_refs.intersection(post.related)
    }
    related_stale_pages = {
        name for name, page in (special_pages_by_name or {}).items()
        if changed_refs.intersection(page.related)
    }
    post_ids_to_build = changed_post_ids | neighbor_ids | forced_dynamic_ids | related_linker_ids
    return post_ids_to_build, any_relevant_change, related_stale_pages


def _prepare_post_for_render(post, page_filename, config, values, pages_dynamic_updates, warnings, resolve_related=_no_related):
    def _warn_post(msg, _page_filename=page_filename):
        warnings.append((_page_filename, msg))

    expanded_body, used_names = expand_shortcodes(post.body_html, values, f"{post.id}.md", _warn_post)
    post.body_html = expanded_body
    if post.excerpt_html is not None:
        # excerpt_html is always rendered from a prefix of the same source text as
        # body_html, so any shortcode issue in it already warned once above — don't
        # warn a second time for the same occurrence.
        expanded_excerpt, _ = expand_shortcodes(post.excerpt_html, values, f"{post.id}.md", None)
        post.excerpt_html = expanded_excerpt
    pages_dynamic_updates[page_filename] = {"dynamic": bool(used_names)}

    post_warnings = [
        w for w in [
            _warn_if_missing_alt_texts(post),
            _warn_if_title_and_name_set(post),
            _warn_if_title_without_image_or_content(post),
            _warn_if_missing_category(post, config["categories"]),
            _warn_if_invalid_category(post, config["categories"]),
            _warn_if_heading_too_deep(post),
        ] if w
    ]
    related_posts, related_ws = resolve_related(post)
    for msg in post_warnings + related_ws:
        warnings.append((page_filename, msg))
    return related_posts


def _build_changed_posts(post_ids_to_build, changed_post_ids, posts_cache, manifest, published_post_ids_sorted_desc, content_dir, dist_dir, config, template, values, pages_dynamic_updates, deleted_page_filenames, warnings, log, resolve_related=_no_related):
    created = updated = deleted = 0

    for post_id in post_ids_to_build:
        md_path = content_dir / f"{post_id}.md"
        if not md_path.exists():
            if post_id in changed_post_ids:
                _delete_post_files(dist_dir, post_id)
                deleted += 1
                deleted_page_filenames.add(f"{post_id}.html")
                log(("REMOVED", f"{post_id}.html"))
            continue

        action = "UPDATED" if f"{post_id}.md" in manifest else "CREATED"
        if post_id in changed_post_ids:
            if action == "UPDATED":
                updated += 1
            else:
                created += 1

        post = posts_cache[post_id]
        page_filename = f"{post_id}.html"
        related_posts = _prepare_post_for_render(post, page_filename, config, values, pages_dynamic_updates, warnings, resolve_related)

        src_sizes = {img.filename: (content_dir / img.filename).stat().st_size for img in post.images}
        _build_post(post, dist_dir, content_dir, config)
        for image in post.images:
            if not image.filename.lower().endswith('.svg'):
                stem, _, ext = image.filename.rpartition('.')
                resized_name = f"{stem}-resized.{ext}"
                dest_size = (dist_dir / resized_name).stat().st_size
                log(("RESIZED", resized_name, src_sizes[image.filename], dest_size))
                thumb_name = f"{stem}-thumb.{ext}"
                thumb_size = (dist_dir / thumb_name).stat().st_size
                log(("THUMBNAIL", thumb_name, src_sizes[image.filename], thumb_size))
        # A draft has no prev/next nav -- it isn't in published_post_ids_sorted_desc
        # at all, so _adjacent_post_urls' plain .index() lookup would raise.
        newer_url, older_url = (None, None) if post.is_draft else _adjacent_post_urls(post_id, published_post_ids_sorted_desc)
        _write_post_html(post, dist_dir, config, template, newer_url=newer_url, older_url=older_url, categories=config["categories"], related_posts=related_posts)
        log((action, f"{post_id}.html", post.char_count, post.post_type == "note", len(post.images), post.is_draft))

    return created, updated, deleted


def _refresh_posts(post_ids_to_refresh, posts_cache, published_post_ids_sorted_desc, dist_dir, config, template, values, pages_dynamic_updates, warnings, log, resolve_related=_no_related):
    """Re-renders each post's HTML from its already-built images -- no resizing,
    no manifest/content-change bookkeeping. For --refresh: iterating on generator
    or template code without paying the image-processing cost of a real rebuild."""
    for post_id in post_ids_to_refresh:
        post = posts_cache[post_id]
        page_filename = f"{post_id}.html"
        related_posts = _prepare_post_for_render(post, page_filename, config, values, pages_dynamic_updates, warnings, resolve_related)

        newer_url, older_url = (None, None) if post.is_draft else _adjacent_post_urls(post_id, published_post_ids_sorted_desc)
        _write_post_html(post, dist_dir, config, template, newer_url=newer_url, older_url=older_url, categories=config["categories"], related_posts=related_posts)
        log(("UPDATED", f"{post_id}.html", post.char_count, post.post_type == "note", len(post.images), post.is_draft))


def _rebuild_stale_special_pages(config, content_dir, dist_dir, template, values, manifest, prev_pages, any_relevant_change, pages_dynamic_updates, warnings, log, force=False, related_stale_pages=frozenset(), resolve_related=_no_related):
    specials_rebuilt = False
    for name in config["special_pages"]:
        page_filename = f"{name}.html"
        really_changed = _special_page_changed(content_dir, manifest, f"{name}.md", [special_page_image_pattern(name), special_page_comment_pattern(name)])
        should_build = force or really_changed or name in related_stale_pages
        if not should_build and any_relevant_change:
            should_build = bool(prev_pages.get(page_filename, {}).get("dynamic"))
        if should_build:
            def _warn_special(msg, _page_filename=page_filename):
                warnings.append((_page_filename, msg))

            # skip_images is safe whenever this page's own files didn't actually
            # change -- it's only being rebuilt because of something else (a forced
            # refresh, or a dynamic-value change elsewhere), so its images are
            # already sitting in dist/ from the build that did last touch it.
            ws, dynamic_flag = _build_special_page(name, content_dir, dist_dir, config, template, values, _warn_special, skip_images=not really_changed, resolve_related=resolve_related)
            for w in ws:
                warnings.append((page_filename, w))
            log(("UPDATED", page_filename))
            pages_dynamic_updates[page_filename] = {"dynamic": dynamic_flag}
            specials_rebuilt = True
    return specials_rebuilt


def _rebuild_stale_not_found_page(config, content_dir, dist_dir, template, values, manifest, prev_pages, any_relevant_change, pages_dynamic_updates, warnings, log, force=False, related_stale_pages=frozenset(), resolve_related=_no_related):
    name = _not_found_page_name(config)
    if not name:
        return False
    output_filename = config["404-page-output-filename"]
    really_changed = _special_page_changed(content_dir, manifest, config["404-page-input-filename"], [special_page_image_pattern(name), special_page_comment_pattern(name)])
    should_build = force or really_changed or name in related_stale_pages
    if not should_build and any_relevant_change:
        should_build = bool(prev_pages.get(output_filename, {}).get("dynamic"))
    if not should_build:
        return False

    def _warn_special(msg, _page_filename=output_filename):
        warnings.append((_page_filename, msg))

    ws, dynamic_flag = _build_special_page(name, content_dir, dist_dir, config, template, values, _warn_special, output_filename=output_filename, skip_images=not really_changed, resolve_related=resolve_related)
    for w in ws:
        warnings.append((output_filename, w))
    log(("UPDATED", output_filename))
    pages_dynamic_updates[output_filename] = {"dynamic": dynamic_flag}
    return True


def _write_generated_pages(published_posts_sorted_desc, special_page_posts, dist_dir, config, template, log, build_date, build_datetime, photos, metadata=None):
    _write_index_pages(published_posts_sorted_desc, dist_dir, config, template, categories=config["categories"], metadata=metadata)
    per_page = config["posts_per_page"]
    total_pages = max(1, (len(published_posts_sorted_desc) + per_page - 1) // per_page)
    for page_num in range(1, total_pages + 1):
        log(("UPDATED", index_page_url(page_num)))
    _write_category_pages(published_posts_sorted_desc, dist_dir, config, template, metadata=metadata)
    categories = config["categories"]
    for slug, _, _, total_cat_pages in _category_pages(published_posts_sorted_desc, categories, per_page):
        for page_num in range(1, total_cat_pages + 1):
            log(("UPDATED", category_page_url(slug, page_num)))
    _write_gallery_pages(photos, dist_dir, config, template, metadata=metadata)
    for page_num, _, _ in _gallery_pages(photos, config["gallery_per_page"]):
        log(("UPDATED", gallery_page_url(page_num)))
    (dist_dir / "feed.xml").write_text(render_feed(published_posts_sorted_desc, config))
    log(("UPDATED", "feed.xml"))
    archive_html = render_template(
        template,
        title=render_page_title(config["site_name"], _metadata_title(metadata, "archive", "Archive"), page_num=None),
        content=render_archive_page_content(
            published_posts_sorted_desc, categories=config["categories"],
            build_date=build_date, build_datetime=build_datetime, posts_per_page=config["posts_per_page"],
            photos=photos, special_pages=special_page_posts,
        ),
        canonical=canonical_url(config["site_url"], "archive.html"),
        meta_description=_metadata_description(metadata, "archive"),
        navigation=render_navigation(config["navigation"], "archive.html"),
        page_id="archive",
    )
    (dist_dir / "archive.html").write_text(archive_html)
    log(("UPDATED", "archive.html"))

    search_html = render_template(
        template,
        title=render_page_title(config["site_name"], _metadata_title(metadata, "search", "Search"), page_num=None),
        content=render_search_page_content(),
        canonical=canonical_url(config["site_url"], "search.html"),
        meta_description=_metadata_description(metadata, "search"),
        navigation=render_navigation(config["navigation"], "search.html"),
        page_id="search",
        page_scripts='<script type="module" src="resources/search.js"></script>',
    )
    (dist_dir / "search.html").write_text(search_html)
    log(("UPDATED", "search.html"))

    random_urls = [p.url for p in published_posts_sorted_desc if p.date]
    random_html = render_template(
        template,
        title=render_page_title(config["site_name"], _metadata_title(metadata, "random", "Random post"), page_num=None),
        content=render_random_page_content(),
        canonical=canonical_url(config["site_url"], "random.html"),
        meta_description=_metadata_description(metadata, "random"),
        navigation=render_navigation(config["navigation"], "random.html"),
        is_noindex=True,
        page_id="random",
        page_scripts=render_random_page_script(random_urls),
    )
    (dist_dir / "random.html").write_text(random_html)
    log(("UPDATED", "random.html"))


def _write_sitemap_and_robots(published_post_ids_sorted_desc, published_posts_sorted_desc, posts_cache, content_dir, dist_dir, config, special_page_posts_by_name, log, photos):
    per_page = config["posts_per_page"]
    total_pages = max(1, (len(published_post_ids_sorted_desc) + per_page - 1) // per_page)
    index_lastmod = _lastmod(
        [content_dir / f"{pid}.md" for pid in published_post_ids_sorted_desc]
        + [content_dir / c.filename for pid in published_post_ids_sorted_desc for c in posts_cache[pid].comments]
    )
    sitemap_pages = []
    for pid in published_post_ids_sorted_desc:
        if posts_cache[pid].is_noindex:
            continue
        post_files = [content_dir / f"{pid}.md"] + [
            f for f in content_dir.iterdir() if re.match(rf'^{pid}-(image|comment)-', f.name)
        ]
        sitemap_pages.append((f"{pid}.html", _lastmod(post_files)))
    for page_num in range(1, total_pages + 1):
        sitemap_pages.append((index_page_url(page_num), index_lastmod))
    categories = config["categories"]
    if categories:
        for slug, _, cat_posts, total_cat_pages in _category_pages(published_posts_sorted_desc, categories, per_page):
            cat_lastmod = _lastmod([
                path
                for p in cat_posts
                for path in (
                    [content_dir / f"{p.id}.md"]
                    + [content_dir / img.filename for img in p.images]
                    + [content_dir / c.filename for c in p.comments]
                )
            ])
            for page_num in range(1, total_cat_pages + 1):
                sitemap_pages.append((category_page_url(slug, page_num), cat_lastmod))
    for page_num, photos_slice, _ in _gallery_pages(photos, config["gallery_per_page"]):
        gallery_lastmod = _lastmod([content_dir / photo["source"] for photo in photos_slice])
        sitemap_pages.append((gallery_page_url(page_num), gallery_lastmod))
    for name in config["special_pages"]:
        if special_page_posts_by_name[name].is_noindex:
            continue
        page_files = [content_dir / f"{name}.md"] + [
            content_dir / img for img in _special_page_image_filenames(content_dir, name)
        ] + [
            content_dir / c for c in _special_page_comment_filenames(content_dir, name)
        ]
        sitemap_pages.append((f"{name}.html", _lastmod(page_files)))
    sitemap_pages.append(("archive.html", index_lastmod))
    sitemap_pages.append(("search.html", None))
    (dist_dir / "sitemap.xml").write_text(render_sitemap(sitemap_pages, config))
    log(("UPDATED", "sitemap.xml"))
    (dist_dir / "robots.txt").write_text(render_robots_txt(config))
    log(("UPDATED", "robots.txt"))


def _special_page_posts_index_text(post, name, values):
    """post_display_text() for a special/404 page's posts.json entry, using
    its body with shortcodes expanded -- matching what _build_special_page()
    actually renders, so the excerpt fallback never shows a literal
    shortcode that the live page itself doesn't."""
    expanded_body, _ = expand_shortcodes(post.body_html, values, f"{name}.md", None)
    return post_display_text(_replace(post, body_html=expanded_body))


def _write_posts_index(published_posts_sorted_desc, config, special_page_posts_by_name, not_found_post, dist_dir, log, photos, values, metadata=None):
    entries = [
        (post.id, post_display_text(post), post.category, post.date)
        for post in published_posts_sorted_desc
    ]

    per_page = config["posts_per_page"]
    total_pages = max(1, (len(published_posts_sorted_desc) + per_page - 1) // per_page)
    index_title = _metadata_title(metadata, "index", config["site_name"])
    for page_num in range(1, total_pages + 1):
        title = index_title if page_num == 1 else f"{index_title} (page {page_num})"
        entries.append((_page_id(index_page_url(page_num)), title, None, None))

    categories = config["categories"]
    for slug, display_name, _, total_cat_pages in _category_pages(published_posts_sorted_desc, categories, per_page):
        for page_num in range(1, total_cat_pages + 1):
            title = display_name if page_num == 1 else f"{display_name} (page {page_num})"
            entries.append((_page_id(category_page_url(slug, page_num)), title, slug, None))

    for page_num, _, _ in _gallery_pages(photos, config["gallery_per_page"]):
        title = "Photo archive" if page_num == 1 else f"Photo archive (page {page_num})"
        entries.append((_page_id(gallery_page_url(page_num)), title, None, None))

    entries.append(("archive", "Archive", None, None))

    for name in config["special_pages"]:
        post = special_page_posts_by_name[name]
        entries.append((name, _special_page_posts_index_text(post, name, values), None, post.date))

    not_found_name = _not_found_page_name(config)
    if not_found_name and not_found_post is not None:
        output_filename = config["404-page-output-filename"]
        text = _special_page_posts_index_text(not_found_post, not_found_name, values)
        entries.append((_page_id(output_filename), text, None, not_found_post.date))

    (dist_dir / "posts.json").write_text(render_posts_index(entries))
    log(("UPDATED", "posts.json"))


def _write_export(export_dir, posts, special_page_posts, not_found_post, config, values, build_date):
    """Writes export/full-contents-<date>.xml (every post, drafts included,
    plus every special/404 page with shortcodes expanded) and returns its path.
    The export dir carries its own `*` .gitignore so it's never committed.
    Expects unrendered posts/pages -- see the snapshot taken in build()."""
    pages = list(special_page_posts)
    if not_found_post is not None:
        pages.append(_replace(not_found_post, url=config["404-page-output-filename"]))
    pages = [
        _replace(page, body_html=expand_shortcodes(page.body_html, values, f"{page.id}.md", None)[0])
        for page in pages
    ]
    posts = [
        _replace(post, body_html=expand_shortcodes(post.body_html, values, f"{post.id}.md", None)[0])
        for post in posts
    ]
    export_dir.mkdir(exist_ok=True)
    (export_dir / ".gitignore").write_text("*\n")
    path = export_dir / export_filename(build_date)
    path.write_text(render_export(posts, pages, config, build_date), encoding="utf-8")
    return path


def _current_page_filenames(buildable_post_ids, config):
    names = {f"{post_id}.html" for post_id in buildable_post_ids}
    names.update(f"{name}.html" for name in config["special_pages"])
    if _not_found_page_name(config):
        names.add(config["404-page-output-filename"])
    return names


def _store_and_replay_page_warnings(warnings, pages_dynamic_updates, prev_pages, current_pages):
    """Page warnings are only produced when a page is rendered, so an
    incremental build would otherwise stop reporting them once the page is
    built. Pages rendered this run store their warnings in their manifest
    pages entry; pages not rendered this run (but still part of the site)
    have their stored warnings re-reported, so they show up on every build
    until fixed."""
    for page_filename, entry in pages_dynamic_updates.items():
        msgs = [msg for f, msg in warnings if f == page_filename]
        if msgs:
            entry["warnings"] = msgs
    for page_filename, entry in prev_pages.items():
        if page_filename in pages_dynamic_updates or page_filename not in current_pages:
            continue
        warnings.extend((page_filename, msg) for msg in entry.get("warnings", []))


def build(cwd, flush=False, resources=False, refresh=False, on_progress=None, export=False):
    cwd = Path(cwd)
    content_dir = cwd / "content"
    dist_dir = cwd / "dist"
    resources_dir = cwd / "resources"
    manifest_path = cwd / "manifest.json"

    validate_project(cwd)

    config = load_config(cwd / "config.yaml")
    validate_config(config)
    validate_content(content_dir, config)
    metadata = load_metadata(cwd / "metadata.yaml")
    validate_metadata(metadata, config)
    template = (cwd / "templates" / "index.html").read_text().replace(
        'MAGNETIZER_BUILD_ID', str(int(time.time()))
    )

    if flush:
        _flush_dist(dist_dir, manifest_path)

    manifest = load_manifest(manifest_path)
    prev_pages = manifest.get("pages", {})
    log = []
    warnings = []

    def _log(entry):
        log.append(entry)
        if on_progress:
            on_progress()

    (
        all_post_ids_sorted_desc, posts_cache,
        buildable_post_ids_sorted_desc, buildable_posts_sorted_desc,
        published_post_ids_sorted_desc, published_posts_sorted_desc,
        special_page_posts, special_page_posts_by_name, not_found_post,
    ) = _load_content(content_dir, config)

    _check_no_invalid_posts(buildable_posts_sorted_desc, special_page_posts, not_found_post)
    warnings.extend(_orphan_comment_warnings(content_dir, set(buildable_post_ids_sorted_desc)))

    build_datetime = _datetime.now()
    build_date = build_datetime.date()
    values = _compute_dynamic_values(published_posts_sorted_desc, special_page_posts, build_date, build_datetime, warnings)

    # Rendering expands shortcodes in place on the cached posts, so the export
    # works from copies taken before that -- otherwise a post rebuilt this run
    # would be expanded twice and one that wasn't only once.
    export_posts = [_replace(p) for p in buildable_posts_sorted_desc] if export else []

    pages_dynamic_updates = {}
    deleted_page_filenames = set()

    resolve_related = _make_related_resolver(posts_cache, special_page_posts_by_name, values)
    special_pages_by_name = dict(special_page_posts_by_name)
    if not_found_post is not None:
        special_pages_by_name[not_found_post.id] = not_found_post

    changed_post_ids = get_changed_post_ids(content_dir, manifest)
    post_ids_to_build, any_relevant_change, related_stale_pages = _determine_full_build_scope(
        changed_post_ids, content_dir, manifest, prev_pages, config,
        all_post_ids_sorted_desc, published_post_ids_sorted_desc,
        posts_cache=posts_cache, special_pages_by_name=special_pages_by_name,
    )

    created, updated, deleted = _build_changed_posts(
        post_ids_to_build, changed_post_ids, posts_cache, manifest,
        published_post_ids_sorted_desc, content_dir, dist_dir, config, template,
        values, pages_dynamic_updates, deleted_page_filenames, warnings, _log,
        resolve_related=resolve_related,
    )

    if refresh:
        # Anything already in post_ids_to_build is getting a real (image-processing)
        # rebuild this run regardless -- refresh only needs to cover the rest, reusing
        # whatever's already resized in dist/ from an earlier build. Iterate
        # buildable_post_ids_sorted_desc, not all_post_ids_sorted_desc -- the latter
        # also contains ids that only exist because of an orphan comment file (no
        # matching {id}.md, so no posts_cache entry to render). Using buildable
        # rather than published here matters: a draft still needs refreshing like
        # any other real post, even though it's excluded from published listings.
        refresh_ids = [pid for pid in buildable_post_ids_sorted_desc if pid not in post_ids_to_build]
        _refresh_posts(
            refresh_ids, posts_cache, published_post_ids_sorted_desc,
            dist_dir, config, template, values, pages_dynamic_updates, warnings, _log,
            resolve_related=resolve_related,
        )

    specials_rebuilt = _rebuild_stale_special_pages(
        config, content_dir, dist_dir, template, values, manifest, prev_pages,
        any_relevant_change, pages_dynamic_updates, warnings, _log, force=refresh,
        related_stale_pages=related_stale_pages, resolve_related=resolve_related,
    )
    not_found_rebuilt = _rebuild_stale_not_found_page(
        config, content_dir, dist_dir, template, values, manifest, prev_pages,
        any_relevant_change, pages_dynamic_updates, warnings, _log, force=refresh,
        related_stale_pages=related_stale_pages, resolve_related=resolve_related,
    )
    specials_rebuilt = specials_rebuilt or not_found_rebuilt

    _store_and_replay_page_warnings(
        warnings, pages_dynamic_updates, prev_pages,
        _current_page_filenames(buildable_post_ids_sorted_desc, config),
    )

    photos = None
    if post_ids_to_build or refresh or specials_rebuilt:
        photos = _gallery_photos(published_posts_sorted_desc, dist_dir)
        _write_generated_pages(published_posts_sorted_desc, special_page_posts, dist_dir, config, template, _log, build_date, build_datetime, photos, metadata=metadata)

    if log or refresh:
        # post_ids_to_build can be empty while log is still non-empty (e.g. a
        # stale special page rebuilt on its own) — in that case photos wasn't
        # computed above yet.
        if photos is None:
            photos = _gallery_photos(published_posts_sorted_desc, dist_dir)
        _write_sitemap_and_robots(
            published_post_ids_sorted_desc, published_posts_sorted_desc, posts_cache,
            content_dir, dist_dir, config, special_page_posts_by_name, _log, photos,
        )
        _write_posts_index(
            published_posts_sorted_desc, config, special_page_posts_by_name, not_found_post, dist_dir, _log, photos,
            values, metadata=metadata,
        )

    changed_resource_filenames = get_changed_resource_filenames(resources_dir, manifest)
    copied, deleted_resources = _sync_resources(
        resources_dir, dist_dir, changed_resource_filenames, replace=(resources or flush)
    )
    for name in copied:
        _log(("COPIED", f"resources/{name}"))
    for name in deleted_resources:
        _log(("REMOVED", f"resources/{name}"))

    warnings.extend(check_internal_links(dist_dir, config["site_url"], config["external_paths"]))

    # Always save, even when nothing changed enough to rebuild anything: a
    # touched-but-unedited file still needs its manifest entry's size/mtime
    # refreshed (its sha256 is unchanged), or the fast path can never engage
    # for it again and every future build re-hashes it from scratch.
    final_pages = {**prev_pages, **pages_dynamic_updates}
    for page_filename in deleted_page_filenames:
        final_pages.pop(page_filename, None)
    save_manifest(content_dir, manifest_path, resources_dir=resources_dir, pages=final_pages, prev_manifest=manifest)

    result = {"created": created, "updated": updated, "deleted": deleted, "log": log, "warnings": warnings}
    if export:
        result["export"] = _write_export(
            cwd / "export", export_posts, special_page_posts, not_found_post,
            config, values, build_date,
        )
    return result

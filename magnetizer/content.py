import html
import re
import sys
from dataclasses import dataclass, field
from datetime import date as _date
from typing import NoReturn
from urllib.parse import urlsplit
import markdown as _markdown


IMAGE_EXTENSIONS = ("jpg", "jpeg", "png", "svg")
_IMAGE_EXT_RE = "|".join(IMAGE_EXTENSIONS)


def special_page_image_pattern(name):
    return re.compile(rf'^{re.escape(name)}-image-(\d{{2}})\.({_IMAGE_EXT_RE})$')


def special_page_comment_pattern(name):
    return re.compile(rf'^{re.escape(name)}-comment-(\d{{2}})\.md$')

_ALLOWED_FRONTMATTER_KEYS = frozenset({'date', 'updated', 'title', 'name', 'images', 'favourite', 'category', 'ai_assisted', 'noindex', 'draft', 'description', 'related'})
_MARKDOWN_EXTENSIONS = ['pymdownx.mark', 'smarty', 'tables', 'footnotes', 'magnetizer.containers']
# smart_mark=True keeps Mark's pre-12.0 behavior (no mid-word marking) --
# pymdown-extensions 12.0 flipped that default, and a routine dependency
# bump must not silently start marking things like "foo==bar==baz" that
# were never intended as highlights.
_MARKDOWN_EXTENSION_CONFIGS = {'pymdownx.mark': {'smart_mark': True}}
_COMMENT_ALLOWED_FRONTMATTER_KEYS = frozenset({'date', 'author'})
_COMMENT_MARKDOWN_EXTENSIONS = ['pymdownx.mark', 'smarty']
_COMMENT_NUMBER_RE = re.compile(r'-comment-(\d+)')

_IMAGE_TOKEN_BLOCK_RE = re.compile(r'^\{\{\s*image\s+(\d+)\s*\}\}$')
_IMAGE_TOKEN_PAIR_RE = re.compile(r'^\{\{\s*image\s+(\d+)\s*\}\}\s+\{\{\s*image\s+(\d+)\s*\}\}$')
_IMAGE_TOKEN_LINK_RE = re.compile(r'^\[\s*\{\{\s*image\s+(\d+)\s*\}\}\s*\]\(((?:[^()]|\([^()]*\))*)\)$')
_IMAGE_TOKEN_LOOSE_RE = re.compile(r'\{\{\s*image\s+\d+\s*\}\}')

_A_TAG_RE = re.compile(r'<a\s+([^>]*)>', re.IGNORECASE)
_HREF_ATTR_RE = re.compile(r'href\s*=\s*(["\'])(.*?)\1', re.IGNORECASE)
_CLASS_ATTR_RE = re.compile(r'class\s*=\s*(["\'])(.*?)\1', re.IGNORECASE)
_TARGET_ATTR_RE = re.compile(r'target\s*=\s*(["\'])(.*?)\1', re.IGNORECASE)
_REL_ATTR_RE = re.compile(r'rel\s*=\s*(["\'])(.*?)\1', re.IGNORECASE)

_SCRIPT_TAG_RE = re.compile(r'<script\b[^>]*>.*?</script\s*>', re.IGNORECASE | re.DOTALL)
_SCRIPT_TAG_BYTES_RE = re.compile(rb'<script\b[^>]*>.*?</script\s*>', re.IGNORECASE | re.DOTALL)


def _strip_scripts(html_str):
    return _SCRIPT_TAG_RE.sub('', html_str)


def _strip_scripts_bytes(data):
    """Same as _strip_scripts, but operates on raw bytes with no decode/
    re-encode round-trip -- for a file (e.g. an SVG) whose encoding isn't
    known or guaranteed to be UTF-8. '<script', '</script', and '>' are
    ASCII in every encoding SVG/XML is realistically found in, so matching
    them as bytes strips the same tags without touching -- or needing to
    understand -- the encoding of anything else in the file."""
    return _SCRIPT_TAG_BYTES_RE.sub(b'', data)


_HEADING_TAG_RE = re.compile(r'(</?h)([1-6])([ >])', re.IGNORECASE)


def _shift_headings(html_str, delta):
    """Renumber bare <hN>/</hN> tags in already-rendered body HTML by delta
    levels, clamped to h1-h6. Authors always write a post/special-page body
    starting at <h1> -- this is purely a render-time concern for wherever
    the body ends up embedded (its own page, an index/category page
    excerpt, or a feed entry), never something parse_post() itself does."""
    def repl(m):
        level = max(1, min(6, int(m.group(2)) + delta))
        return f'{m.group(1)}{level}{m.group(3)}'
    return _HEADING_TAG_RE.sub(repl, html_str)

_FOOTNOTE_ID_RE = re.compile(r'((?:id="|href="#)(?:fnref\d*|fn):)([^"]+)"')
_FOOTNOTE_REF_RE = re.compile(r'\[\^([^\]]+)\](?!:)')
_FOOTNOTE_DEF_RE = re.compile(r'^\[\^([^\]]+)\]:')


def _error(msg) -> NoReturn:
    print(f"\033[31mERROR\033[0m: {msg}", file=sys.stderr)
    sys.exit(1)


@dataclass
class Image:
    filename: str
    alt: str = ""


@dataclass
class Comment:
    filename: str
    date: str
    date_uk: str
    author: str
    author_slug: str
    author_initial: str
    body_html: str


@dataclass
class Post:
    id: int | str
    date: str | None
    date_uk: str | None
    title: str | None
    url: str
    body_html: str
    images: list
    updated: str | None = None
    updated_uk: str | None = None
    updated_uk_short: str | None = None
    excerpt_html: str | None = None
    name: str | None = None
    post_type: str | None = None
    is_favourite: bool = False
    is_ai_assisted: bool = False
    is_noindex: bool = False
    is_draft: bool = False
    category: str | None = None
    meta_description: str | None = None
    char_count: int = 0
    inline_image_filenames: frozenset = frozenset()
    excerpt_inline_image_filenames: frozenset = frozenset()
    comments: list = field(default_factory=list)
    related: list = field(default_factory=list)


def resized_filename(filename):
    if filename.lower().endswith('.svg'):
        return filename
    stem, _, ext = filename.rpartition('.')
    return f"{stem}-resized.{ext}"


def thumbnail_filename(filename):
    if filename.lower().endswith('.svg'):
        return filename
    stem, _, ext = filename.rpartition('.')
    return f"{stem}-thumb.{ext}"


def _plain_text(rendered_html):
    text = re.sub(r'<[^>]+>', '', rendered_html)
    text = html.unescape(text)
    return re.sub(r'\s+', ' ', text).strip()


_META_DESCRIPTION_LIMIT = 160
# A "note" is a compact, untitled, image-free post styled with a slightly
# bigger font. The cap is 50% over the longest post that previously
# qualified under the old, uncapped classification (537 characters).
_NOTE_MAX_CHARS = 806
_META_DESCRIPTION_MIN_SENTENCE = 100
_SENTENCE_END_RE = re.compile(r'[.!?]+(?=\s|$)')


def _truncate_meta_description(text):
    """Truncate arbitrary plain text to a meta description: the first 160
    characters, preferring to cut at a sentence boundary if that leaves a
    reasonably full description (at least 100 of the 160 characters),
    otherwise the last complete word before the limit, marked with an
    ellipsis. Never cuts a word or sentence mid-way, except for a single
    word with no spaces at all longer than the limit, which has no word
    boundary to fall back to and is truncated to make room for the
    ellipsis."""
    if len(text) <= _META_DESCRIPTION_LIMIT:
        return text

    sentence_end = None
    for m in _SENTENCE_END_RE.finditer(text):
        if m.end() > _META_DESCRIPTION_LIMIT:
            break
        sentence_end = m.end()
    if sentence_end is not None and sentence_end >= _META_DESCRIPTION_MIN_SENTENCE:
        return text[:sentence_end]

    window = text[:_META_DESCRIPTION_LIMIT]
    truncated = window.rsplit(' ', 1)[0]
    if truncated == window:
        # No space at all in the window — a single word longer than the
        # limit, so there's no word boundary to fall back to. Reserve one
        # character for the ellipsis rather than exceeding the limit.
        return window[:-1] + '…'
    return truncated + '…'


def _images_fallback_text(images):
    """A synthesized description for a post with no body text to draw from —
    e.g. an image-only post with just a title and photos. Built from the
    images' own alt texts (skipping any without one), since that's the only
    descriptive text such a post has. Returns None if no image has alt text,
    since there's nothing to describe."""
    alt_texts = [image.alt for image in images if image.alt]
    if not alt_texts:
        return None
    count = len(images)
    subject = "a photo" if count == 1 else "photos"
    return f"{count}-image post with {subject} showing " + ", ".join(alt_texts)


def _build_meta_description(description, body_html, images):
    """A post's meta description, in priority order: its `description`
    frontmatter verbatim if set; otherwise its plain-text body, truncated;
    otherwise — for a post with no body text at all — a description
    synthesized from its images' alt texts, truncated the same way."""
    if description:
        return description
    text = _plain_text(body_html) if body_html else ''
    if not text:
        text = _images_fallback_text(images)
        if not text:
            return None
    return _truncate_meta_description(text)


def _parse_frontmatter(text):
    # A frontmatter block is only recognised when its opening '---' is the
    # very first line -- otherwise a '---' horizontal rule anywhere in a
    # frontmatter-less body (two of them, especially) would be misread as a
    # delimiter pair and silently swallow real body text.
    all_lines = text.splitlines()
    if not all_lines or all_lines[0].strip() != '---':
        return {}, text.strip()
    closing = next((i for i in range(1, len(all_lines)) if all_lines[i].strip() == '---'), None)
    if closing is None:
        return {}, text.strip()
    fm = {}
    lines = all_lines[1:closing]
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        key, sep, value = line.partition(':')
        if sep:
            key = key.strip()
            value = value.strip()
            if not value:
                items = []
                i += 1
                while i < len(lines) and lines[i].strip().startswith('- '):
                    items.append(lines[i].strip()[2:])
                    i += 1
                fm[key] = items
                continue
            else:
                fm[key] = value
        i += 1
    body = '\n'.join(all_lines[closing + 1:]).strip()
    return fm, body


def _parse_related(raw):
    """`related` front matter: a list (or a single scalar) of ids. Numeric ids
    are posts (ints, matching post ids elsewhere); anything else is a special
    page name. Also accepts an inline array (`[12, 7, about]`). Duplicates
    are dropped, first occurrence wins."""
    if isinstance(raw, list):
        items = raw
    elif str(raw).startswith('[') and str(raw).endswith(']'):
        items = str(raw)[1:-1].split(',')
    else:
        items = [raw]
    related = []
    for item in items:
        item = str(item).strip()
        if not item:
            continue
        ref = int(item) if item.isdecimal() else item
        if ref not in related:
            related.append(ref)
    return related


def _format_date_uk(date_str):
    d = _date.fromisoformat(date_str)
    return f"{d.day} {d.strftime('%B %Y')}"


def _format_date_short(date_str):
    d = _date.fromisoformat(date_str)
    return f"{d.day}/{d.month}/{d:%y}"


def _slugify(text):
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')


def _is_external_href(href, site_url):
    """A link is external if it points at a different host than site_url.
    Relative references (paths, fragments, queries — anything with no host
    of its own) are never external, whether or not they have a scheme:
    mailto:/tel: links have no host either, so they're treated the same way."""
    netloc = urlsplit(href).netloc
    if not netloc:
        return False
    site_netloc = urlsplit(site_url).netloc if site_url else ''
    return netloc.lower() != site_netloc.lower()


def _mark_external_links(body_html, site_url):
    """Add target="_blank" rel="noopener" and an external-link class to every
    <a> tag whose href is external, so post content can safely link out.
    Merges into any target/rel/class the tag already has rather than
    appending duplicate attributes."""
    def _replace(m):
        attrs = m.group(1)
        href_match = _HREF_ATTR_RE.search(attrs)
        if not href_match or not _is_external_href(href_match.group(2), site_url):
            return m.group(0)

        class_match = _CLASS_ATTR_RE.search(attrs)
        if class_match:
            quote = class_match.group(1)
            new_class = f'{class_match.group(2)} external-link'
            attrs = _CLASS_ATTR_RE.sub(f'class={quote}{new_class}{quote}', attrs, count=1)
        else:
            attrs = f'{attrs} class="external-link"'

        target_match = _TARGET_ATTR_RE.search(attrs)
        if target_match:
            quote = target_match.group(1)
            attrs = _TARGET_ATTR_RE.sub(f'target={quote}_blank{quote}', attrs, count=1)
        else:
            attrs = f'{attrs} target="_blank"'

        rel_match = _REL_ATTR_RE.search(attrs)
        if rel_match:
            quote = rel_match.group(1)
            tokens = rel_match.group(2).split()
            if 'noopener' not in tokens:
                tokens.append('noopener')
            attrs = _REL_ATTR_RE.sub(f'rel={quote}{" ".join(tokens)}{quote}', attrs, count=1)
        else:
            attrs = f'{attrs} rel="noopener"'

        return f'<a {attrs}>'
    return _A_TAG_RE.sub(_replace, body_html)


def _borrow_footnote_definitions(part0, part1):
    """A footnote referenced in part0 (the excerpt) but conventionally
    defined at the end of the post, after the <!-- more --> marker in part1,
    would otherwise render as literal "[^1]" text in the excerpt — the
    excerpt is rendered from part0 alone, so the definition isn't available
    to it. Copy over just the definitions part0 actually references, so the
    excerpt resolves the same footnote self-containedly. A footnote
    referenced only in part1 is left alone — it isn't part of the excerpt."""
    referenced = set(_FOOTNOTE_REF_RE.findall(part0))
    if not referenced:
        return part0
    defined_in_part0 = set(_FOOTNOTE_DEF_RE.findall(part0))
    missing = referenced - defined_in_part0
    if not missing:
        return part0
    borrowed = [
        block.strip() for block in part1.split('\n\n')
        if (m := _FOOTNOTE_DEF_RE.match(block.strip())) and m.group(1) in missing
    ]
    if not borrowed:
        return part0
    return part0 + '\n\n' + '\n\n'.join(borrowed)


def _scope_footnote_ids(body_html, post_id):
    """Prefix footnote element ids/hrefs with the post id, so two posts each
    using [^1] don't collide when shown together on an index/category page —
    Python-Markdown's footnotes extension numbers them per-document only."""
    return _FOOTNOTE_ID_RE.sub(rf'\g<1>{post_id}-\g<2>"', body_html)


def parse_comment(md_text, filename, site_url=""):
    fm, body = _parse_frontmatter(md_text)

    for key in fm:
        if key not in _COMMENT_ALLOWED_FRONTMATTER_KEYS:
            print(f"Warning: Comment '{filename}' has unknown frontmatter key: '{key}'")

    date_str = fm.get('date') or None
    if not date_str:
        _error(f"comment '{filename}' is missing required frontmatter key 'date'")
    author = fm.get('author') or None
    if not author:
        _error(f"comment '{filename}' is missing required frontmatter key 'author'")

    body_html = _mark_external_links(_markdown.markdown(body, extensions=_COMMENT_MARKDOWN_EXTENSIONS, extension_configs=_MARKDOWN_EXTENSION_CONFIGS), site_url) if body else ''

    return Comment(
        filename=filename,
        date=date_str,
        date_uk=_format_date_uk(date_str),
        author=author,
        author_slug=_slugify(author),
        author_initial=author[0].upper(),
        body_html=body_html,
    )


def _render_image_token(n, images, post_id, href=None):
    if not (1 <= n <= len(images)):
        _error(f"post {post_id} references image {n} via {{{{ image {n} }}}}, but only {len(images)} image(s) exist for this post")
    image = images[n - 1]
    alt = html.escape(image.alt, quote=True)
    img = f'<img src="{resized_filename(image.filename)}" alt="{alt}">'
    if href is not None:
        img = f'<a href="{html.escape(html.unescape(href), quote=True)}">{img}</a>'
    return f'<figure>{img}</figure>', image.filename


def _substitute_image_tokens(body, images, post_id):
    blocks = body.split('\n\n')
    used_filenames = set()

    for i, block in enumerate(blocks):
        stripped = block.strip()
        m = _IMAGE_TOKEN_BLOCK_RE.match(stripped)
        if m:
            figure, filename = _render_image_token(int(m.group(1)), images, post_id)
            used_filenames.add(filename)
            blocks[i] = figure
            continue
        m = _IMAGE_TOKEN_LINK_RE.match(stripped)
        if m:
            figure, filename = _render_image_token(int(m.group(1)), images, post_id, href=m.group(2))
            used_filenames.add(filename)
            blocks[i] = figure
            continue
        m = _IMAGE_TOKEN_PAIR_RE.match(stripped)
        if m:
            figure1, filename1 = _render_image_token(int(m.group(1)), images, post_id)
            figure2, filename2 = _render_image_token(int(m.group(2)), images, post_id)
            used_filenames.add(filename1)
            used_filenames.add(filename2)
            blocks[i] = f'<div class="image-row">{figure1}{figure2}</div>'

    new_body = '\n\n'.join(blocks)
    if _IMAGE_TOKEN_LOOSE_RE.search(new_body):
        _error(f"post {post_id} uses {{{{ image N }}}} inline with other text — it must be on its own line, separated by blank lines from surrounding content")

    return new_body, used_filenames


def parse_post(md_text, post_id, image_filenames, site_url="", comments=None):
    fm, body = _parse_frontmatter(md_text)

    for key in fm:
        if key not in _ALLOWED_FRONTMATTER_KEYS:
            print(f"Warning: Post {post_id} has unknown frontmatter key: '{key}'")

    date_str = fm.get('date') or None
    updated_str = fm.get('updated') or None
    title = fm.get('title') or None
    name = fm.get('name') or None
    alt_texts = fm.get('images') or []
    favourite_raw = fm.get('favourite', 'false')
    is_favourite = isinstance(favourite_raw, str) and favourite_raw.lower() == 'true'
    ai_assisted_raw = fm.get('ai_assisted', 'false')
    is_ai_assisted = isinstance(ai_assisted_raw, str) and ai_assisted_raw.lower() == 'true'
    noindex_raw = fm.get('noindex', 'false')
    is_noindex = isinstance(noindex_raw, str) and noindex_raw.lower() == 'true'
    draft_raw = fm.get('draft', 'false')
    is_draft = isinstance(draft_raw, str) and draft_raw.lower() == 'true'
    category_raw = fm.get('category', '')
    category = (category_raw.lower().strip() if isinstance(category_raw, str) else '') or None
    description = fm.get('description') or None
    related = _parse_related(fm.get('related') or [])

    sorted_filenames = sorted(
        image_filenames,
        key=lambda f: int(re.search(r'-image-(\d+)', f).group(1)),  # type: ignore[union-attr]
    )

    images = [
        Image(filename=f, alt=str(alt_texts[i]) if i < len(alt_texts) else "")
        for i, f in enumerate(sorted_filenames)
    ]

    more_parts = body.split('<!-- more -->', 1)
    if len(more_parts) == 2:
        part0, excerpt_inline_image_filenames = _substitute_image_tokens(more_parts[0], images, post_id)
        part1, used1 = _substitute_image_tokens(more_parts[1], images, post_id)
        inline_image_filenames = excerpt_inline_image_filenames | used1
        body_html = _mark_external_links(_scope_footnote_ids(_markdown.markdown(part0 + '\n\n' + part1, extensions=_MARKDOWN_EXTENSIONS, extension_configs=_MARKDOWN_EXTENSION_CONFIGS), post_id), site_url)
        excerpt_source = _borrow_footnote_definitions(part0, part1).strip()
        excerpt_html = _mark_external_links(_scope_footnote_ids(_markdown.markdown(excerpt_source, extensions=_MARKDOWN_EXTENSIONS, extension_configs=_MARKDOWN_EXTENSION_CONFIGS), post_id), site_url)
    else:
        body, inline_image_filenames = _substitute_image_tokens(body, images, post_id)
        excerpt_inline_image_filenames = inline_image_filenames
        body_html = _mark_external_links(_scope_footnote_ids(_markdown.markdown(body, extensions=_MARKDOWN_EXTENSIONS, extension_configs=_MARKDOWN_EXTENSION_CONFIGS), post_id), site_url) if body else ''
        excerpt_html = None

    char_count = len(_plain_text(body_html))
    meta_description = _build_meta_description(description, body_html, images)

    top_level_image_count = len(images) - len(inline_image_filenames)
    has_content = char_count > 0
    # Counts a raw Markdown image (`![alt](url)`) in the body, not just an
    # attached image file via `{{ image N }}` -- either way it's a real
    # <img> in the rendered body, which rules out the Note classification.
    has_any_image = len(images) > 0 or '<img' in body_html
    if title:
        post_type = "full"
    elif top_level_image_count > 0:
        post_type = "image"
    elif has_content and not has_any_image and char_count < _NOTE_MAX_CHARS:
        post_type = "note"
    elif has_content or has_any_image:
        post_type = "full"
    else:
        # No title, no images (top-level or inline), no content — the caller
        # decides what to do with this (see the build's invalid-post error).
        post_type = None

    sorted_comments = sorted(
        comments or [],
        key=lambda c: int(_COMMENT_NUMBER_RE.search(c.filename).group(1)),  # type: ignore[union-attr]
    )

    return Post(
        id=post_id,
        date=date_str,
        date_uk=_format_date_uk(date_str) if date_str else None,
        updated=updated_str,
        updated_uk=_format_date_uk(updated_str) if updated_str else None,
        updated_uk_short=_format_date_short(updated_str) if updated_str else None,
        title=title,
        url=f"{post_id}.html",
        body_html=body_html,
        images=images,
        excerpt_html=excerpt_html,
        name=name,
        post_type=post_type,
        is_favourite=is_favourite,
        is_ai_assisted=is_ai_assisted,
        is_noindex=is_noindex,
        is_draft=is_draft,
        category=category,
        meta_description=meta_description,
        char_count=char_count,
        inline_image_filenames=frozenset(inline_image_filenames),
        excerpt_inline_image_filenames=frozenset(excerpt_inline_image_filenames),
        comments=sorted_comments,
        related=related,
    )

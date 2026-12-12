# Magnetizer

A static site generator for a photo blog. Takes Markdown and image files as input and outputs a ready-to-publish HTML site.

## Requirements

Python 3.14, plus Node (for `npx pagefind`). Dependency versions are pinned in `requirements.txt` — Pillow's output is not byte-identical across versions, and this project's own build pipeline (and the git history of its Pages repo) depends on that pin staying put.

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt   # or requirements.txt without the dev tools
```

## Project structure

Your blog lives in its own directory with the following layout:

```
content/       Markdown and image files
templates/     HTML templates
resources/     CSS, JS, fonts, icons, etc.
dist/          Generated output (publish this to the web)
config.yaml    Site configuration
metadata.yaml  Per-page title/description overrides (optional) — see Page metadata overrides
manifest.json  Build state (created automatically)
export/        Full-contents XML exports from build.py --export (git-ignored)
```

`dist/` should be a cloned GitHub Pages repository. Magnetizer assumes this is already set up.

## Configuration

`config.yaml` supports the following options — this table is the single reference for all of them:

| Option | Description | Default |
|---|---|---|
| `site_name` | Used in page `<title>` tags | `My Blog` |
| `site_url` | Absolute base URL of the published site, e.g. `https://example.github.io` — used for canonical links, the Atom feed, and the sitemap | **Required** — build exits with an error if absent or empty |
| `image_max_dimension` | Long-edge pixel limit when resizing images | `1600` |
| `image_quality` | JPEG quality for resized images (0–95) | `75` |
| `thumbnail_max_dimension` | Long-edge pixel limit when generating gallery thumbnails | `400` |
| `thumbnail_quality` | JPEG quality for gallery thumbnails (0–95) | `70` |
| `posts_per_page` | Posts shown per index page | `12` |
| `gallery_per_page` | Photos shown per gallery page (`gallery.html`, `gallery-2.html`, …) | `60` |
| `images_per_post` | Top-level images shown per post on multi-post pages (index, category) — `0` shows none. The post's own page always shows all top-level images regardless. Inline images (`{{ image N }}`) aren't counted; use `<!-- more -->` to control those | `2` |
| `feed_max_posts` | Maximum number of most-recent dated posts included in the Atom feed | `30` |
| `categories` | Map of category slug to a display name, e.g. `{photography: Photography}` — see [Categories](#categories) | `{}` (no categories) |
| `default_category` | Category slug `ingest.py` fills in for an inbox post that doesn't set its own `category` — must match a slug in `categories` | Not set — ingested posts are left uncategorised |
| `navigation` | Map of page filename to nav label, e.g. `{index.html: Home}`, in display order | `{}` (no navigation) |
| `special_pages` | List of standalone page names, each backed by a `content/{name}.md` file — see [Special pages](#special-pages) | `[]` (no special pages) |
| `external_paths` | List of same-host path prefixes (e.g. `/api`, `/analytics`) treated as external by [internal link checking](spec/specification.md#internal-link-checking) — real, live paths served by something other than this build, e.g. another Worker routed onto the same zone | `[]` (every same-host path is checked) |
| `ai_disclosure_html` | Raw HTML (not escaped, so it may include a link) shown in the disclosure banner when a post or special page sets `ai_assisted: true` — see the `ai_assisted` entry in [Frontmatter reference](#frontmatter-reference) | Not set — falls back to a generic disclosure sentence |
| `404-page-input-filename` | `content/` markdown filename for the 404 page, e.g. `error-404.md` — optional, but requires `404-page-output-filename` too — see [404 page](#404-page) | Not set — no 404 page generated |
| `404-page-output-filename` | `dist/` output filename for the 404 page, e.g. `404.html` — optional, but requires `404-page-input-filename` too — see [404 page](#404-page) | Not set — no 404 page generated |

Example:

```yaml
site_name: My Blog
site_url: https://example.github.io
posts_per_page: 12
image_max_dimension: 1600
image_quality: 75
categories:
  photography: Photography
  travel: Travel
navigation:
  index.html: Home
  archive.html: Archive
special_pages:
  - about
```

Use the `MAGNETIZER_NAVIGATION` template placeholder to render `navigation` as a `<ul>` of links. Each link gets its own `nav-{slug}` class derived from its filename (e.g. `archive.html` → `nav-archive`), and the link matching the page currently being generated additionally gets `current` appended to its class and an `aria-current="page"` attribute.

## Creating a post

Run `new-post.py` from your project directory:

```
new-post.py                                     Empty post
new-post.py photo.jpg                           Post with one image
new-post.py "Post title"                        Post with a title
new-post.py photo1.jpg photo2.jpg "Post title"  Post with images and a title
new-post.py --latest-images 3 ../blog_images/   Post with the 3 most recent images from a directory
```

This creates a numbered `.md` file in `content/` and copies any images alongside it. Open the `.md` file in your editor to add content. It pulls from `origin main` first, so the post number doesn't clash with posts ingested elsewhere (e.g. from the iPad); if the pull fails (e.g. offline) it warns and creates the post anyway.

Use `--latest-images N DIRECTORY` instead of listing images by hand to pick the `N` most recently modified images from the top level of `DIRECTORY`. A title can still be added after the directory. The command fails if `DIRECTORY` doesn't exist or contains fewer than `N` images.

Post files use a simple frontmatter format:

```markdown
---
date: 2026-05-24
title: My post title
---

Post body goes here. Standard Markdown is supported.
```

The `title` field is optional — see [Frontmatter reference](#frontmatter-reference) below for `title` and every other supported key.

The post's heading is rendered as the page's `<h1>` on an individual post page, or `<h2>` when shown alongside other posts (index and category pages). Write headings inside the post body starting at `#` and `##`, as if the body were its own document — two levels only, `###` or deeper prints a build warning. The renderer renumbers these automatically wherever the post is embedded, so they never collide with the post's own heading: one level down on the post's own page and in `feed.xml`, two levels down on an index/category listing page. See [Post types](#post-types) below for what the heading contains when the post has no `title`.

Wrap part of a post body in a `<div>` with a fenced container:

```markdown
::: my-container-class
My container content
:::
```

This renders `<div class="container my-container-class"><p>My container content</p></div>`. The class name is optional — a bare `:::` fence renders `<div class="container">`. Content between the fences is parsed as Markdown, and an opening `:::` with no matching closing `:::` is left as ordinary text.

Standard pipe tables are also supported:

```markdown
| Column 1 | Column 2 |
|----------|----------|
| Item 1   | Item 2   |
```

This renders a regular `<table>`/`<th>`/`<td>` structure — styling it is up to the project's own stylesheet, same as container colour variants.

Footnotes are also supported:

```markdown
A claim that needs backing up[^1].

[^1]: The source for that claim.
```

This renders an inline reference linking down to a footnote list at the end of the body, with a backlink from the list back up to the reference. Since index and category pages can show several posts on one page, each post's footnote ids are prefixed with its post id behind the scenes so they don't collide — this doesn't affect the footnote numbers shown to readers. Footnotes only show up on the post's own individual page — both the reference and the footnote list are stripped out on index and category pages, so browsing a listing doesn't show a dangling reference number or footnote list out of context.

Place a specific image inline in the body with `{{ image N }}`, where `N` is the image's number from its filename (`{{ image 3 }}` → `{post-id}-image-03.{ext}`):

```markdown
Some text.

{{ image 3 }}

More text.
```

It must be on its own line with a blank line before and after (its own paragraph, not just its own line within one) — used inline with other text, or referencing an image number that doesn't exist for the post, is a build error. The image is rendered as `<figure><img src="..." alt="..."></figure>` using its frontmatter alt text, and is excluded from the top-of-post image strip since it's already shown in the body. On index pages, if it falls after a `<!-- more -->` marker (so isn't part of the shown excerpt), it's counted into the "Read more (+N photo(s))" link text — see below. On index and category pages, its `<figure>` links through to the post, same as the top-of-post strip; on the post's own page it's left unlinked.

Wrap a single token in a Markdown link, alone on its own line, to link its `<img>` to an arbitrary URL instead — e.g. `[{{ image 3 }}](some-page.html)` renders `<figure><a href="some-page.html"><img ...></a></figure>`. Same rules as a plain token (own block, still excluded from the top-of-post strip, still counted toward "Read more (+N photo(s))" if past the marker) — just with a link of your choosing instead of the automatic index/category link-through. Only a single token can be linked this way, not a paired row.

Two tokens, and nothing else, sharing that same paragraph render side by side on wide screens and stacked on narrow ones:

```markdown
{{ image 1 }} {{ image 2 }}
```

The two tokens can be separated by a space or a line break — a soft break within one paragraph isn't a meaningful difference from a space. Three or more tokens in the same paragraph, or two tokens sharing it with other text, is a build error the same way a lone token sharing a paragraph with text is; pairing only ever covers exactly two images at a time.

Each image in the pair is weighted by its own aspect ratio (read from its source file, EXIF orientation corrected) so the row renders at one shared height with no cropping — a wide shot renders wider, a narrow one narrower, never stretched or cut to fit. An SVG in the pair has no pixel ratio to weigh, so it falls back to splitting the row evenly instead.

Any link in a post body whose host doesn't match `site_url` is treated as external, and automatically gets `target="_blank" rel="noopener"` plus an `external-link` class, so readers leaving the site open it in a new tab. This applies to Markdown links and raw HTML `<a>` tags alike, and merges into any `class`/`target`/`rel` the tag already has rather than duplicating attributes.

Every full build also checks that internal links resolve to a page that actually exists in `dist/`, warning (not erroring) on anything broken — see [Building the site](#building-the-site) below.

## Ingesting photos from the inbox

`ingest.py` turns a drop-folder into a numbered post, for posting from a device with no Python (e.g. an iPad) — no manual filename or frontmatter rules needed. Drop files directly into `inbox/` (no subfolders — one run makes one post) and run:

```
ingest.py [--inbox inbox] [--content content] [--max-edge 2000] [--quality 90] [--dry-run]
```

Supported image extensions: `.jpg .jpeg .png .svg .heic .heif` (case-insensitive). At most one `.md` file is allowed; everything else must be a recognised image extension, or the whole run is an error. Raster images get their EXIF orientation baked into the pixels, all EXIF metadata (including GPS) stripped, and are downscaled so the long edge is at most `--max-edge` (never upscaled); `.heic`/`.heif` are converted to `.jpg`, `.png` stays `.png`, and `.svg` is copied as-is. Images are numbered `{id}-image-{NN}.{ext}` in natural-sort order of their original filename.

If a `.md` file is supplied, its body and existing frontmatter are kept, with `date:` (if absent), `category:` (if absent, set to `default_category` from `config.yaml`, or left empty if that's not configured either), and `images:` (padded up to the image count, warning rather than truncating if the existing list is already longer) merged in. If no `.md` is supplied, a fresh skeleton is generated, same as `new-post.py`. Name the `.md` file with a leading underscore (e.g. `_my-post.md`) to mark the post `draft: true` — the underscore itself never appears in the output.

Each padded (or, with no `.md` supplied, every) `images:` entry uses its source file's own filename as alt text when it looks deliberately chosen — two or more real words, e.g. `Sunset over the lake.heic` — falling back to a generic `Image N` placeholder for a camera/screenshot default name (`IMG_1234`, `DSC_0001`, `Screenshot_2023-10-04`, ...) or a single-word filename. Only `_` counts as a space; `-` is left alone since it can be meaningful grammar (`well-known-landmark.jpg` keeps its hyphens). An `images:` entry already present in a supplied `.md` is never touched.

Everything is validated (reusing the same checks `build.py` runs) against a merged view of the real `content/` plus the new post before anything is touched; any failure anywhere aborts the whole run with `inbox/` and `content/` left exactly as they started. `--dry-run` runs the same validation and processing but reports what would be created without changing anything. An empty `inbox/` (nothing but dotfiles) is a no-op. On success, the processed source files are deleted from `inbox/`.

## Post types

Every post is one of three types, based on its `title`, its images (top-level and inline), and body content:

| Type | Type class | Criteria |
|---|---|---|
| Full post | `full-post` | Has a `title` — or doesn't, but has no images and its body is 806+ characters of plain text |
| Image post | `image-post` | No `title`, one or more top-level images |
| Note | `note` | No `title`, no images at all (top-level or inline), has body content under 806 characters |

The type class is appended to the `<article>` alongside its existing `single-post`/`multiple-posts` layout class, not instead of it — e.g. `class="single-post note"` on an individual Note's own page, or `class="multiple-posts image-post"` for an Image post shown on the index.

A blank or whitespace-only `title`, `name`, or body counts as unset for all of this — classification, the warnings/errors below, and the heading/title/archive fallback text. `title: "   "` behaves exactly like no `title` at all.

Images placed inline via `{{ image N }}` don't count as top-level images for the Image post criterion, but any image at all — top-level or inline — rules out a Note: an untitled post with only an inline image, whatever its length, is a Full post instead. All in-post features (`<!-- more -->`, `{{ image N }}`, container blocks, dynamic values) work the same way across all three types; Magnetizer doesn't restrict any of them by post type.

A Note's 806-character cap is 50% over the longest post that qualified under Magnetizer's previous, uncapped Note classification (537 characters). Past that length, an untitled, image-less post is a Full post: it gets the normal excerpt/"Read more" treatment on multi-post pages, and, like every untitled post, its heading is visually hidden (see below).

A post with no `title`, no images and no content is invalid — the build exits with an error. A post with a `title` but no images and no content triggers a build warning (it doesn't make much use of its own page), as does a post with both `title` and `name` set — the `title` wins and `name` is ignored. ("Images" here means any image, including one used only inline via `{{ image N }}` — unlike the Full/Image/Note classification above, these two checks don't distinguish top-level from inline.)

Every post gets a non-empty heading and page `<title>`, built from the same priority order:

1. `title`, if set
2. `name`, if set — a frontmatter field used only as a fallback label when there's no `title`
3. An excerpt of the post's own first paragraph (plaintext, tags and emoji stripped, truncated to 40 characters after the last full word), if its body has any non-emoji content
4. Otherwise, a generated fallback based on post type and top-level image count: `Note posted {date}`, `Photo posted {date}` (one image), or `Photos posted {date}` (more than one)

Emoji stripping only applies to that generated excerpt — `title` and `name` are your own explicit text and are left exactly as written. A paragraph that's emoji-only ends up with nothing left after stripping, so it falls through to the generated fallback, same as an empty paragraph would.

For any post without a `title` — whatever its type, and even with a `name` — the heading exists in the HTML (for the document outline, screen readers and search) but isn't meant to be shown: generated text is for the page title, archive and feed only. The `<article>` gets an `untitled` class, and hiding the heading is left to your own `resources/` CSS keyed off it; Magnetizer itself never hides it.

The archive's link text and feed entry title for each post follow this same priority order — see [Archive page](#archive-page).

## Frontmatter reference

This is the single reference for every frontmatter key a post or special page can set. Any other key produces a build warning naming the post and the unknown key.

| Key | Applies to | Format | Default |
|---|---|---|---|
| `date` | Posts (required), special pages (optional) | `YYYY-MM-DD` | — |
| `updated` | Posts, special pages | `YYYY-MM-DD` | Not set |
| `title` | Posts, special pages | Plain text | Not set |
| `name` | Posts, special pages | Plain text | Not set |
| `images` | Posts, special pages | List of alt text strings, one per image file, in file order | `[]` |
| `category` | Posts | A slug from `categories` in `config.yaml` | Not set |
| `favourite` | Posts, special pages | `true` / `false` | `false` |
| `ai_assisted` | Posts, special pages | `true` / `false` | `false` |
| `noindex` | Posts, special pages | `true` / `false` | `false` |
| `draft` | Posts | `true` / `false` | `false` |
| `description` | Posts, special pages | Plain text | Not set |
| `related` | Posts, special pages | List of post ids and/or special page names | `[]` |

- **`date`** — publish date. Required on posts; optional on special pages (omit it and no date footer is rendered). Shown in the footer as `D Month YYYY` and used for the Atom feed, sitemap `lastmod`, and archive month grouping.
- **`updated`** — the date content was last revised. Optional on both posts and special pages, and may be set with or without `date`. Shown in the footer alongside `date` as `D Month YYYY (updated D/M/YY)`, or on its own as `Updated D Month YYYY` if there's no `date`. Also feeds the Atom feed's `<updated>` element (per entry, and for the feed as a whole) in place of `date` — it does not affect sitemap `lastmod`, which is already derived from file modification time.
- **`title`** — rendered as the page's `<h1>` on its own page, or `<h2>` when shown alongside other posts (index and category pages). Omit it for an Image post or a Note — see [Post types](#post-types).
- **`name`** — fallback label for a post with no `title` (an Image post or a Note), used for the heading and page `<title>`, and as the archive link text immediately after `title` — it wins over an excerpt of the post's own content, not just when there's no content to excerpt. Ignored (with a build warning) if `title` is also set. See [Post types](#post-types).
- **`images`** — alt text for each image file belonging to the post (`{post-id}-image-{nn}.*`), matched to image files in filename order. If the list is absent or has fewer entries than image files, the remaining images get `alt=""` (decorative). An incomplete list triggers a "Missing alt text" build warning.
- **`category`** — assigns the post to a category. Matching against `categories` in `config.yaml` is case-insensitive and the value is normalised to lowercase. Adds a category link to the post's footer and includes the post on that category's page (`{slug}.html`). If `categories` is configured, a build warning is printed for posts with no category or with a category not found in `categories`.
- **`favourite`** — adds an additional `favourite` CSS class to the post's entry in the archive, and includes it in `{{ favourite_post_list }}` and the archive's "Personal Picks" section. Works the same way on special pages as on posts, except a special page has no archive `<li>` entry to add the class to — it only affects `{{ favourite_post_list }}` and "Personal Picks".
- **`ai_assisted`** — inserts a disclosure banner above the post's heading, wherever it's shown (individual page, and index/category excerpts or full body). The banner text comes from `ai_disclosure_html` in `config.yaml` (raw HTML, so it can include a link) — Magnetizer falls back to a generic sentence if `ai_disclosure_html` isn't set. The banner needs the `.container-brown` and `.ai-disclosure` CSS rules to be present in the project's `resources/` directory — the icon itself is a CSS background image, base64-encoded in the project's own stylesheet, same as every other icon on the site.
- **`noindex`** — excludes the page from `sitemap.xml` and adds a `<meta name="robots" content="noindex">` tag via `MAGNETIZER_METADATA`, but is otherwise treated normally (still shown on index pages, category pages, the feed, the archive, post navigation, and `posts.json`) — it only affects search indexing. Works the same way on special pages as on posts.
- **`draft`** — unlike `noindex`, excludes the post from everywhere: index pages, category pages, the feed, the gallery, the archive, `sitemap.xml`, `posts.json`, next/previous navigation, and the dynamic post/word/image counts. Also gets `data-pagefind-ignore` and the `noindex` robots meta tag. The post's own page still builds, still rebuilds on change, still refreshes on `--refresh`, and still gets the invalid-post check — it's a normal post in every way except being unlisted, reachable only via its own URL. Shows a `[draft]` label in verbose build output. Posts only, not special pages.
- **`description`** — content for the page's own `<meta name="description">` tag via `MAGNETIZER_METADATA`, used verbatim if set. If absent, a description is generated from the post's plain-text body; if the post has no body text at all (e.g. a photo-only post), it's generated from the images' alt texts instead — `{N}-image post with {a photo / photos} showing {alt text}, {alt text}, …`, skipping any image with no alt text. Either way, the source text is truncated to the first 160 characters, preferring a sentence-boundary cut if that leaves a reasonably full description (at least 100 of the 160 characters), otherwise the last complete word before the limit followed by `…`. Never cuts a word or sentence mid-way, except a single word with no spaces longer than 160 characters, which has no word boundary to fall back to and is truncated to make room for `…`. No description is generated at all if there's no body text and no image has alt text. Independent of `metadata.yaml`, which only overrides pages that have no `content/` file of their own — see [Page metadata overrides](#page-metadata-overrides). Works the same way on special pages as on posts.
- **`related`** — see [Related posts](#related-posts).

## Related posts

List related posts or special pages by id in the frontmatter:

```yaml
related:
  - 12
  - about
```

A numeric entry is a post id; anything else is a special page name. A single entry can also be written inline (`related: 12`), and several as an inline array (`related: [156, 157, about]`). Links are one-way — the listed posts don't link back unless they list this one themselves.

On the post's own page, a `<section class="related">` with an `<h2>Related posts</h2>` heading and a `<ul>` of links (using each target's display text, the same as its heading) is rendered inside the `<article>`, after the date footer and any comments, before the newer/older navigation. It's never shown on index or category pages, and is omitted entirely if no entries resolve. An entry pointing at the page itself is kept in its listed position, as plain text instead of a link (`<li aria-current="page">`) — so a series of posts can share one identical `related` list.

An id that doesn't exist or points at a draft is skipped with a build warning. When a listed post or special page changes (or is deleted), every page listing it is rebuilt, so link text never goes stale.

## Categories

Categories are configured in `config.yaml` as a map of slug to a display name:

```yaml
categories:
  out-and-about: Out & About
  travel: Travel
```

A blank category value is a build error. The display name is used for the category page's `<h1>`, its link text everywhere it's shown (post footers, the archive categories list), and as the fallback for its page `<title>`.

A category slug can't be `index`, `archive`, `gallery`, `search`, a configured special page name, purely numeric, or match the `index-N`/`gallery-N` pagination pattern — any of these would collide with a generated page, and is a build error.

A category page's `<meta name="description">` and `<title>` override come from `metadata.yaml`, keyed by the same slug — see [Page metadata overrides](#page-metadata-overrides).

A post is assigned to a category via `category` in its frontmatter — see [Frontmatter reference](#frontmatter-reference).

## Page metadata overrides

`metadata.yaml`, in the project root, sets a custom `<title>` and/or `<meta name="description">` for pages that have no `content/` file of their own to hold frontmatter — the index, the archive, the search page, the random post page, the gallery, and category pages. A post or a content-backed special page (`about.html`, `cookies.html`, etc.) already has `title`/`description` frontmatter for this — see [Frontmatter reference](#frontmatter-reference) — and isn't affected by `metadata.yaml`.

It's optional; omit the file entirely if you don't need it. Each entry is keyed by the page's slug — `index`, `archive`, `search`, `random`, `gallery`, or a configured category slug — and may set `title`, `description`, or both:

```yaml
archive:
  title: Everything
  description: Overview of every category, post, note and photo on the site.
search:
  description: Search the whole site.
out-and-about:
  description: Places I've been, things I've seen and stuff I've done.
```

A key that doesn't match a real page or a configured category slug is a build error — there's no silent typo. An entry must set at least one of `title`/`description`; an empty entry is also a build error.

If `title` is set, it replaces the page-specific part of the `<title>` tag — `site_name` is still appended the same way it is everywhere else (e.g. `Everything - My Blog`). For a category, this only affects the `<title>` tag; its display name from `categories` in `config.yaml` still controls its `<h1>` and every other place its display label appears. If `title` is unset, the page keeps its usual title (`Archive`, `Search`, `Random post`, `Photo archive`, or the category's display name).

If `description` is set, it becomes the page's `<meta name="description">` content, the same way a post's `description` frontmatter does — including a ` (Page N)` suffix on page 2 and beyond for a page family that paginates (the index, gallery, and category pages). If unset, the page gets no meta description; there's no auto-generated fallback, since none of these pages has a single body of text to summarise.

Setting only one of `title`/`description` leaves the other at whatever it would otherwise have been — they're independent.

## Comments

Comments are for posting manual updates on a post or special page — e.g. linking to a follow-up once it's published. There's no way for a visitor to leave one; anything here has been added by hand.

A comment is its own Markdown file: `{post-id}-comment-{nn}.md` for a post (`12-comment-01.md`), or `{name}-comment-{nn}.md` for a special page (`about-comment-01.md`). Unlike image numbering, comment numbers don't need to be contiguous or start at `01`.

```markdown
---
date: 2026-08-05
author: Magnus
---

I have now published the [second part](13.html).
```

Both `date` and `author` are required — the build errors if either is missing. The body is Markdown, with the same automatic external-link handling as a post body, but no container blocks, `{{ image N }}` tokens, or `{{ shortcode }}` values.

Comments show up only on the post's or special page's own page, inside `<section class="comments" id="comments">`, oldest first — regardless of the comment's own date. Index and category pages instead get a `N comment(s)` link in the post's footer, pointing at `{post-id}.html#comments`.

Each comment's author name is slugified into a `class="author author-{slug}"`, shared by its `<h4>` and by a `<div class="avatar author-{slug}" data-initial="{INITIAL}" aria-hidden="true"></div>` placed just before it — `{INITIAL}` is the upper-cased first character of the author's name. Magnetizer renders no avatar styling itself; a project's own CSS decides what that `<div>` looks like, typically the initial shown via `content: attr(data-initial)` on a pseudo-element for a default "no photo" look, with a specific commenter's `author-{slug}` class overridden to show a real image instead.

A comment naming a post that doesn't exist (e.g. `99-comment-01.md` with no `99.md`) produces a build warning, not an error — the comment is simply skipped. Adding, editing, or removing a comment rebuilds its post or special page like an image change would.

## Building the site

Run `build.py` from your project directory.

| Command | What it does |
|---|---|
| `build.py` | Build anything that has changed since the last build, including resource files |
| `build.py --flush` | Delete all output and rebuild everything from scratch |
| `build.py --resources` | Force-replace all of `dist/resources/` with the current `resources/` |
| `build.py --refresh` | Re-render every page from the current generator/template code, reusing already-built images |
| `build.py --export` | Build, then also write a full-contents XML export of every post and special page to `export/` |
| `build.py --verbose` | Build and print a detailed post log plus summarised pages/resources sections |
| `build.py --fail-on-warnings` | Build as normal, but exit with status 2 if there are any warnings |

Resource file changes (CSS, JS) are picked up automatically on the next build — no flag needed. A generator or template code change is different: it isn't tracked as a content change at all, so a plain build won't notice it and will report "No changes." Use `--refresh` to re-render every post, special page, and generated page against the current code — any post genuinely changed since the last build is still fully reprocessed as usual, but everything else reuses its existing images rather than reprocessing them, which is much cheaper than `--flush`'s full rebuild. A `.` is printed for each file generated so you can see progress — in normal mode the dots are erased when the build finishes; in `--verbose` mode they remain. Warnings (missing alt text, missing category, a broken internal link, etc.) are always shown inline next to the affected post, with the whole row coloured yellow in a terminal for visibility, e.g. `037   37.html   ⚠ Missing alt text`. Fatal errors are prefixed with a red `ERROR` label. A page's warnings are shown on every build until fixed, even when the page itself isn't rebuilt — they're stored in `manifest.json`. A warning fixed by editing `config.yaml` rather than the post (e.g. adding a missing category) clears on the next `--refresh`.

Every build also scans the whole of `dist/` for internal links — from Markdown or raw HTML — pointing at a page that no longer exists, warning `Broken internal link: '{href}'` against the page the link is on. It checks the entire site each time, not just pages rebuilt this run, since a link can go stale because the page it pointed to was deleted or renamed elsewhere. A link matching one of `config.yaml`'s `external_paths` prefixes is skipped — same-host, but not generated by this build, e.g. a route to another Worker on the same zone.

Every build also generates `dist/sitemap.xml` (all published posts and special pages that aren't `noindex`, excluding drafts, plus index, category, gallery, and archive pages, with `lastmod` dates) and `dist/robots.txt` (pointing to the sitemap).

Every build also generates `dist/posts.json` — an id-keyed lookup of every page's title, category, and date, for an external consumer like the Magnalytics analytics UI to resolve a raw `page_id` (see `MAGNETIZER_PAGE_ID`) into something readable. Unlike the sitemap, it includes `noindex` pages and the 404 page, since it's for identifying traffic, not search indexing — but it excludes drafts, which aren't meant to be found or shared at all.

Every build also generates `dist/feed.xml`, an Atom feed of the `feed_max_posts` most recent dated posts. Each entry's content is cut at its `<!-- more -->` marker, the same as on index pages, with a "Read more" link to the full post; entries with no marker show the full post. `<script>` tags are stripped from feed content either way.

`build.py --export` builds as normal, then also writes `export/full-contents-YYYY-MM-DD.xml` (today's date): the full contents of every post (drafts included, flagged `draft="true"`) and every special/404 page, not just the excerpt. Each `<post>` (attributes `id`, `url`, `date`, `updated`, `type`, `category`) and `<page>` (`name`, `url`, `date`, `updated`) holds its `<title>`, `<name>`, `<images>` (resized image URL + alt text) and full `<content>` HTML with dynamic values expanded; unset fields are omitted. The export is written on every `--export` run, even when nothing else changed, and isn't listed in the build log. `export/` gets its own `.gitignore` (`*`), so it's never committed.

Every build re-runs Pagefind indexing over the whole of `dist/` afterwards — see [Search page](#search-page).

## Previewing the site

Run `preview.py` from your project directory to build the site and browse it locally. It runs `build.py`, then serves `dist/` at `http://localhost:8000/` and opens it in your browser; press Ctrl+C to stop. Nothing is served if the build fails.

If you've edited any `.md` files since the last build, it opens the page for the most recently edited one instead of the homepage (a comment opens the page it's on).

| Command | What it does |
|---|---|
| `preview.py` | Build, then serve and open the site |
| `preview.py --refresh` | Any `build.py` option is passed through to the build |
| `preview.py --port 8001` | Serve on a different port |
| `preview.py --no-open` | Serve without opening a browser |

Serving it, rather than opening the files directly, makes root-relative links like `/feed.xml` work as they do on the live site, and a missing page shows your `404.html`. The server only listens on `localhost`.

## Templates

Magnetizer uses a single template file: `templates/index.html`. It must contain two required placeholders, plus optional ones:

| Placeholder | Required | Replaced with |
|---|---|---|
| `MAGNETIZER_METADATA` | Yes | A block of `<head>` metadata tags: `<title>`, an optional `<meta name="description">` (index/archive/search/gallery/category pages from `metadata.yaml` — see [Page metadata overrides](#page-metadata-overrides); individual posts/special pages from their `description` frontmatter or an auto-generated fallback — see the `description` entry in [Frontmatter reference](#frontmatter-reference)), a `<link rel="canonical">`, and — for posts or special pages with `noindex: true`, or posts with `draft: true` — a `<meta name="robots" content="noindex">`. Each line is present only when applicable. Paginated index/category/gallery pages append ` (Page N)` to their configured description from page 2 onward. |
| `MAGNETIZER_CONTENT` | Yes | The generated page content |
| `MAGNETIZER_BUILD_ID` | No | A Unix timestamp, useful for cache-busting: `style.css?v=MAGNETIZER_BUILD_ID` |
| `MAGNETIZER_PAGE_ID` | No | The current page's bare id, e.g. `56` for a post, `about` for a special page, `photography` for a category page, `index`/`index-2`/`archive`/`search` otherwise. Never includes `.html`. Not used by Magnetizer itself — useful for e.g. a per-page tracking pixel. |
| `MAGNETIZER_PAGE_SCRIPTS` | No | Empty on every page except `search.html`, where it's a `<script>` tag loading `resources/search.js`. Place it just before `</body>` so only the search page pays for that script. |

Example `templates/index.html`:

```html
<!DOCTYPE html>
<html lang="en">
  <head>
    <meta charset="UTF-8">
    MAGNETIZER_METADATA
    <link rel="stylesheet" href="resources/style.css?v=MAGNETIZER_BUILD_ID">
  </head>
  <body>
    <header><a href="/">My site</a></header>
    MAGNETIZER_CONTENT
  </body>
</html>
```

## Content files

All files live flat in `content/` — no subdirectories.

- Markdown files: `{post-id}.md` (e.g. `42.md`)
- Image files: `{post-id}-image-{nn}.jpg/jpeg/png/svg` (e.g. `42-image-01.jpg`) — numbering must start at `01` with no gaps; the build errors out otherwise. Raster images have all EXIF metadata (camera model, GPS, timestamps) stripped from the resized/thumbnail output for privacy; an EXIF orientation tag, if present, is applied to the pixels first so the photo still displays right-side up.
- Comment files: `{post-id}-comment-{nn}.md` or `{name}-comment-{nn}.md` (e.g. `42-comment-01.md`, `about-comment-01.md`) — see [Comments](#comments)
- One `{name}.md` per entry in `special_pages` (e.g. `about.md`, `cookies.md`) — see [Special pages](#special-pages)

Posts are displayed in reverse order by post ID — a higher ID means a newer post.

## Special pages

Configure standalone pages — an about page, a cookies policy, a now page, etc. — via `special_pages` in `config.yaml`:

```yaml
special_pages:
  - about
  - cookies
  - now
```

For each name listed, Magnetizer requires a matching `content/{name}.md` and generates `dist/{name}.html` — the build errors out if the `.md` file is missing. Each special page supports the same frontmatter and images as a regular post (`date` is optional; omit it and no date footer is rendered), and is rebuilt whenever its `.md` or images change on a full or partial build.

Special pages are never linked to automatically — add them to `navigation` if you want a link in your template — and they're excluded from index pages, category pages, the archive, the feed, and post navigation.

## 404 page

GitHub Pages serves `404.html` at the site root as a custom error page. Post id `404` is always rejected (the build errors if `content/404.md` exists), and you can author a 404 page under a different filename via two config keys — set both, or neither:

```yaml
404-page-input-filename: error-404.md
404-page-output-filename: 404.html
```

`404-page-output-filename` must be a plain filename with no path separators (not `.` or `..` either) — it's used directly as a path inside `dist/`. The `404.md` reservation also can't be dodged by naming the 404 page's own input file `404.md`, or adding `"404"` to `special_pages`.

It behaves just like a special page (same frontmatter/image support, rebuild-on-change) except it's also excluded from `sitemap.xml`.

## Dynamic values

Posts and special pages can include shortcode-style placeholders that are computed at build time and inserted into the rendered HTML:

```text
{{ post_count }}
```

Whitespace inside the braces is optional (`{{post_count}}` and `{{ post_count }}` are equivalent). Shortcodes are only expanded in ordinary text — not inside `` <code> ``, `<pre>`, `<script>`, `<style>`, HTML comments, or tag attributes — so the syntax can be shown literally in a post (e.g. inside backticks) without being expanded.

| Shortcode | Renders |
| --- | --- |
| `{{ post_count }}` | Total number of published posts |
| `{{ word_count }}` | Total word count across all published posts |
| `{{ image_count }}` | Total number of images across all published posts |
| `{{ today }}` | The build date, as `D/M/YY` (e.g. `17/7/26`) |
| `{{ now }}` | The build date and time, e.g. `2.43 pm on 24 September 2026` |
| `{{ ai_post_list }}` | A `<ul>` of posts with `ai_assisted: true`, newest first by `date` |
| `{{ favourite_post_list }}` | A `<ul>` of posts with `favourite: true`, newest first by `updated` (or `date` if unset) |

"Published posts" means posts with their own page — special pages, index/category/archive pages don't count. The three counts (`post_count`, `word_count`, `image_count`) are drawn only from that set. `{{ ai_post_list }}` and `{{ favourite_post_list }}` are the exceptions — a special page with `ai_assisted: true` or `favourite: true` shows up there too, alongside qualifying posts, even though it's never counted. `{{ favourite_post_list }}` ranks by whichever is more recent, `updated` or `date` (the same precedence the Atom feed uses for its own `<updated>` timestamps — see the `updated` entry in [Frontmatter reference](#frontmatter-reference)), so a long-published favourite that was recently revised outranks one nobody's touched since; `{{ ai_post_list }}` only ever looks at `date`. Numbers 1,000 and above render with a comma thousands-separator (e.g. `12,345`).

Each expanded value is wrapped for styling: scalars in `<span class="post-count">42</span>` (underscores in the name become hyphens in the class); `{{ ai_post_list }}` and `{{ favourite_post_list }}` render their own `<ul class="ai-post-list">` / `<ul class="favourite-post-list">`, or that same `<ul>` with just `<li>(none)</li>` if no posts qualify. Put either on its own line (blank lines before and after) so it isn't trapped inside a `<p>`.

An unrecognised shortcode name is left as literal text and produces a build warning naming the shortcode and the file it's in. A `{{ ... }}` with no closing braces is just left as plain text, silently.

Because a page like this can go stale purely from *other* content changing (a new post changes `post_count` everywhere it's shown), a page using a shortcode is rebuilt on any full or partial build where something changed anywhere — not just when its own file changes. A build with no changes at all is still a true no-op, though — nothing is rebuilt "just in case".

## Archive page

The archive page (`dist/archive.html`) lists all dated posts grouped by month, Notes included. It opens with an `<h1>Archive</h1>` heading, immediately followed by a GitHub-style contribution calendar — a rolling 370-day grid of every published post, split into 37 columns of 10 days each, coloured by how many posts fell on each day (`level-0` for none up to `level-5` for five or more). Unlike a calendar-week-aligned grid, a column here is just "10 consecutive days" with no weekday meaning — the very last cell of the very last column is always the build date itself, whatever day of the week that is, so today always sits in the same (bottom-right) spot in the grid. Because the window always ends exactly on the build date, every one of the 370 cells is always a real day — there's no "hasn't happened yet" case to render as blank space. Clicking a filled-in day links to the newest post from that day, at its anchor on `index.html` (or whichever paginated index page it falls on); a day with one or more posts carries a `data-tooltip` attribute describing it (plus `aria-label` on its link), e.g. `25 August: 3 posts` — deliberately a data attribute rather than `title`, since Magnetizer emits data only and a project's own CSS renders the actual tooltip. A day with no posts has no tooltip. The `<h2>Publishing calendar</h2>` heading carries no number itself; a summary paragraph below it states the same window's total in prose: `I have posted 248 posts so far.` When there's a current posting streak, that same paragraph continues with a second clause reporting it in Monday-Sunday calendar weeks (not a rolling 7-day period, so a post on the Monday of one week and the Sunday of the next still counts as two consecutive weeks): `I have posted 248 posts so far, and have posted every week for the last 6 weeks.` — the clause (and its leading comma) is omitted entirely, not just shown as zero, when there's no current streak. Nested at the end of the same `<section>`, a `<p class="last-updated">` states when the page was built, e.g. `The last update was at 2.43 pm on 24 September 2026.`, using the same date/time format as the `{{ now }}` shortcode above — it lives inside `.contribution-calendar` (rather than after it) so a project's CSS can size the heading, summary, and this line all from one selector on the section, instead of repeating a font-size per element. The categories/photo-archive/monthly-list sections described below follow, in the same order as before:

```html
<section class="contribution-calendar">
  <h2>Publishing calendar</h2>
  <p class="calendar-summary">I have posted <strong><span class="calendar-post-count">248</span> posts</strong> so far, and have posted every week for the last <strong>6 weeks</strong>.</p>
  <div class="calendar">
    <div class="calendar-months">
      <span class="calendar-month">Aug</span>
      <span class="calendar-month"></span>
      ...
    </div>
    <div class="calendar-columns">
      <div class="calendar-column">
        <span class="calendar-day level-0"></span>
        <a href="index.html#post-42" class="calendar-day level-2" data-tooltip="27 May: 2 posts" aria-label="27 May: 2 posts"></a>
        ...
      </div>
      ...
    </div>
  </div>
  <p class="last-updated">The last update was at 2.43 pm on 24 September 2026.</p>
</section>
```

As with everything else Magnetizer generates, this is bare structure only — no inline styles — so the actual grid layout, sizing, colour scale, and tooltip appearance come entirely from the project's own `resources/` CSS.

```html
<main>
  <h1>Archive</h1>
  <div class="archive-months">
    <section>
      <h3>May 2026</h3>
      <ul>
        <li class="full-post"><span class="day">16</span><a href="42.html">Post title</a></li>
        ...
      </ul>
    </section>
    ...
  </div>
</main>
```

Each month heading is an `<h3>`, one level below the page's own `<h2>Blog Posts</h2>` — it's a subsection of the monthly list, not a sibling heading. Every month `<section>` is wrapped in a single `<div class="archive-months">`, so a project's CSS can flow them across multiple columns on wide viewports via `column-count` — see [Archive column layout](spec/specification.md#archive-column-layout) in the spec for the full detail. Magnetizer itself doesn't decide which months land in which column; the browser balances them.

Each `<li>` gets the post's type class (`full-post`, `image-post`, or `note`) and its link text follows the title → `name` → excerpt → generated-fallback priority order described in [Post types](#post-types).

If `categories` is configured and at least one category has a matching post, a categories list is inserted after the contribution calendar. When that list, a photo archive section (see below), or both appear, a `<h2>Blog Posts</h2>` heading is shown before the monthly sections:

```html
<main>
  <h1>Archive</h1>
  <div class="archive-columns">
    <div class="archive-categories">
      <h2>Categories</h2>
      <ul>
        <li><a href="photography.html">Photography</a> (34)</li>
        <li><a href="travel.html">Travel</a> (12)</li>
      </ul>
    </div>
    <div class="archive-photos">
      <h2>Photo archive</h2>
      ...
    </div>
  </div>
  <h2>Blog Posts</h2>
  ...
</main>
```

Each category link shows the number of posts in that category in parentheses. Categories are listed in descending order of post count, and only if they have at least one matching post.

Right where the `<h2>Blog Posts</h2>` heading sits — after it when shown, in the same spot when it isn't — a link offers a random post instead of browsing:

```html
<p class="archive-random"><a href="random.html">Jump to a random post →</a></p>
```

See [Random post page](#random-post-page).

If the blog has at least one qualifying photo (see [Gallery page](#gallery-page)), a `<div class="archive-photos">` section is inserted alongside the categories. It shows up to the 5 most recent photos as thumbnails, each linking to its own post, followed by a single link to the gallery with a camera icon and the total photo count:

```html
<div class="archive-photos">
  <h2>Photo archive</h2>
  <ol class="archive-gallery-preview">
    <li><a href="42.html"><img src="42-image-01-thumb.jpg" alt="Sunset over the bay" width="400" height="400" loading="lazy"></a></li>
    ...
  </ol>
  <p class="archive-gallery-count"><a href="gallery.html"><span>67</span> photos in the archive</a></p>
</div>
```

Each thumbnail uses the same thumbnail file, alt text, and dimensions as on the gallery page itself, newest first, and links to the post that photo belongs to (not to `gallery.html`). Fewer than 5 thumbnails appear if the blog has fewer than 5 photos in total. The `<p class="archive-gallery-count">` link always follows the list and always links to `gallery.html`; its count reflects every qualifying photo on the site, not just the ones shown as thumbnails. Magnetizer emits no icon here — same as the `favourite` class's star — any icon is added entirely by the project's own CSS.

If at least one post or favourited special page has `favourite: true`, a `<div class="archive-favourites">` section is inserted alongside the categories and photo archive:

```html
<div class="archive-favourites">
  <h2>Personal Picks</h2>
  <ul class="favourite-post-list">
    <li><a href="42.html">Post title</a></li>
    ...
  </ul>
</div>
```

This is the same list `{{ favourite_post_list }}` renders (see [Dynamic values](#dynamic-values)): newest first by `updated` (falling back to `date`), favourited special pages included alongside favourited posts. It's omitted entirely when nothing qualifies — unlike `{{ favourite_post_list }}`, the archive never shows the `<li>(none)</li>` fallback.

`archive-categories`, `archive-photos`, and `archive-favourites` all sit inside `archive-columns` — whichever of the three exist; if only one does, it's the sole child. Unlike a fixed two-column pair, up to three blocks of uneven height need to flow and balance across a 2-column layout without any one splitting across the break — the same job `archive-months` already does for month sections — so pair `archive-columns` with CSS multi-column flow (`column-count: 2`) rather than `display: flex`, giving each direct child `break-inside: avoid`. Magnetizer ships no default column CSS or breakpoint of its own.

The page always ends with a `<h2>Browse all posts by page</h2>` section linking to every paginated index page by number, middle-dot separated:

```html
<h2>Browse all posts by page</h2>
<p class="archive-index-pages"><a href="index.html">1</a> · <a href="index-2.html">2</a> · <a href="index-3.html">3</a></p>
```

Unlike the index pages' own "Newer/Older" nav, this always lists every page and never omits or marks the current one — the archive isn't itself one of the paginated pages, so there's no "current page" to skip. It's always shown, even when there's only a single index page (just a lone `1`), and the page count is driven by `posts_per_page`, counting every published post the same way the index pages themselves do.

## Gallery page

Every raster image on the blog — top-level or placed inline via `{{ image N }}`, on any post, including `noindex` and draft ones — gets a second derivative alongside its full-size `-resized` version: a `{post-id}-image-{nn}-thumb.{ext}` thumbnail, capped at `thumbnail_max_dimension`/`thumbnail_quality` from config. SVGs are never thumbnailed, since they're never resized either. A special page's images are resized and thumbnailed the same way, but never appear in the gallery itself. Thumbnail generation doesn't care whether the gallery page itself will actually show the image — see below.

Magnetizer collects every published post's photos (drafts excluded), newest post first, into a paginated gallery — `dist/gallery.html`, `gallery-2.html`, etc., `gallery_per_page` photos per page — generated under the same conditions as the index pages (not generated at all if the blog has no raster images). Pagination is strict by photo count, so a post with a lot of photos can have some spill onto the next gallery page.

```html
<main>
  <h1>Photos</h1>
  <ul id="gallery">
    <li class="gallery-item" data-post="26">
      <a href="26.html#post-26" data-full="26-image-01-resized.jpg">
        <img src="26-image-01-thumb.jpg" alt="A sunset" width="400" height="267" loading="lazy">
      </a>
    </li>
    ...
  </ul>
</main>
```

`data-full` points at the full-size resized image, for a project to wire up its own lightbox — Magnetizer ships none. Each gallery page except the last carries exactly one `<a class="load-more">` link to the next (older) page; Magnetizer generates no JavaScript itself, but this stable markup contract — `<ul id="gallery">` with `<li>` children, `.load-more` on the older link — lets a project's own `resources/` JS turn the plain pagination into a "load more" button. See [the spec](spec/specification.md#load-more) for the full markup contract and an illustrative implementation.

## Search page

Every full build generates `dist/search.html` — a static shell (heading, accessible `<form role="search">`, empty results container) with no query-reading or result-rendering logic of its own, since the page is generated once and there's no server to consult a `?q=` parameter against at request time. A project's own `resources/search.js` (loaded via `MAGNETIZER_PAGE_SCRIPTS`, see [Templates](#templates)) reads the URL client-side and queries [Pagefind](https://pagefind.app)'s generated index; Magnetizer ships none, the same way it ships no gallery "load more" JS.

Every build also runs Pagefind indexing over `dist/` (via a pinned `npx pagefind@1.5.2`, so a bare `npx pagefind` can't silently pick up a newer release and change the index between builds) after all pages are written. This requires Node and network access to resolve the `pagefind` package (cached after the first run); a nonzero exit, a timeout, or a missing `npx` binary aborts the build with a red `ERROR`.

To avoid indexing the same article twice (once on its own page, once again embedded in an index/category/archive/gallery listing) and to keep chrome out of results, Magnetizer marks listing pages' `<main>` with `data-pagefind-ignore` — only a post's own canonical page is indexed. On that canonical page, the post's `<h1>` carries `data-pagefind-meta="title"` and its `<time>` carries `data-pagefind-meta="date"`, so Pagefind's result metadata doesn't have to be scraped from the `{post_title} - {site_name}` `<title>` tag. `search.html` itself is also `data-pagefind-ignore`d, and so is any post, special page, or the 404 page when it has `noindex: true`, or any post with `draft: true` — a page excluded from `sitemap.xml` is excluded from the site's own search too. A project's own template is responsible for excluding its own repeated chrome (header, footer, nav) the same way — Magnetizer only controls the content it generates.

## Random post page

Every full build generates `dist/random.html`, which redirects to a random dated post rather than showing any content of its own:

```html
<main data-pagefind-ignore>
<h1>Random post</h1>
<p id="random-status">Taking you to a random post…</p>
</main>
```

The list of post URLs and the redirect itself are passed via `MAGNETIZER_PAGE_SCRIPTS`, the same mechanism `search.html` uses for `search.js` (see [Templates](#templates)) — not baked into `MAGNETIZER_CONTENT` above. That placement matters: `MAGNETIZER_PAGE_SCRIPTS` lands just before `</body>`, after a project's own sitewide analytics pixel/beacon, so that pageview is already on its way before the redirect navigates away.

```html
<script>
var urls = ["3.html", "2.html", "1.html"];
window.location.replace(urls[Math.floor(Math.random() * urls.length)]);
</script>
```

The URL list is rebuilt on every full build from every dated, published, non-draft post — `noindex: true` posts are included (same as the archive and the feed), drafts aren't. An empty list updates `#random-status` with a message instead of redirecting anywhere. `random.html` gets a `<meta name="robots" content="noindex">` tag and is excluded from `sitemap.xml`, `feed.xml`, and `posts.json` — the same treatment as `search.html` for the sitemap/feed/posts.json part, plus `noindex` on top since (unlike search) this page has nothing worth a search engine ever landing on. `random` is a reserved slug and a valid `metadata.yaml` key, the same as `search`/`archive`/`gallery`.

## Publishing

`dist/` must be a clone of your GitHub Pages repository, kept that way across a full rebuild — `--flush` deliberately preserves `.git`, `CNAME`, and `.nojekyll` rather than deleting them along with everything else. Magnetizer itself has no built-in way to push `dist/` anywhere; publishing it (via CI, a manual `git push`, or anything else) is outside this tool's scope. (An earlier `build.py --push`/`--force` existed for this; removed as unnecessary now that CI is the normal publishing path — see `magnetizer`#71, or git history if a similar built-in step is ever genuinely needed again.)

To publish the project's own source (`content/`, `resources/`, etc.) rather than the generated `dist/` output, use `publish.py [MESSAGE]` instead — it pulls from `origin main` first (fast-forward only; it stops without publishing if that fails), builds locally as a sanity check, then commits and pushes to `origin main`. If the build has warnings (e.g. an unknown category), it stops before committing — the local build is still there to preview. Fix the warnings, or use `publish.py --force` to publish anyway. Prints `Nothing to publish` and exits cleanly if there's nothing to commit.

`publish.py`'s read counterpart is `pull.py` — run it to catch up the project's entire source on changes made elsewhere: a post dropped in `inbox/` from the iPad and ingested by CI, or any other tracked file (templates, resources, `config.yaml`, etc.) pushed from another machine. It only ever fast-forwards: `Already up to date.` when there's nothing new, `Pulled N commit(s).` on a clean fast-forward, or a clear error with no changes made if local `main` and `origin/main` have diverged — resolve that manually (e.g. `git rebase origin/main`), the same as any other git conflict.

## Running in CI

A fresh CI checkout resets every file's mtime, which breaks the sitemap's `<lastmod>` (derived from file mtimes). Run `restore_mtimes.py` on `content/` and `resources/` — from a checkout with full history (`fetch-depth: 0`, not shallow) — before building.

After a build, `check_gps.py [DIRECTORY]` (default `dist`) scans real output for GPS EXIF data and reports counts only. The unit tests already cover the EXIF-stripping code path against fixtures; this checks the actual published files, which matters more once they're going to a public repo.

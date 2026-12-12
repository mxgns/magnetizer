# Changelog

> [!NOTE]
> This changelog is primarily authored and maintained by Claude Code.

## Released changes

### 12/12/26

- `new-post.py` and `publish.py` pull from origin first
- `publish.py` stops on build warnings unless `--force` is given
- Build warnings are re-reported on every build until fixed

### 07/12/26

- `build.py --export`: full-contents XML export of all posts and pages
- Blog Slack messages show the pushed commit's message
- Related posts can be listed as an inline array: `related: [12, 7]`

### 06/12/26

- Related posts: a post listing itself is shown unlinked instead of skipped

### 22/11/26

- Blog build warnings and errors posted as Slack thread replies
- `preview.py` opens the most recently edited page instead of the homepage
- Blog Slack messages list new and updated posts, with links
- Clearer Slack CI notifications, with PR details and what failed

### 21/11/26

- Added related posts
- Generated headings are no longer shown on untitled posts

### 20/11/26

- Added Slack notifications for CI test results
- Added `preview.py`: builds, then serves the site locally

### 08/11/26

- Removed single-file preview builds (`build.py FILENAME`); never used
- Added a LICENSE file (All rights reserved)
- Split build() into _build_single_page/_build_full, sharing _prepare_build
- Bumped pymdown-extensions to 12.3, pinning smart_mark to keep old behavior
- Added `ruff check` to CI, with an explicitly pinned rule set
- Fixed: blog refresh dispatch passed a `refresh` input Blog's workflow dropped
- Extracted shared _write_paginated_page helper for index/category/gallery

### 07/11/26

- Added `external_paths` config, exempting other Workers' routes from linkcheck

### 02/11/26

- Added `random.html`: redirects to a random post, linked from the archive
- Added `{{ favourite_post_list }}`, ranked by `updated`, and archive picks
- Generated post excerpts (titleless posts) now strip emoji

### 01/11/26

- Added `updated` frontmatter: revision date shown in footer and feed

### 31/10/26

- Removed "short note" as a public concept: no more tag, count, or notes.html

### 29/10/26

- Post heading/meta title now fall back to a body excerpt, same as the archive

### 27/10/26

- Removed `?src=atom` from feed entry/read-more links (tracking decommed)

### 24/10/26

- Post body headings now start at # and ##, shifted automatically per page
- Inline images can now link to a custom page via [{{ image N }}](url)

### 23/10/26

- Paired `{{ image N }}` tokens render side by side, same height, uncropped
- Fixed: paired images didn't link through to the post on index pages

### 9/10/26

- Extracted shared _build_post_images helper, used by both post kinds
- ingest.py now derives image alt text from a deliberately-named file

### 8/10/26

- Added default_category config key, used by ingest.py for uncategorised posts
- ingest.py now rejects a misconfigured default_category before ingesting
- Extracted shared git_utils.py from pull.py and source_publisher.py
- SVG images copied to dist/ now have <script> tags stripped

### 7/10/26

- Removed build.py --push/--force and publisher.py; publishing stays external
- Bug fix: stale index/category/notes/gallery pages no longer linger in dist/

### 6/10/26

- Added ingest.py: turns an inbox/ drop-folder into a numbered post
- Added pull.py: fast-forwards the project's own source from origin main
- build.py --push now requires --force, to guard against CI being bypassed

### 5/10/26

- Reintroduced draft posts (draft: true), now excluded everywhere

### 4/10/26

- Archive page now ends with a "Browse all posts by page" index-page link list
- Added restore_mtimes.py and check_gps.py for CI builds
- Added publish.py: builds locally then commits/pushes project source
- Manifest now tracks file content hashes, not just mtimes
- Bug fix: deleting the newest/oldest post could skip its real neighbor

### 3/10/26

- Thumbnails now round scaled dimensions instead of truncating

### 1/10/26

- Archive page's photo archive section now shows thumbnails and a count
- Search button icon is now CSS-only, no inline SVG

### 26/9/26

- build.py and new-post.py: -h/--help now describe every option
- --latest-images now orders images oldest-first within the post
- Gallery now shows each post's highest-numbered photo first

### 23/9/26

- new-post.py: --latest-images N DIRECTORY picks the N newest images

### 22/9/26

- Full builds now warn about broken internal links in dist/

### 21/9/26

- Bug fix: footnote defined after `<!-- more -->` no longer leaks as `[^1]`
- Footnotes are hidden on index/category/notes pages, post page only
- Added footnote support to post Markdown bodies
- Image-only posts fall back to alt texts for a meta description

### 14/9/26

- Added metadata.yaml for per-page title/description overrides

### 8/9/26

- Added meta descriptions for posts
- Added meta descriptions for categories
- Paginated pages now append " (Page N)" to meta description
- Bug fix: special pages now warn about missing alt texts
- Bug fix: special pages warn about title+name both set, or title w/o content

### 6/9/26

- Added a {{ now }} shortcode with the build time
- Archive page now shows when it was last updated
- Added --refresh: re-render everything, reusing unchanged images

### 5/9/26

- Exclude noindex pages from the Pagefind search index
- Generate search.html on full builds; Pagefind reindexes every build
- Archive calendar summary now also states the current weekly streak

### 3/9/26

- Inline post images now link to the post on index/category pages

### 2/9/26

- Strip EXIF metadata from resized images; fix lost orientation
- Strip script tags from the Atom feed
- Cut Atom feed entries at the Read more marker
- Added feed_max_posts config option to cap Atom feed length

### 31/8/26

- Added image thumbnails and a paginated gallery page

### 26/8/26

- Added support for tables

### 16/8/26

- Reverted the Atom feed to also include notes.

### 13/8/26

- Added posts.json for looking up title and category from a post id.
- Extracted `archive_display_text()` for reuse by `posts.json`

### 7/8/26

- Added a GitHub-style contribution calendar to the archive page
- Fixed archive month headings using `<h2>` instead of `<h3>`
- Wrapped archive categories/notes/months in column-layout containers

### 6/8/26

- Added comments, published manually using .md

### 2/8/26

- Atom feed entry links now carry a `?src=atom` tracking param
- Short notes excluded from the Atom feed

### 1/8/26

- AI disclosure banner now renders above the post heading

### 29/7/26

- Renamed "Notes" to "Short notes" in headings/links
- New `MAGNETIZER_PAGE_ID` template placeholder

### 28/7/26

- Added 404 page support

### 26/7/26

- External post links now open in a new tab
- Simplified "Back to homepage" links to a single "Blog home" link

### 23/7/26

- Removed the unused `draft` feature
- New `images_per_post` config

### 22/7/26

- New post types: Full post, Image post, and Note
- `name` frontmatter field: fallback label for untitled posts
- Untitled posts now always get a heading and meta title
- Renamed microblog posts to Notes; removed the length cap
- Archive link text now falls back through title → name → excerpt
- New build error/warnings for invalid, title+name, and title-only posts
- Renamed `micro_posts_per_page` config to `notes_per_page`

### 19/7/26

- New `noindex` frontmatter key
- Refactored `<head>` metadata into `MAGNETIZER_METADATA` placeholder
- Removed `{{ days_since_last_post }}` shortcode
- Smart typography also converts dashes and ellipses
- Split `build()` into named phase functions
- Consolidated config and frontmatter reference docs
- Fixed category pages never appearing in the build log

### 18/7/26

- Dynamic shortcodes, e.g. `post_count` and `ai_post_list`

### 17/7/26

- Inline post images
- AI disclosure banners, triggered from frontmatter

### 15/7/26

- Bug fix microblog character counts

### 14/7/26

- `:::` fenced containers / special divs

### 10/7/26

- Active navigation accessibility improvements

### 9/7/26

- Removed unused archive statistics block
- Configurable special pages, replacing fixed 'About' and 'Cookies'

### 8/7/26

- Configurable site navigation

### 7/7/26

- Updated untitled individual page meta titles to `Post N - site_name`
- Dedicated microblog pages
- Added SVG image support

### 6/7/26

- Improved console output + build fixes
- Added post counts to categories in the archive, ordering by count

### 17/6/26

- Added category pages to the sitemap
- Draft posts, generating individual post pages but not showing anywhere else
- Code and specification tidy-up, test clean up and improved resource syncing

### 16/6/26

- Post categories and category pages
- Article heading hierarchy: h1 on posts, h2 on index

### 15/6/26

- More-photos link to appear below post body

### 14/6/26

- Render quotation marks and apostrophes as typographic versions
- Favourite posts in Archive using frontmatter

### 13/6/26

- Meta description for index pages via config
- Photo-only posts as "Untitled" rather than “Photo” in archive
- Include images in Atom feed

### 11/6/26

- `MAGNETIZER_CANONICAL_URL` template placeholder
- 'More photos' link + removing archive stats
- `==highlighted text==` Markdown syntax rendered as `<mark>`

### 8/6/26

- Archive improvements (styling, structure & statistics)

### 7/6/26

- Reduce image sizes
- Configurable max length for microblog posts
- `sitemap.xml` and `robots.txt` file

### 6/6/26

- Cookies page
- Fixed post navigation when building individual post pages
- Verbose build output

### 5/6/26

- Micro-posts
- Tweaked article names for title-less posts on Archive page

### 3/6/26

- Tweaked untitled article names on Archive page
- Atom feed bug fixes (escaping titles, etc)

### 1/6/26

- New `MAGNETIZER_BUILD_ID` cache-busting placeholder
- Archive page listing all blogposts
- Image alt texts via frontmatter with build warning when missing

### 31/5/26

- Atom feed generation
- 'Newer' and 'Older' links on individual post pages
- Post excerpts with 'Read more' links on index pages
- 'About' page

### 24/5/26

- Initial launch

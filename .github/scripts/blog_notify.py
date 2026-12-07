#!/usr/bin/env python3
"""Post the Blog's Build and publish result to Slack.

Run by mxgns/blog's publish workflow from its magnetizer checkout
(.magnetizer/.github/scripts/blog_notify.py), from the blog repo root. Lists
new/updated posts and pages by diffing the blog source between the last
published commit (named in the Pages repo's "Build <sha>" commit) and HEAD,
so a page rebuilt only for its "next" link or a dynamic count isn't listed.
Stdlib only.
"""
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from slack_notify import UNAVAILABLE, _esc, _github, fetch_metadata  # noqa: E402

MAGNETIZER_REPO = "mxgns/magnetizer"
MAX_LISTED = 10

_CONTENT = re.compile(r"^content/(?P<id>.+?)(?:-(?P<kind>image|comment)-\d+)?\.\w+$")
_IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico", ".avif"}
_SITE_ORDER = ["templates", "CSS", "JS", "images", "resources", "config",
               "metadata", "workflow"]


def _sort_ids(ids):
    return sorted(ids, key=lambda i: (0, int(i), "") if i.isdigit() else (1, 0, i))


def _site_label(path):
    if path.startswith("templates/"):
        return "templates"
    if path.startswith("resources/"):
        ext = Path(path).suffix.lower()
        if ext == ".css":
            return "CSS"
        if ext == ".js":
            return "JS"
        return "images" if ext in _IMAGE_EXT else "resources"
    if path == "config.yaml":
        return "config"
    if path == "metadata.yaml":
        return "metadata"
    if path.startswith(".github/"):
        return "workflow"
    return None


def classify_changes(name_status):
    """[(status, path)] from `git diff --name-status --no-renames` -> change lists."""
    new, removed, touched, comments, site = set(), set(), set(), set(), set()
    for status, path in name_status:
        m = _CONTENT.match(path)
        if not m:
            label = _site_label(path)
            if label:
                site.add(label)
            continue
        page_id, kind = m.group("id"), m.group("kind")
        if kind is None and path.endswith(".md"):
            if status == "A":
                new.add(page_id)
            elif status == "D":
                removed.add(page_id)
            else:
                touched.add(page_id)
        elif kind == "comment" and status == "A":
            comments.add(page_id)
        else:  # images, and edited/removed comments
            touched.add(page_id)
    updated = touched - new - removed

    def split(ids):
        ids = _sort_ids(ids)
        return [i for i in ids if i.isdigit()], [i for i in ids if not i.isdigit()]

    new_posts, new_pages = split(new)
    updated_posts, updated_pages = split(updated)
    removed_posts, removed_pages = split(removed)
    return {
        "new_posts": new_posts, "updated_posts": updated_posts,
        "removed_posts": removed_posts, "new_pages": new_pages,
        "updated_pages": updated_pages, "removed_pages": removed_pages,
        "new_comments": _sort_ids(comments - removed),
        "site": [s for s in _SITE_ORDER if s in site],
    }


def count_warnings(build_log):
    m = re.search(r"^⚠ (\d+) warnings?:", build_log, re.MULTILINE)
    return int(m.group(1)) if m else 0


MAX_WARNING_LINES = 50


def warning_lines(build_log):
    """build.py's per-page warning lines ("  name   ⚠ message"), stripped."""
    return [line.strip() for line in build_log.splitlines()
            if line.startswith(" ") and "   ⚠ " in line]


def warnings_reply(lines):
    """Thread reply listing every build warning, or None if there are none."""
    if not lines:
        return None
    n = len(lines)
    heading = (":warning: *Build warning on 1 page*" if n == 1
               else f":warning: *Build warnings on {n} pages*")
    shown = lines[:MAX_WARNING_LINES]
    if n > MAX_WARNING_LINES:
        shown.append(f"… and {n - MAX_WARNING_LINES} more")
    return _code_reply(heading, shown)


MAX_ERROR_LINES = 20
_ANSI = re.compile(r"\x1b\[[0-9;]*m")


def _code_reply(heading, lines):
    # A ``` inside a line would end the code block early.
    lines = [line.replace("```", "'''") for line in lines]
    return "\n".join([heading, "```", *lines, "```"])


def error_excerpt(log):
    """The tail of a failed step's combined stdout/stderr -- where the error is."""
    lines = [line.rstrip() for line in _ANSI.sub("", log).splitlines() if line.strip()]
    if len(lines) > MAX_ERROR_LINES:
        return ["…"] + lines[-MAX_ERROR_LINES:]
    return lines


def error_reply(title, log):
    lines = error_excerpt(log)
    return _code_reply(f":x: *{title}*", lines) if lines else None


def thread_replies(*, build_log, ingest_log, publish_log,
                   build_failed, ingest_failed, publish_failed):
    """Thread replies under the main message: warnings, then each failure's error."""
    replies = [
        warnings_reply(warning_lines(build_log)),
        error_reply("Build error", build_log) if build_failed else None,
        error_reply("Inbox ingest error", ingest_log) if ingest_failed else None,
        error_reply("Publish error", publish_log) if publish_failed else None,
    ]
    return [r for r in replies if r]


def ingested_post(ingest_log):
    m = re.search(r"^Post (\d+) created\.", ingest_log, re.MULTILINE)
    return m.group(1) if m else None


def title_from_markdown(text):
    m = re.match(r"---\n(.*?)\n---", text, re.DOTALL)
    if m:
        t = re.search(r"^title:\s*(.+?)\s*$", m.group(1), re.MULTILINE)
        if t:
            return t.group(1).strip("'\"")
    return None


def trigger_label(event, ingested, flush=False, magnetizer_sha=None, magnetizer_pr=None,
                  magnetizer_subject=None):
    if event == "push":
        return f"Push · inbox post {ingested} ingested" if ingested else "Push to main"
    if magnetizer_sha:
        if magnetizer_pr:
            label = f"Magnetizer update <{magnetizer_pr['url']}|#{magnetizer_pr['number']}>"
        else:
            url = f"https://github.com/{MAGNETIZER_REPO}/commit/{magnetizer_sha}"
            label = f"Magnetizer update <{url}|`{magnetizer_sha[:7]}`>"
        if magnetizer_subject:
            subject = re.sub(r"\s*\(#\d+\)$", "", magnetizer_subject)
            label += f" — {_esc(subject)}"
        return label
    return "Manual run (full rebuild)" if flush else "Manual run"


def _list_line(singular, plural, ids, render):
    if not ids:
        return None
    label = singular if len(ids) == 1 else plural
    shown = ", ".join(render(i) for i in ids[:MAX_LISTED])
    more = f" and {len(ids) - MAX_LISTED} more" if len(ids) > MAX_LISTED else ""
    return f"{label}: {shown}{more}"


def _change_lines(changes, titles, removed_titles, site_url):
    def link(i):
        title = titles.get(i) or (f"#{i} (draft)" if i.isdigit() else i)
        return f"<{site_url}/{i}.html|{_esc(title)}>"

    def gone(i):
        return _esc(removed_titles.get(i) or (f"#{i}" if i.isdigit() else i))

    lines = [
        _list_line("New post", "New posts", changes["new_posts"], link),
        _list_line("Updated post", "Updated posts", changes["updated_posts"], link),
        _list_line("New page", "New pages", changes["new_pages"], link),
        _list_line("Updated page", "Updated pages", changes["updated_pages"], link),
        _list_line("Removed post", "Removed posts", changes["removed_posts"], gone),
        _list_line("Removed page", "Removed pages", changes["removed_pages"], gone),
        _list_line("New comment on", "New comments on", changes["new_comments"], link),
        f"Site changes: {', '.join(changes['site'])}" if changes["site"] else None,
    ]
    return [x for x in lines if x]


def build_message(*, status, published, publish_outcome, save_cache, step_outcomes,
                  sha, site_url, run_url, trigger, changes, titles, removed_titles,
                  warnings, ingest_failed, change=None):
    live = f"<{site_url}|PUBLISHED>"
    alert = False
    if published and save_cache != "success":
        alert = True
        heading = f"*🚀 BLOG · {live}, CACHE NOT SAVED*"
        detail = (f"🟠 Site published, but <{run_url}|saving the build cache failed>"
                  " · Next run does a full rebuild")
    elif status == "success":
        if published:
            heading = f"*🚀 BLOG · {live}*"
            detail = f"✅ <{run_url}|Build and publish successful>"
        elif publish_outcome == "success":
            heading = "*🚀 BLOG · NO CHANGES*"
            detail = f"✅ <{run_url}|Build successful> · Nothing new to publish"
        else:
            heading = "*🚀 BLOG · DRY RUN*"
            detail = f"✅ <{run_url}|Build successful> · Not published (dry run)"
    else:
        alert = True
        if status == "cancelled":
            what = "Run was cancelled"
        elif publish_outcome == "failure":
            what = "Publishing to the Pages repo failed"
        elif step_outcomes.get("build") == "failure":
            what = "Build failed"
        elif step_outcomes.get("commit_ingest") == "failure":
            what = "Committing the ingested inbox post failed"
        else:
            what = "CI setup failed (checkout or install)"
        heading = "*🚀 BLOG · PUBLISH FAILED*"
        detail = f"🔴 <{run_url}|{what}> · Nothing published"

    details = [detail, f"Trigger: {trigger}"]
    if changes:
        details += _change_lines(changes, titles, removed_titles, site_url)
    if warnings:
        noun = "page" if warnings == 1 else "pages"
        s = "" if warnings == 1 else "s"
        details.append(f"⚠️ <{run_url}|Build warning{s} on {warnings} {noun}>")
    if ingest_failed:
        details.append("⚠️ Inbox ingest failed · inbox/ left untouched")
    details.append(f"Commit: `{sha[:7]}`")
    if change:
        details.append(f"Change: {_esc(change)}")

    lines = [heading, ""] + [f"> {x}" for x in details]
    if alert:
        lines.insert(0, "<!here>")
    return "\n".join(lines)


def deliver(text, replies, *, bot_token, channel, webhook, api, post_webhook):
    """Post text; with a bot token, also post each of replies in its thread.

    Incoming webhooks can't thread (they don't return the message's ts), so
    the webhook fallback posts the main message only.
    """
    if bot_token and channel:
        ts = api("chat.postMessage", {"channel": channel, "text": text,
                                      "unfurl_links": False}, bot_token)["ts"]
        for reply in replies:
            api("chat.postMessage", {"channel": channel, "text": reply,
                                     "thread_ts": ts}, bot_token)
    elif webhook:
        post_webhook(webhook, {"text": text})


def _slack_api(method, payload, token):
    req = urllib.request.Request(
        f"https://slack.com/api/{method}", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json; charset=utf-8",
                 "Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        result = json.load(resp)
    if not result.get("ok"):
        raise RuntimeError(f"Slack {method} failed: {result.get('error')}")
    return result


def _post_webhook(url, payload):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=15).read()


def _git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def _read(path):
    try:
        return Path(path).read_text()
    except OSError:
        return ""


def _changes_since(prev):
    """Change lists since prev (a blog commit), or (None, {}) if unknown."""
    try:
        _git("rev-parse", "--verify", "--quiet", f"{prev}^{{commit}}")
        diff = _git("diff", "--name-status", "--no-renames", prev, "HEAD")
    except (subprocess.CalledProcessError, OSError):
        return None, {}
    pairs = [tuple(line.split("\t", 1)) for line in diff.splitlines() if "\t" in line]
    changes = classify_changes(pairs)
    removed_titles = {}
    for i in changes["removed_posts"] + changes["removed_pages"]:
        try:
            removed_titles[i] = title_from_markdown(_git("show", f"{prev}:content/{i}.md"))
        except subprocess.CalledProcessError:
            pass
    return changes, removed_titles


def main():
    env = os.environ
    webhook = env.get("SLACK_WEBHOOK_URL")
    bot_token, channel = env.get("SLACK_BOT_TOKEN"), env.get("SLACK_CHANNEL")
    if not (webhook or (bot_token and channel)):
        print("Neither SLACK_BOT_TOKEN+SLACK_CHANNEL nor SLACK_WEBHOOK_URL set; skipping.")
        return
    build_log = _read(env.get("BUILD_LOG", ""))

    try:
        sha = _git("rev-parse", "HEAD").strip()
    except (subprocess.CalledProcessError, OSError):
        sha = env.get("GITHUB_SHA", "")
    prev = env.get("PREV_SHA", "")
    changes, removed_titles = _changes_since(prev) if prev else (None, {})
    try:
        titles = {k: v.get("title") for k, v in json.loads(_read(env["POSTS_JSON"])).items()}
    except (ValueError, KeyError, AttributeError):
        titles = {}

    magnetizer_sha = env.get("MAGNETIZER_SHA") or None
    magnetizer_pr = magnetizer_subject = None
    if magnetizer_sha:
        token = env.get("GITHUB_TOKEN", "")
        subject, pr = fetch_metadata(MAGNETIZER_REPO, magnetizer_sha,
                                     lambda path: _github(path, token))
        magnetizer_pr = None if pr is UNAVAILABLE else pr
        magnetizer_subject = None if subject is UNAVAILABLE else subject

    # The pushed commit's own message -- not HEAD, which may be CI's ingest
    # commit. Other triggers aren't caused by a blog commit, so get none.
    change = None
    if env.get("EVENT") == "push" and env.get("GITHUB_SHA"):
        try:
            change = _git("log", "-1", "--format=%s", env["GITHUB_SHA"]).strip() or None
        except (subprocess.CalledProcessError, OSError):
            pass

    text = build_message(
        status=env["STATUS"],
        published=env.get("PUBLISHED") == "true",
        publish_outcome=env.get("PUBLISH_OUTCOME", ""),
        save_cache=env.get("SAVE_CACHE", ""),
        step_outcomes={"build": env.get("BUILD_OUTCOME"),
                       "commit_ingest": env.get("COMMIT_INGEST_OUTCOME")},
        sha=sha, site_url=env["SITE_URL"].rstrip("/"), run_url=env["RUN_URL"],
        trigger=trigger_label(
            env.get("EVENT", ""), ingested_post(_read(env.get("INGEST_LOG", ""))),
            flush=env.get("FLUSH") == "true",
            magnetizer_sha=magnetizer_sha, magnetizer_pr=magnetizer_pr,
            magnetizer_subject=magnetizer_subject),
        changes=changes, titles=titles, removed_titles=removed_titles,
        warnings=count_warnings(build_log),
        ingest_failed=env.get("INGEST_OUTCOME") == "failure",
        change=change,
    )
    replies = thread_replies(
        build_log=build_log, ingest_log=_read(env.get("INGEST_LOG", "")),
        publish_log=_read(env.get("PUBLISH_LOG", "")),
        build_failed=env.get("BUILD_OUTCOME") == "failure",
        ingest_failed=env.get("INGEST_OUTCOME") == "failure",
        publish_failed=env.get("PUBLISH_OUTCOME") == "failure",
    )
    deliver(text, replies, bot_token=bot_token, channel=channel,
            webhook=webhook, api=_slack_api, post_webhook=_post_webhook)
    print("\n\n".join([text, *replies]))


if __name__ == "__main__":
    sys.exit(main())

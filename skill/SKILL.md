---
name: solimen
description: Use when a web page needs JavaScript to show its content - WebFetch or curl returns an empty shell, "enable JavaScript", a loading spinner, a "checking your browser" interstitial, or a single-page app with the content missing - or when asked to render a page with solimen or save it as Markdown, HTML or PDF.
---

# solimen: read JavaScript-rendered pages

solimen renders a URL in a real Chromium browser and returns the DOM after the
scripts have run. The helper script talks to it, saves the result to files, and
prints only a short summary, so long pages don't flood your context.

`SCRIPT` below is `scripts/solimen.py` in this skill's base directory. Always
run it as `python3 SCRIPT ...`.

## When to reach for it

- **Default to WebFetch.** It's cheaper. Switch to solimen when WebFetch comes
  back thin: no body text, a "please enable JavaScript" notice, a spinner or
  skeleton, an empty app root, or a bot check page.
- **Go straight to solimen** for a known client-rendered app (dashboards, docs
  sites built as SPAs, search results pages that fill in after load) or when the
  user asks for solimen or a PDF/HTML copy of a page.
- **It won't help** with pages behind a login, a CAPTCHA, or a paywall. Say so
  instead of retrying.

## Workflow

1. Fetch as Markdown:

   ```bash
   python3 SCRIPT fetch 'https://example.com/page'
   ```

   It prints `state`, then each saved file with its size. If solimen isn't
   running, the script starts it in Docker first (container `solimen-skill`,
   on 127.0.0.1:5011; it takes up to a minute). Tell the user once that you
   started it.

2. Read the `.md` file with the Read tool. Large files: Grep for what you need,
   or read with `offset`/`limit`, rather than reading it all.

3. If the summary prints `warning: very little text`, or the Markdown lacks the
   content you came for, the page exported before the app finished rendering.
   Fetch again with a wait selector:

   ```bash
   python3 SCRIPT fetch 'https://example.com/page' --format html
   # list the classes and ids the page has, most frequent first:
   grep -oE '(class|id)="[^"]+"' /path/printed/above.html | sort | uniq -c | sort -rn | head -20
   python3 SCRIPT fetch 'https://example.com/page' --wait 'article h1'
   ```

   Choose the `--wait` selector from what the HTML actually contains (a
   results list, a repeated item class, a heading class), or from a generic
   content element you are sure will appear (`article`, `main h1`). The fetch
   then takes as long as the page takes to render, often several seconds. Each
   `--wait` must match for the export to fire; a selector that never matches
   costs the full 30 seconds and returns **nothing**, so use one or two
   selectors you're confident in, not a long list.

4. When the research is done and you started the container, stop it:
   `python3 SCRIPT stop`.

## Quick reference

| Need | Command |
|------|---------|
| Page as Markdown (default) | `fetch URL` |
| Wait for content to render | `fetch URL --wait '.results li'` |
| Mark an error page as failed | `fetch URL --wait main --fail '.error-page'` |
| Several formats | `fetch URL --format markdown --format html` |
| PDF for the user (keeps layout) | `fetch URL --format pdf` (needs wkhtmltopdf in the server; the Docker image has it) |
| Plain, restyled PDF | `fetch URL --format pdf-simplified` |
| Save to a chosen folder | `fetch URL --out DIR` (default: a new temp dir) |
| Is it up? / start / stop | `status` / `start` / `stop` |
| Use another server | `SOLIMEN_URL=http://host:port python3 SCRIPT ...` |

Exit codes: `0` loaded, `2` the page matched a `--fail` selector, `1` error
(the message says why; a timeout with `--wait` means the selector never matched).
`0` without `--wait` only means the page finished loading, not that its content
rendered: check for the low-text warning and for the content itself.

Concurrent fetches of the same URL share one browser tab and one result,
whatever their `--wait` selectors, so run retries of a URL one after another.

## Common mistakes

- **Pasting the HTML into context.** Read the Markdown file; open the HTML only
  to pick a selector, and Grep it rather than reading it whole.
- **Guessing many `--wait` selectors.** All of them must match. One wrong guess
  turns a fast fetch into a 30-second failure.
- **Retrying the same request after a timeout.** Change the selector or drop
  `--wait`; the same request will time out again.
- **Pointing solimen at internal addresses for someone else.** The API is
  unauthenticated and fetches any URL; keep it on loopback, as `start` does.

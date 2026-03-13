"""
Website PDF Crawler
-------------------
Crawls every page of a website (same domain only) and exports each as a PDF,
mirroring the URL structure into an output directory.

PDF quality is FireShot-like: pages are rendered in *screen* media mode so
@media-print rewrites are ignored and the page looks exactly as it does in
the browser.

Usage:
    python crawler.py [--out pdfs] [--concurrency 3] [--no-query] [--screenshot]

Environment:
    WEBSITE_URL                       - root URL to crawl (required)
    PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH - optional path to a Chromium binary

Example:
    WEBSITE_URL=https://example.com python crawler.py --out ./pdfs
"""

import argparse
import asyncio
import os
import re
import sys
from collections import deque
from pathlib import Path
from urllib.parse import urljoin, urlparse, urldefrag

from dotenv import load_dotenv
from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeout

load_dotenv()

# Viewport used for all pages — wide enough for desktop layouts.
VIEWPORT = {"width": 1440, "height": 900}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def normalise(url: str, strip_query: bool = False) -> str:
    """Return a canonical URL string (no fragment, optional no query)."""
    url, _ = urldefrag(url)
    if strip_query:
        p = urlparse(url)
        url = p._replace(query="", fragment="").geturl()
    return url.rstrip("/")


def url_to_path(url: str, base_url: str, out_dir: Path, ext: str = ".pdf") -> Path:
    """Convert a URL to a mirrored file-system path under *out_dir*."""
    parsed = urlparse(url)
    path_part = parsed.path.strip("/") or "index"
    parts = [re.sub(r'[\\:*?"<>|]', "_", p) for p in path_part.split("/")]

    if parsed.query:
        safe_query = re.sub(r'[\\/:*?"<>|&=]', "_", parsed.query)[:80]
        parts[-1] = f"{parts[-1]}?{safe_query}"

    rel = Path(*parts) if parts else Path("index")
    return out_dir / rel.with_suffix(ext)


def is_same_domain(url: str, base: str) -> bool:
    return urlparse(url).netloc == urlparse(base).netloc


def is_crawlable(url: str) -> bool:
    """Skip binary/media resources and non-http(s) schemes."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https", ""):
        return False
    skip_exts = {
        ".pdf", ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp",
        ".mp4", ".mp3", ".zip", ".gz", ".tar", ".woff", ".woff2",
        ".ttf", ".eot", ".ico", ".xml", ".json", ".csv",
    }
    suffix = Path(parsed.path).suffix.lower()
    return suffix not in skip_exts


# ---------------------------------------------------------------------------
# Page capture
# ---------------------------------------------------------------------------

async def _scroll_full_page(page) -> None:
    """
    Scroll the page from top to bottom in steps so that lazy-loaded images
    and dynamically injected links become visible/present in the DOM.
    """
    scroll_height = await page.evaluate("document.body.scrollHeight")
    step = 600
    pos = 0
    while pos < scroll_height:
        await page.evaluate(f"window.scrollTo(0, {pos})")
        await page.wait_for_timeout(80)
        pos += step
        # Re-measure — content can expand as we scroll
        scroll_height = await page.evaluate("document.body.scrollHeight")
    # Return to top so PDF starts from the beginning
    await page.evaluate("window.scrollTo(0, 0)")
    await page.wait_for_timeout(300)


async def _collect_links(page, base_url: str) -> list[str]:
    """
    Collect all navigable hrefs on the current page.

    Tries several strategies to cope with JS-heavy SPAs:
    - Standard <a href>
    - Next.js / Nuxt / Vue-Router <a> tags rendered after hydration
    - data-href / data-url attributes used by some frameworks
    """
    # Strategy 1: regular anchor hrefs (fully resolved by the browser)
    hrefs: list[str] = await page.eval_on_selector_all(
        "a[href]",
        "els => els.map(e => e.href)",
    )

    # Strategy 2: data-href / data-url attributes
    for attr in ("data-href", "data-url", "data-link"):
        extras: list[str] = await page.eval_on_selector_all(
            f"[{attr}]",
            f"els => els.map(e => e.getAttribute('{attr}'))",
        )
        hrefs.extend(
            urljoin(base_url, h) for h in extras if h and not h.startswith("javascript")
        )

    return hrefs


async def capture_page(page, url: str, dest: Path, screenshot: bool) -> list[str]:
    """
    Navigate to *url*, render it in screen mode, save to *dest*, and return
    discovered hrefs.  Returns an empty list on failure.
    """
    try:
        await page.set_viewport_size(VIEWPORT)
        # 'load' fires after initial HTML + subresources; we then wait for JS.
        await page.goto(url, wait_until="load", timeout=45_000)
        # Give JS frameworks time to hydrate and render navigation links.
        await page.wait_for_timeout(1500)
        # Try to also wait for network to settle (best-effort, ignore timeout).
        try:
            await page.wait_for_load_state("networkidle", timeout=8_000)
        except PlaywrightTimeout:
            pass
    except PlaywrightTimeout:
        print(f"  [timeout] {url}")
        return []
    except Exception as exc:
        print(f"  [error]   {url} — {exc}")
        return []

    # Scroll so lazy-loaded links are injected into the DOM before we collect.
    await _scroll_full_page(page)

    # Collect links BEFORE emulating print (emulate_media is page-wide).
    hrefs = await _collect_links(page, url)
    print(f"  [found]   {len(hrefs)} link(s) on {url}")

    dest.parent.mkdir(parents=True, exist_ok=True)

    # Render as screen so the page looks exactly as it does in the browser —
    # this is the key difference from a plain page.pdf() call and what makes
    # the output FireShot-like.
    await page.emulate_media(media="screen")

    if screenshot:
        # Full-page PNG screenshot: pixel-perfect, zero layout surprises.
        await page.screenshot(path=str(dest), full_page=True)
    else:
        # PDF with screen-media rendering.  Setting width= to the viewport
        # width prevents Chromium from re-flowing content for paper size.
        await page.pdf(
            path=str(dest),
            width=f"{VIEWPORT['width']}px",
            print_background=True,
            prefer_css_page_size=False,
        )

    print(f"  [saved]   {dest}")
    return hrefs


# ---------------------------------------------------------------------------
# Core crawler
# ---------------------------------------------------------------------------

async def crawl(
    root_url: str,
    out_dir: Path,
    concurrency: int,
    strip_query: bool,
    screenshot: bool = False,
) -> set[str]:
    root_url = normalise(root_url, strip_query)
    visited: set[str] = set()
    queue: deque[str] = deque([root_url])
    ext = ".png" if screenshot else ".pdf"

    chromium_exe = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH")
    launch_kwargs: dict = {"headless": True}
    if chromium_exe:
        launch_kwargs["executable_path"] = chromium_exe

    semaphore = asyncio.Semaphore(concurrency)

    async def worker(browser, url: str) -> None:
        async with semaphore:
            norm = normalise(url, strip_query)
            if norm in visited:
                return
            visited.add(norm)

            dest = url_to_path(norm, root_url, out_dir, ext)
            context = await browser.new_context()
            page = await context.new_page()
            try:
                hrefs = await capture_page(page, norm, dest, screenshot)
            finally:
                await context.close()

            for href in hrefs:
                href_norm = normalise(href, strip_query)
                if (
                    href_norm not in visited
                    and is_same_domain(href_norm, root_url)
                    and is_crawlable(href_norm)
                ):
                    queue.append(href_norm)

    async with async_playwright() as p:
        browser = await p.chromium.launch(**launch_kwargs)
        try:
            while queue:
                # Drain up to concurrency*2 unvisited URLs into a batch.
                batch: list[str] = []
                while queue and len(batch) < concurrency * 2:
                    url = queue.popleft()
                    norm = normalise(url, strip_query)
                    if norm not in visited:
                        batch.append(url)

                if batch:
                    await asyncio.gather(*(worker(browser, u) for u in batch))
        finally:
            await browser.close()

    return visited


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Crawl a website and export every page as a PDF (or screenshot)."
    )
    parser.add_argument("--out", default="pdfs", help="Output directory (default: pdfs)")
    parser.add_argument("--concurrency", type=int, default=3,
                        help="Parallel pages (default: 3)")
    parser.add_argument("--no-query", action="store_true",
                        help="Strip query strings when deduplicating URLs")
    parser.add_argument("--screenshot", action="store_true",
                        help="Save full-page PNG screenshots instead of PDFs "
                             "(pixel-perfect, FireShot-equivalent)")
    args = parser.parse_args()

    root_url = os.environ.get("WEBSITE_URL", "").strip()
    if not root_url:
        print("ERROR: WEBSITE_URL environment variable is not set.", file=sys.stderr)
        print("  Set it in a .env file or export it before running.", file=sys.stderr)
        sys.exit(1)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"Starting crawl of: {root_url}")
    print(f"Output directory:  {out_dir.resolve()}")
    print(f"Concurrency:       {args.concurrency}")
    print(f"Strip query:       {args.no_query}")
    print(f"Mode:              {'screenshot (PNG)' if args.screenshot else 'PDF (screen-media)'}")
    print()

    visited = asyncio.run(
        crawl(root_url, out_dir, args.concurrency, args.no_query, args.screenshot)
    )

    fmt = "PNG" if args.screenshot else "PDF"
    print(f"\nDone. {len(visited)} {fmt}(s) saved to {out_dir.resolve()}")


if __name__ == "__main__":
    main()

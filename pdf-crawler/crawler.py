"""
Website PDF Crawler
-------------------
Crawls every page of a website (same domain only) and exports each as a PDF,
mirroring the URL structure into an output directory.

Usage:
    python crawler.py [--out pdfs] [--concurrency 3] [--no-query]

Environment:
    WEBSITE_URL   - The root URL to start crawling (required)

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
from urllib.parse import urljoin, urlparse, urldefrag, urlencode, parse_qs

from dotenv import load_dotenv
from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeout

load_dotenv()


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


def url_to_path(url: str, base_domain: str, out_dir: Path) -> Path:
    """Convert a URL to a mirrored file-system path under *out_dir*."""
    parsed = urlparse(url)
    # Build a path fragment from the URL path, sanitising illegal chars
    path_part = parsed.path.strip("/") or "index"
    # Replace any remaining path separators within a segment with underscore
    parts = [re.sub(r'[\\:*?"<>|]', "_", p) for p in path_part.split("/")]

    # Append query string as suffix so unique query params get their own file
    if parsed.query:
        safe_query = re.sub(r'[\\/:*?"<>|&=]', "_", parsed.query)[:80]
        parts[-1] = f"{parts[-1]}?{safe_query}"

    rel = Path(*parts) if parts else Path("index")
    return out_dir / rel.with_suffix(".pdf")


def is_same_domain(url: str, base: str) -> bool:
    return urlparse(url).netloc == urlparse(base).netloc


def is_crawlable(url: str) -> bool:
    """Skip binary/media resources and mailto/tel links."""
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
# Core crawler
# ---------------------------------------------------------------------------

async def export_pdf(page, url: str, dest: Path) -> list[str]:
    """
    Navigate to *url*, export a PDF to *dest*, and return discovered hrefs.
    Returns an empty list on failure.
    """
    try:
        await page.goto(url, wait_until="networkidle", timeout=30_000)
    except PlaywrightTimeout:
        print(f"  [timeout] {url}")
        return []
    except Exception as exc:
        print(f"  [error]   {url} — {exc}")
        return []

    dest.parent.mkdir(parents=True, exist_ok=True)
    await page.pdf(path=str(dest), format="A4", print_background=True)
    print(f"  [saved]   {dest}")

    # Collect all hrefs on this page
    hrefs = await page.eval_on_selector_all(
        "a[href]",
        "els => els.map(e => e.href)",
    )
    return hrefs


async def crawl(root_url: str, out_dir: Path, concurrency: int, strip_query: bool):
    root_url = normalise(root_url, strip_query)
    visited: set[str] = set()
    queue: deque[str] = deque([root_url])
    semaphore = asyncio.Semaphore(concurrency)

    async def worker(browser, url: str):
        async with semaphore:
            norm = normalise(url, strip_query)
            if norm in visited:
                return
            visited.add(norm)

            dest = url_to_path(norm, root_url, out_dir)
            context = await browser.new_context()
            page = await context.new_page()
            try:
                hrefs = await export_pdf(page, norm, dest)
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

    chromium_exe = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH")
    launch_kwargs = {"executable_path": chromium_exe} if chromium_exe else {}

    async with async_playwright() as p:
        browser = await p.chromium.launch(**launch_kwargs)
        try:
            while queue:
                batch = []
                while queue and len(batch) < concurrency * 2:
                    url = queue.popleft()
                    norm = normalise(url, strip_query)
                    if norm not in visited:
                        batch.append(url)

                await asyncio.gather(*(worker(browser, u) for u in batch))
        finally:
            await browser.close()

    return visited


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Crawl a website and export every page as a PDF.")
    parser.add_argument("--out", default="pdfs", help="Output directory (default: pdfs)")
    parser.add_argument("--concurrency", type=int, default=3, help="Parallel pages (default: 3)")
    parser.add_argument(
        "--no-query",
        action="store_true",
        help="Strip query strings when deduplicating URLs",
    )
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
    print()

    visited = asyncio.run(
        crawl(root_url, out_dir, args.concurrency, args.no_query)
    )

    print(f"\nDone. {len(visited)} page(s) processed.")


if __name__ == "__main__":
    main()

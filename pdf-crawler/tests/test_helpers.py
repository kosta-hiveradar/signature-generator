"""Unit tests for pure helper functions (no browser needed)."""
import pytest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

from crawler import normalise, url_to_path, is_same_domain, is_crawlable


# ---------------------------------------------------------------------------
# normalise
# ---------------------------------------------------------------------------

class TestNormalise:
    def test_strips_fragment(self):
        assert normalise("https://example.com/page#section") == "https://example.com/page"

    def test_strips_trailing_slash(self):
        assert normalise("https://example.com/about/") == "https://example.com/about"

    def test_strips_query_when_requested(self):
        assert normalise("https://example.com/page?foo=1", strip_query=True) == "https://example.com/page"

    def test_keeps_query_by_default(self):
        result = normalise("https://example.com/page?foo=1")
        assert "foo=1" in result

    def test_strips_both_fragment_and_query(self):
        result = normalise("https://example.com/page?foo=1#bar", strip_query=True)
        assert result == "https://example.com/page"


# ---------------------------------------------------------------------------
# is_same_domain
# ---------------------------------------------------------------------------

class TestIsSameDomain:
    def test_same(self):
        assert is_same_domain("https://example.com/about", "https://example.com")

    def test_different(self):
        assert not is_same_domain("https://other.com/page", "https://example.com")

    def test_subdomain_is_different(self):
        assert not is_same_domain("https://sub.example.com/", "https://example.com")


# ---------------------------------------------------------------------------
# is_crawlable
# ---------------------------------------------------------------------------

class TestIsCrawlable:
    @pytest.mark.parametrize("url", [
        "https://example.com/page",
        "https://example.com/blog/post-1",
        "https://example.com/",
    ])
    def test_html_pages_crawlable(self, url):
        assert is_crawlable(url)

    @pytest.mark.parametrize("url", [
        "https://example.com/file.pdf",
        "https://example.com/image.jpg",
        "https://example.com/style.woff2",
        "https://example.com/data.json",
        "https://example.com/archive.zip",
    ])
    def test_binary_resources_not_crawlable(self, url):
        assert not is_crawlable(url)

    def test_mailto_not_crawlable(self):
        assert not is_crawlable("mailto:hello@example.com")

    def test_tel_not_crawlable(self):
        assert not is_crawlable("tel:+1234567890")


# ---------------------------------------------------------------------------
# url_to_path
# ---------------------------------------------------------------------------

class TestUrlToPath:
    BASE = "https://example.com"
    OUT = Path("/tmp/pdfs")

    def test_root_becomes_index(self):
        p = url_to_path("https://example.com", self.BASE, self.OUT)
        assert p == self.OUT / "index.pdf"

    def test_single_segment(self):
        p = url_to_path("https://example.com/about", self.BASE, self.OUT)
        assert p == self.OUT / "about.pdf"

    def test_nested_segments(self):
        p = url_to_path("https://example.com/docs/intro", self.BASE, self.OUT)
        assert p == self.OUT / "docs" / "intro.pdf"

    def test_query_string_included_in_filename(self):
        p = url_to_path("https://example.com/search?q=hello", self.BASE, self.OUT)
        assert "q" in p.stem or "hello" in p.stem

    def test_output_is_pdf_extension(self):
        p = url_to_path("https://example.com/page", self.BASE, self.OUT)
        assert p.suffix == ".pdf"

    def test_custom_extension(self):
        p = url_to_path("https://example.com/page", self.BASE, self.OUT, ext=".png")
        assert p.suffix == ".png"

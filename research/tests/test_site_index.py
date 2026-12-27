from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET


RESEARCH_ROOT = Path(__file__).resolve().parents[1]


class LinkCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.hrefs.extend(value for name, value in attrs if name == "href")


def _source_file_for_published_path(path):
    target = RESEARCH_ROOT / path
    if target.exists():
        return target
    if target.suffix == ".html":
        markdown_source = target.with_suffix(".md")
        if markdown_source.exists():
            return markdown_source
    return target


def test_research_index_internal_links_resolve():
    parser = LinkCollector()
    parser.feed((RESEARCH_ROOT / "index.html").read_text(encoding="utf-8"))

    local_paths = [
        urlsplit(href).path
        for href in parser.hrefs
        if not urlsplit(href).scheme and not urlsplit(href).netloc
    ]
    assert local_paths
    for path in local_paths:
        target = _source_file_for_published_path(path or "index.html")
        assert target.is_file(), f"Broken research index link: {path}"


def test_sitemap_urls_resolve_to_site_sources():
    sitemap = ET.parse(RESEARCH_ROOT / "sitemap.xml")
    namespace = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    locations = [
        element.text
        for element in sitemap.findall(".//s:loc", namespace)
    ]
    assert locations

    for location in locations:
        path = urlsplit(location).path
        site_path = path.removeprefix("/project_mantis/") or "index.html"
        target = _source_file_for_published_path(site_path)
        assert target.is_file(), f"Broken sitemap URL: {location}"

    robots = (RESEARCH_ROOT / "robots.txt").read_text(encoding="utf-8")
    assert "Sitemap: https://1243353366.github.io/project_mantis/sitemap.xml" in robots


def test_repository_homepage_exposes_research_and_crawler_guides():
    repository_root = RESEARCH_ROOT.parent
    parser = LinkCollector()
    parser.feed((repository_root / "index.html").read_text(encoding="utf-8"))

    assert "research/index.html" in parser.hrefs
    assert "llms.txt" in parser.hrefs
    robots = (repository_root / "robots.txt").read_text(encoding="utf-8")
    assert "Sitemap: https://1243353366.github.io/project_mantis/sitemap.xml" in robots
    assert (repository_root / "sitemap.xml").is_file()


def test_jekyll_includes_indexed_files_excluded_by_default():
    repository_root = RESEARCH_ROOT.parent
    config = (repository_root / "_config.yml").read_text(encoding="utf-8")
    included_files = {
        line.strip()[2:]
        for line in config.splitlines()
        if line.startswith("  - ")
    }
    assert {
        "research/README.md",
        "research/honeypot-tarpit/README.md",
        "research/fixtures/benign.json",
        "research/fixtures/positive-control.json",
    } <= included_files

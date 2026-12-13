"""Diet advice for the patient's own condition, from official health pages (owner's request).

The diet agent finds the condition in the patient's papers and asks for it here. Code matches the
condition's words to a fixed list of official pages (`data/condition_diet_sources.yaml`), or,
for any other condition, to MedlinePlus's official search service. It fetches only pages on the
allowed sites, and keeps only their sentences about food and drink. Only the condition's words
leave the app; nothing else about the patient is sent.
"""

import html
import re
import threading
from collections.abc import Callable
from functools import cache
from pathlib import Path
from urllib.parse import quote_plus, urlparse

import httpx
import yaml
from pydantic import BaseModel

from app.config import PROJECT_ROOT

SOURCES_FILE = PROJECT_ROOT / "data" / "condition_diet_sources.yaml"
MEDLINEPLUS_SEARCH = "https://wsearch.nlm.nih.gov/ws/query?db=healthTopics&retmax=2&term="
USER_AGENT = "AfterCare course project (synthetic data only)"
MAX_PAGES = 2
MAX_SENTENCES = 10
_FOOD = re.compile(
    r"\b(?:eat|eating|food|foods|diet|meal|meals|calorie|calories|protein|salt|sodium|fluid|"
    r"fluids|liquid|liquids|drink|drinks|drinking|alcohol|nutrition|nutrients|fiber|fibre|"
    r"fruit|fruits|vegetable|vegetables|grain|grains|sugar|potassium|phosphorus|carbohydrate|"
    r"carbohydrates|fat|fats)\b",
    re.IGNORECASE,
)
# Navigation, links and page furniture that happen to name a food word.
_NOT_ADVICE = re.compile(
    r"skip to main content|learn more|read more|home health|share this|cookie|subscribe|"
    r"worksheet|print this|\|",
    re.IGNORECASE,
)

Fetch = Callable[[str], str]


class ConditionPage(BaseModel):
    title: str
    url: str
    text: str  # the page's own sentences about food and drink, word for word


class ConditionDiet(BaseModel):
    condition: str  # as the papers write it
    matched: str | None  # the condition in the list it matched, if any
    pages: list[ConditionPage]


@cache
def _catalogue(path: Path = SOURCES_FILE) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    allowed = set(data["allowed_sites"])
    for entry in data["conditions"]:
        for url in entry["pages"]:
            if urlparse(url).hostname not in allowed:
                raise ValueError(f"{url} is not on an allowed site")
    return data


def allowed(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme == "https" and parsed.hostname in set(_catalogue()["allowed_sites"])


def _fetch(url: str) -> str:
    response = httpx.get(
        url, timeout=6.0, follow_redirects=True, headers={"User-Agent": USER_AGENT}
    )
    response.raise_for_status()
    final = str(response.url)
    if final != url and not allowed(final) and "wsearch.nlm.nih.gov" not in final:
        raise httpx.HTTPError(f"redirected off the allowed sites: {urlparse(final).hostname}")
    return response.text


_lock = threading.Lock()
_page_cache: dict[str, tuple[str, list[str]]] = {}


def page_title(raw: str) -> str:
    match = re.search(r"(?is)<title[^>]*>(.*?)</title>", raw)
    title = " ".join(html.unescape(match.group(1)).split()) if match else ""
    return title.split("|")[0].strip() or "Official health page"


def diet_sentences(raw: str) -> list[str]:
    """The page's own sentences about food and drink, word for word, at most MAX_SENTENCES."""
    body = re.sub(r"(?is)<(head|script|style|nav|header|footer|noscript)[^>]*>.*?</\1>", " ", raw)
    # A paragraph, list item or heading ends a sentence, so page parts never run together.
    body = re.sub(r"(?i)</(?:p|li|h[1-6]|div|td|tr|section|article)>|<br\s*/?>", "\n", body)
    blocks = html.unescape(re.sub(r"<[^>]+>", " ", body)).split("\n")
    found: list[str] = []
    sentences = (
        sentence
        for block in blocks
        for sentence in re.split(r"(?<=[.!?])\s+", " ".join(block.split()))
    )
    for sentence in sentences:
        words = sentence.split()
        if not (6 <= len(words) <= 45) or not _FOOD.search(sentence):
            continue
        if _NOT_ADVICE.search(sentence) or sentence in found:
            continue
        found.append(sentence)
        if len(found) == MAX_SENTENCES:
            break
    return found


def _page(url: str, fetch: Fetch) -> ConditionPage | None:
    if not allowed(url):
        return None
    with _lock:
        cached = _page_cache.get(url)
    if cached is None:
        raw = fetch(url)
        cached = (page_title(raw), diet_sentences(raw))
        with _lock:
            _page_cache[url] = cached
    title, sentences = cached
    if not sentences:
        return None
    return ConditionPage(title=title, url=url, text=" ".join(sentences))


def _match(condition: str) -> dict | None:
    text = condition.casefold()
    for entry in _catalogue()["conditions"]:
        if any(re.search(r"\b" + re.escape(word), text) for word in entry["words"]):
            return entry
    return None


def _search_medlineplus(condition: str, fetch: Fetch) -> list[str]:
    """The top MedlinePlus health-topic pages for the condition (official NIH search)."""
    raw = fetch(MEDLINEPLUS_SEARCH + quote_plus(condition[:80]))
    return [url for url in re.findall(r'<document[^>]*url="([^"]+)"', raw) if allowed(url)]


def read_condition_diet(condition: str, fetch: Fetch = _fetch) -> ConditionDiet:
    """Official diet advice for the condition the papers name. A page that cannot be read is
    skipped; nothing is invented when none can."""
    condition = " ".join(condition.split())[:120]
    entry = _match(condition)
    urls = list(entry["pages"]) if entry else []
    if not urls:
        try:
            urls = _search_medlineplus(condition, fetch)
        except httpx.HTTPError:
            urls = []
    pages: list[ConditionPage] = []
    for url in urls[:MAX_PAGES]:
        try:
            page = _page(url, fetch)
        except httpx.HTTPError:
            continue
        if page is not None:
            pages.append(page)
    return ConditionDiet(condition=condition, matched=entry["name"] if entry else None, pages=pages)

"""
News Analyzer module for Macro Economic Analysis System.
Fetches and categorizes major macroeconomic news as provenance-rich,
uninterpreted context for research review.
"""

import html
import logging
import re
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta, timezone
from email.utils import parsedate_to_datetime
from textwrap import shorten
from threading import BoundedSemaphore
from time import monotonic
from typing import Dict, List, Any, Optional
from urllib.parse import parse_qsl, quote_plus, urlsplit

from storage import MacroStorage

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)

# Four days covers weekends and a Monday holiday. Enforce this from publication
# time, even when the aggregator repeatedly returns the same old release.
NEWS_WINDOW = timedelta(days=4)
FEED_WORKERS = 5
SOCKET_TIMEOUT = 5
FEED_DEADLINE = 10
MAX_FEED_BYTES = 2_000_000
MACRO_FEED_LIMIT = 4
COMPANY_FEED_LIMIT = 3
OFFICIAL_FEEDS = [
    ("Federal Reserve Board", "Federal Reserve & Liquidity", "https://www.federalreserve.gov/feeds/press_monetary.xml"),
    ("Bureau of Economic Analysis", "Income & GDP", "https://apps.bea.gov/rss/rss.xml"),
    ("Bureau of Labor Statistics", "Labor & Employment", "https://www.bls.gov/feed/empsit.rss"),
    ("Bureau of Labor Statistics", "Inflation & Prices", "https://www.bls.gov/feed/cpi.rss"),
]
OFFICIAL_HOSTS = {"www.federalreserve.gov", "www.bea.gov", "www.bls.gov"}

# Limit the extra search to the year-end financing review, including both UTC dates.
AI_FINANCING_START = date(2026, 12, 24)
AI_FINANCING_END = date(2027, 1, 8)
AI_FINANCING_CATEGORY = "AI infrastructure financing"


def source_in_scope(fetch_key, as_of):
    """Retain retired feed records in the ledger without reporting them as live failures."""
    return (fetch_key != "google_news:ai_infrastructure_financing"
            or AI_FINANCING_START.isoformat() <= str(as_of)[:10] <= AI_FINANCING_END.isoformat())


# Scope the searches to recent releases and market coverage. A broad query
# like "unemployment" frequently returns local benefits or payment notices.
MACRO_TOPICS = {
    "Federal Reserve & Liquidity": '"FOMC" OR "Fed policy" OR "Fed rates" OR "bank reserves" OR "ON RRP"',
    "Inflation & Prices": '"U.S. CPI" OR "core PCE" OR "U.S. consumer prices" OR "U.S. inflation" OR "PCE inflation"',
    "Labor & Employment": '"U.S. unemployment" OR "nonfarm payrolls" OR "initial jobless claims" OR "U.S. jobless claims"',
    "Credit & Rates": '"Treasury yields" OR "credit spreads" OR "high yield spreads" OR "SOFR"',
    "Geopolitics & Oil": '"crude oil" OR "OPEC" OR "Brent crude" OR "U.S. tariffs"',
    AI_FINANCING_CATEGORY: (
        '"data center financing" OR "data center debt" OR "Raylan Finance" '
        'OR ("TeraWulf" ("notes" OR "financing"))'
    ),
}
NEWS_RSS_QUERIES = [
    (category, "https://news.google.com/rss/search?q="
     + quote_plus(f"({query}) when:{NEWS_WINDOW.days}d") + "&hl=en-US&gl=US&ceid=US:en")
    for category, query in MACRO_TOPICS.items()
]

# Sector Bellwethers Mapping
SECTOR_BELLWETHERS = {
    "MU": {"name": "Micron Technology", "sector": "Technology / Semiconductors", "etf": "XLK / SOXX"},
    "NVDA": {"name": "NVIDIA", "sector": "Technology / AI Hardware", "etf": "XLK / SOXX"},
    "AAPL": {"name": "Apple", "sector": "Technology / Consumer Hardware", "etf": "XLK"},
    "JPM": {"name": "JPMorgan Chase", "sector": "Financials / Banking System", "etf": "XLF"},
    "XOM": {"name": "ExxonMobil", "sector": "Energy / Oil & Gas", "etf": "XLE"},
    "TSLA": {"name": "Tesla", "sector": "Consumer Discretionary / EV", "etf": "XLY"},
    "CAT": {"name": "Caterpillar", "sector": "Industrials / Global Equipment", "etf": "XLI"},
    "UNH": {"name": "UnitedHealth Group", "sector": "Healthcare / Managed Care", "etf": "XLV"}
}

# Keyword rules for non-directional topic context.
HAWKISH_KEYWORDS = ["rate hike", "hikes", "tightening", "hotter", "higher inflation", "hawkish", "sticky inflation", "surge"]
DOVISH_KEYWORDS = ["rate cut", "cuts", "easing", "cooling", "lower inflation", "dovish", "slowdown", "softening"]
STRESS_KEYWORDS = ["default", "crisis", "panic", "stress", "turmoil", "sell-off", "collapse", "downgrade", "liquidity squeeze"]
CORPORATE_FUNDAMENTALS_KEYWORDS = ["capex cut", "guidance cut", "demand slump", "warning", "inventory glut", "margin squeeze", "revenue miss", "layoffs"]


def _now():
    return datetime.now(timezone.utc)


def _timestamp(value, *, legacy_retrieval=False):
    """Read ISO (Yahoo, BLS) and RFC 2822 (RSS) times. Never guess publication time."""
    if not isinstance(value, str):
        return None
    try:
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            parsed = parsedate_to_datetime(value)
        if parsed.tzinfo is None:
            # The previous UTC GitHub runner stored naive retrieval times.
            if not legacy_retrieval:
                return None
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (ValueError, TypeError, OverflowError):
        return None


def _article_host(link):
    """Only expose ordinary public HTTPS article links. Never fetch a story URL."""
    if not isinstance(link, str) or re.search(r"[\s\\\x00-\x1f\x7f]", link):
        return None
    try:
        parsed = urlsplit(link)
        if parsed.scheme != "https" or parsed.username is not None or parsed.port not in (443, None):
            return None
        host = parsed.hostname or ""
    except ValueError:
        return None
    if (not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,}", host)
            or host.endswith((".local", ".localhost", ".internal", ".lan"))):
        return None
    return host


def _plain(value):
    if not isinstance(value, str):
        return ""
    return " ".join(re.sub(r"<[^>]+>", " ", html.unescape(value)).split())


def _unique_articles(items):
    """Match syndicated headlines and links with different tracking parameters."""
    titles, links = set(), set()
    for item in items:
        title = re.sub(r"^\[[A-Z.]+ - [^\]]+\]\s*", "", item["title"])
        title = title.removesuffix(" - " + item["source"])
        title_key = re.sub(r"\W+", "", title.casefold())
        url = urlsplit(item["link"])
        params = sorted((k, v) for k, v in parse_qsl(url.query)
                        if not k.lower().startswith("utm_") and k.lower() not in {"gclid", "fbclid", ".tsrc"})
        link_key = (url.hostname, url.path.rstrip("/"), tuple(params))
        if not title_key or title_key in titles or link_key in links:
            continue
        titles.add(title_key)
        links.add(link_key)
        yield item


def select_recent_news(items, limit, as_of: Optional[datetime] = None):
    """Choose a diverse, point-in-time reading list independently of CSV insertion order."""
    if limit <= 0:
        return []
    cutoff = _now()
    if as_of is not None:
        cutoff = min(cutoff, as_of)
    candidates = []
    for item in items:
        published = _timestamp(item.get("published_at"))
        retrieved = _timestamp(item.get("retrieved_at"), legacy_retrieval=True)
        if not published or not retrieved or not cutoff - NEWS_WINDOW <= published <= retrieved <= cutoff:
            continue
        host = _article_host(item.get("link"))
        source = _plain(item.get("source")) or "News"
        title = _plain(item.get("title")).removesuffix(" - " + source)
        if not title or not host:
            continue
        category = _plain(item.get("category")) or "General Macro"
        if category == AI_FINANCING_CATEGORY and not AI_FINANCING_START <= cutoff.date() <= AI_FINANCING_END:
            continue
        priority = 0 if host in OFFICIAL_HOSTS else 1
        if category.startswith("Sector Bellwether:"):
            priority = 2
        candidates.append((priority, published, {
            **item, "title": title, "summary": _plain(item.get("summary")),
            "source": source, "category": category, "impact_score": None, "sentiment": None,
            "interpretation_status": "uninterpreted",
            "published_at": published.isoformat().replace("+00:00", "Z"),
            "retrieved_at": retrieved.isoformat().replace("+00:00", "Z"),
        }))

    # Keep direct releases ahead of syndicated copies. Rotate macro topics
    # so one busy feed cannot monopolize the first page of headlines.
    candidates.sort(key=lambda row: (row[0], -row[1].timestamp()))
    articles = _unique_articles(item for _, _, item in candidates)
    by_topic = Counter()
    releases, coverage, companies = [], [], {}
    for article in articles:
        category = article["category"]
        if category.startswith("Sector Bellwether:"):
            companies.setdefault(category, article)
        elif _article_host(article["link"]) in OFFICIAL_HOSTS:
            releases.append(article)
        else:
            coverage.append((by_topic[category], article))
            by_topic[category] += 1
    coverage.sort(key=lambda row: row[0])
    macro = releases + [article for _, article in coverage]
    # Reserve a fifth of the list for companies when available. Fill gaps
    # with the other group, subject to a single item per bellwether.
    macro_count = max(len(releases), limit - min(limit // 5, len(companies)))
    return (macro[:macro_count] + list(companies.values()))[:limit]


class MacroNewsAnalyzer:
    def __init__(self, storage: Optional[MacroStorage] = None):
        self.storage = storage or MacroStorage()
        self.user_agent = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) MacroNewsFetcher/1.0"
        self.last_fetch_outcomes: List[Dict[str, Any]] = []

    @staticmethod
    def _source_fetch_key(prefix: str, label: str) -> str:
        normalized = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")
        return f"{prefix}:{normalized}"

    def _tag_topics(self, title: str, summary: str) -> List[str]:
        """Return non-directional topic tags found in a news item's text."""
        text = f"{title or ''} {summary or ''}".lower()
        tags = set()

        if any(keyword in text for keyword in HAWKISH_KEYWORDS + DOVISH_KEYWORDS):
            tags.add("monetary_policy")
        if any(keyword in text for keyword in STRESS_KEYWORDS):
            tags.add("stress")
        if any(keyword in text for keyword in CORPORATE_FUNDAMENTALS_KEYWORDS):
            tags.add("corporate_fundamentals")

        return sorted(tags)

    def _build_context(self, title: str, summary: str) -> Dict[str, Any]:
        """Build topic context without assigning a market direction or impact score."""
        return {
            "topic_tags": self._tag_topics(title, summary),
            "interpretation_status": "uninterpreted",
            "impact_score": None,
            "sentiment": None,
        }

    def _feed_rows(self, url, category, source):
        """Both the Fed and BEA use RSS. BLS supplies Atom entries."""
        req = urllib.request.Request(url, headers={"User-Agent": self.user_agent})
        deadline = monotonic() + FEED_DEADLINE
        data = bytearray()
        with urllib.request.urlopen(req, timeout=SOCKET_TIMEOUT) as resp:
            # A socket timeout alone does not stop a trickle of small reads.
            # read1 returns after at most one buffered network read.
            while True:
                chunk = resp.read1(65536)
                if monotonic() >= deadline:
                    raise TimeoutError("News feed exceeded the request timeout")
                if not chunk:
                    break
                data.extend(chunk)
                if len(data) > MAX_FEED_BYTES:
                    raise ValueError("RSS payload exceeds the 2 MB limit")
        root = ET.fromstring(data)
        for item in root.findall("channel/item"):
            yield {
                "title": item.findtext("title"),
                "summary": item.findtext("description"),
                "source": item.findtext("source") if source == "Google News" else source,
                "category": category,
                "published_at": item.findtext("pubDate"),
                "link": item.findtext("link"),
            }
        atom = "{http://www.w3.org/2005/Atom}"
        for item in root.findall(atom + "entry"):
            link = item.find(atom + "link")
            yield {
                "title": item.findtext(atom + "title"),
                "summary": item.findtext(atom + "content"),
                "source": source,
                "category": category,
                "published_at": item.findtext(atom + "published"),
                "link": link.get("href") if link is not None else None,
            }

    def _collect(self, feed):
        """Isolate failures by source and skip bad rows before applying the feed limit."""
        source, category, url, key, ticker = feed
        events = []
        error = ""
        try:
            byline = f"{source} ({ticker})" if ticker else source
            rows = list(self._feed_rows(url, category, byline))
            retrieved = _now()
            retrieved_at = retrieved.isoformat().replace("+00:00", "Z")
            valid = 0
            for row in rows:
                published = _timestamp(row["published_at"])
                title = _plain(row["title"])
                host = _article_host(row["link"])
                if not title or not host or not published or published > retrieved:
                    continue
                if key.startswith("official_news:") and host not in OFFICIAL_HOSTS:
                    continue
                valid += 1
                if retrieved - published > NEWS_WINDOW:
                    continue
                summary = shorten(_plain(row["summary"]), width=200, placeholder="…") or title
                if ticker:
                    # Yahoo symbol feeds also return general market stories.
                    company = SECTOR_BELLWETHERS[ticker]["name"]
                    name = re.escape(company.split()[0])
                    text = f"{title} {summary}"
                    if not (re.search(rf"\b{name}\b", text, re.I) or re.search(rf"\b{ticker}\b", text)):
                        continue
                    title = f"[{ticker} - {company}] {title}"
                events.append({
                    **row,
                    "date": retrieved_at[:10],
                    "title": title,
                    "summary": summary,
                    "source": _plain(row["source"]) or source,
                    "published_at": published.isoformat().replace("+00:00", "Z"),
                    "retrieved_at": retrieved_at,
                    **self._build_context(title, summary),
                })
            if not valid:
                raise ValueError("Empty feed or missing usable article links, titles or publication times")
            # A monthly release feed can be healthy with no new records this week.
            # Google ranks matches within the time window. Preserve that
            # ranking here, then sort across categories by publication.
            if source != "Google News":
                events.sort(key=lambda item: item["published_at"], reverse=True)
            limit = COMPANY_FEED_LIMIT if ticker else MACRO_FEED_LIMIT
            events = list(_unique_articles(events))[:limit]
        except Exception as exc:
            events = []
            error = str(exc) or type(exc).__name__
            logging.error("News fetch failed for %s: %s", key, error)
        return events, {
            "source": source, "fetch_key": key, "record_count": len(events), "message": error,
        }

    def _official_feeds(self):
        for source, category, url in OFFICIAL_FEEDS:
            yield source, category, url, self._source_fetch_key("official_news", category), None

    def _google_feeds(self):
        # Evaluate once per batch, including in a long-running scheduler.
        today = _now().date()
        for category, url in NEWS_RSS_QUERIES:
            key = self._source_fetch_key("google_news", category)
            if not source_in_scope(key, today):
                continue
            yield "Google News", category, url, key, None

    def _company_feeds(self):
        for ticker, meta in SECTOR_BELLWETHERS.items():
            category = f"Sector Bellwether: {ticker} ({meta['sector']})"
            url = f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={ticker}&region=US&lang=en-US"
            yield "Yahoo Finance", category, url, self._source_fetch_key("bellwether", ticker), ticker

    def _fetch_batch(self, feeds):
        # map preserves configured order for health records and duplicate
        # priority. Only this calling thread updates state or writes storage.
        articles, outcomes = [], []
        feeds = list(feeds)
        # Several topic searches share a provider. Limit bursts against it
        # without serializing other providers or retrying a rate limit.
        hosts = {urlsplit(feed[2]).hostname for feed in feeds}
        slots = {host: BoundedSemaphore(2) for host in hosts}

        def request_feed(feed):
            with slots[urlsplit(feed[2]).hostname]:
                return self._collect(feed)

        with ThreadPoolExecutor(max_workers=FEED_WORKERS) as pool:
            for items, outcome in pool.map(request_feed, feeds):
                articles.extend(items)
                outcomes.append(outcome)
        self.last_fetch_outcomes = outcomes
        return articles

    def fetch_official_news(self) -> List[Dict[str, Any]]:
        return self._fetch_batch(self._official_feeds())

    def fetch_google_news(self) -> List[Dict[str, Any]]:
        return self._fetch_batch(self._google_feeds())

    def fetch_bellwether_sector_news(self) -> List[Dict[str, Any]]:
        return self._fetch_batch(self._company_feeds())

    def fetch_and_store_news(self) -> int:
        feeds = [*self._official_feeds(), *self._google_feeds(), *self._company_feeds()]
        combined = list(_unique_articles(self._fetch_batch(feeds)))
        count = self.storage.save_news_events(combined)
        logging.info("Fetched %s unique news events. Saved %s new entries.", len(combined), count)
        return count

    def get_major_event_summary(self, limit: int = 12, *, as_of_day=None) -> List[Dict[str, Any]]:
        cutoff = None
        if as_of_day is not None:
            try:
                day = date.fromisoformat(str(as_of_day)[:10])
            except ValueError:
                logging.warning("Skipping news because the analysis date is invalid")
                return []
            cutoff = datetime.combine(day, time.max, tzinfo=timezone.utc)

        # Read past the last batch of ticker entries before ranking the news.
        # Allow at least four daily runs plus one rerun within the lookback.
        batch_size = (MACRO_FEED_LIMIT * (len(OFFICIAL_FEEDS) + len(NEWS_RSS_QUERIES))
                      + COMPANY_FEED_LIMIT * len(SECTOR_BELLWETHERS))
        records = self.storage.get_recent_news(limit=max(limit, (NEWS_WINDOW.days + 1) * batch_size))
        return select_recent_news(records, limit, as_of=cutoff)

"""StockAnalysis.com News Scraper - Fetches latest stock news from StockAnalysis.

Data flow:
  Stock ticker → HTTP request → StockAnalysis HTML → BeautifulSoup parsing → News list
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone

import requests
from bs4 import BeautifulSoup

# StockAnalysis prints absolute timestamps in US market time, e.g. "EDT"/"EST"
timezone_offsets = {"EST": -5, "EDT": -4}


@dataclass
class NewsItem:
    """Single news item from a scraper."""

    timestamp: datetime  # timezone-aware, UTC
    headline: str
    source: str
    url: str
    ticker: str


class StockAnalysisScraper:
    """Scrape latest news for stocks from StockAnalysis.com."""

    def __init__(self, timeout: int = 10):
        """Initialize StockAnalysis scraper.

        Args:
            timeout: HTTP request timeout in seconds.
        """
        self.timeout = timeout
        self.base_url = "https://stockanalysis.com"
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        }

    def fetch_news(
        self, ticker: str, max_news: int = 10, asset_type: str = "stocks"
    ) -> list[NewsItem]:
        """Fetch latest news for a ticker.

        Args:
            ticker: Ticker symbol (e.g., "AAPL" for stocks, "INQQ" for ETFs).
            max_news: Maximum number of news items to return.
            asset_type: Asset type - "stocks" or "etf" (default: "stocks").

        Returns:
            List of NewsItem objects sorted by timestamp (newest first).
            Timestamps are timezone-aware and expressed in UTC.

        Raises:
            requests.RequestException: If HTTP request fails.
            ValueError: If ticker or asset_type is invalid.
        """
        if not ticker or not ticker.strip():
            raise ValueError("Ticker cannot be empty")

        if asset_type not in ["stocks", "etf"]:
            raise ValueError(
                f"Invalid asset_type: {asset_type}. Must be 'stocks' or 'etf'."
            )

        ticker = ticker.strip().lower()  # StockAnalysis uses lowercase URLs

        url = f"{self.base_url}/{asset_type}/{ticker}/"
        response = requests.get(url, headers=self.headers, timeout=self.timeout)
        response.raise_for_status()

        soup = BeautifulSoup(response.content, "html.parser")

        news_items = []

        # Each news item is a container holding an <h3> headline and a
        # "text-faded" div whose title attribute carries the exact publish time.
        # The same class is used elsewhere on the page, so items are identified
        # by the headline next to them, not by the news section heading.
        for time_div in soup.find_all("div", class_=lambda c: c and "text-faded" in c):
            item = time_div.parent
            if item is None:
                continue

            heading = item.find("h3")
            if heading is None:
                continue

            headline = heading.get_text(strip=True)
            if not headline:
                continue

            # The title attribute holds the exact time; the visible text only
            # a relative one ("7 hours ago - TipRanks"), used as a fallback.
            time_text = time_div.get_text(strip=True)
            timestamp = self._parse_absolute_time(
                time_div.get("title", "")
            ) or self._parse_relative_time(time_text)
            if timestamp is None:
                continue

            news_items.append(
                NewsItem(
                    timestamp=timestamp,
                    headline=headline,
                    source=self._parse_source(time_text),
                    url=self._parse_article_url(heading, url),
                    ticker=ticker.upper(),
                )
            )

        news_items.sort(key=lambda item: item.timestamp, reverse=True)

        return news_items[:max_news]

    def _parse_article_url(self, heading, fallback_url: str) -> str:
        """Extract the external article link from a headline element.

        Args:
            heading: BeautifulSoup <h3> tag holding the headline.
            fallback_url: URL to use when the headline is not a link
                (video items on ETF pages have no article link).

        Returns:
            Absolute article URL.
        """
        link = heading.find("a")
        if link is None:
            return fallback_url

        href = link.get("href", "")
        if href.startswith("http"):
            return href
        if href.startswith("/"):
            return f"{self.base_url}{href}"

        return fallback_url

    def _parse_source(self, time_text: str) -> str:
        """Extract the publisher name from the timestamp line.

        Args:
            time_text: Text like "7 hours ago - TipRanks".

        Returns:
            Publisher name, or "StockAnalysis" when absent.
        """
        if " - " not in time_text:
            return "StockAnalysis"

        return time_text.split(" - ", 1)[1].strip() or "StockAnalysis"

    def _parse_absolute_time(self, time_title: str) -> datetime | None:
        """Parse the exact publish time from a news item's title attribute.

        Two formats are used by StockAnalysis:
        "2026-08-14T13:54:56.000Z" and "Aug 13, 2026, 6:00 PM EDT".

        Args:
            time_title: Value of the title attribute.

        Returns:
            Timezone-aware datetime in UTC, or None if the format is unknown.
        """
        time_title = time_title.strip()

        try:
            return datetime.fromisoformat(time_title.replace("Z", "+00:00")).astimezone(
                UTC
            )
        except ValueError:
            pass

        match = re.fullmatch(r"(.+?)\s+([A-Z]{2,4})", time_title)
        if not match or match.group(2) not in timezone_offsets:
            return None

        try:
            naive = datetime.strptime(match.group(1), "%b %d, %Y, %I:%M %p")
        except ValueError:
            return None

        offset = timezone(timedelta(hours=timezone_offsets[match.group(2)]))

        return naive.replace(tzinfo=offset).astimezone(UTC)

    def _parse_relative_time(self, time_text: str) -> datetime | None:
        """Parse relative time string like '1 hour ago' or '3 minutes ago'.

        Args:
            time_text: Text like "1 hour ago - TipRanks" or "3 minutes ago - Invezz".

        Returns:
            Timezone-aware datetime in UTC, or None if no relative time is found.
        """
        time_part = time_text.split(" - ")[0].strip()

        pattern = r"(\d+)\s*(second|minute|hour|day|week|month|year)s?\s*ago"
        match = re.search(pattern, time_part, re.IGNORECASE)

        if not match:
            return None

        amount = int(match.group(1))
        unit = match.group(2).lower()
        # Months and years are approximated; they only matter for stale news
        deltas = {
            "second": timedelta(seconds=amount),
            "minute": timedelta(minutes=amount),
            "hour": timedelta(hours=amount),
            "day": timedelta(days=amount),
            "week": timedelta(weeks=amount),
            "month": timedelta(days=amount * 30),
            "year": timedelta(days=amount * 365),
        }

        return datetime.now(UTC) - deltas[unit]

    def fetch_multiple_tickers(
        self,
        tickers: list[str] | dict[str, list[str]],
        max_news_per_ticker: int = 10,
    ) -> dict[str, list[NewsItem]]:
        """Fetch news for multiple tickers.

        Args:
            tickers: Either a list of tickers (defaults to "stocks") or a dict
                    mapping asset_type to list of tickers (e.g., {"stocks": ["AAPL"], "etf": ["INQQ"]}).
            max_news_per_ticker: Maximum news items per ticker.

        Returns:
            Dictionary mapping ticker to list of NewsItem objects.
        """
        results = {}

        # If list provided, assume all are stocks for backward compatibility
        if isinstance(tickers, list):
            tickers_dict = {"stocks": tickers}
        else:
            tickers_dict = tickers

        for asset_type, ticker_list in tickers_dict.items():
            for ticker in ticker_list:
                try:
                    news = self.fetch_news(
                        ticker, max_news=max_news_per_ticker, asset_type=asset_type
                    )
                    results[ticker.upper()] = news
                except Exception:
                    results[ticker.upper()] = []

        return results


if __name__ == "__main__":
    """Example usage of StockAnalysisScraper."""
    scraper = StockAnalysisScraper()

    print("Fetching news for MSFT (stock) from StockAnalysis...")
    stock_news = scraper.fetch_news("MSFT", max_news=3, asset_type="stocks")

    for item in stock_news:
        print(f"\n[{item.timestamp}] {item.source}")
        print(f"{item.headline}")
        print(f"{item.url}")

    print(f"\n\nFetched {len(stock_news)} news items for MSFT")

    print("\n\n" + "=" * 60)
    print("Fetching news for INQQ (ETF) from StockAnalysis...")
    etf_news = scraper.fetch_news("INQQ", max_news=3, asset_type="etf")

    for item in etf_news:
        print(f"\n[{item.timestamp}] {item.source}")
        print(f"{item.headline}")
        print(f"{item.url}")

    print(f"\n\nFetched {len(etf_news)} news items for INQQ")

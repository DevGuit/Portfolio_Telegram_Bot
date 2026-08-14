"""Tests for StockAnalysisScraper class."""

from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import pytest

from resources import StockAnalysisScraper, NewsItem


@pytest.fixture
def scraper():
    """Create StockAnalysisScraper instance."""
    return StockAnalysisScraper(timeout=5)


@pytest.fixture
def mock_html():
    """Mock StockAnalysis HTML, mirroring the live page structure.

    The first item carries an ISO timestamp, the second the US market
    format - both formats appear on real pages.
    """
    return """
    <html>
        <body>
            <div>
                <h2>News</h2>
                <div>
                    <div class="flex flex-col">
                        <h3 class="mb-2 mt-3 text-xl">
                            <a href="https://www.tipranks.com/news/microsoft-announces-new-ai-features">Microsoft announces new AI features</a>
                        </h3>
                        <div class="mt-1 text-sm text-faded sm:order-1 sm:mt-0" title="2026-08-14T13:54:56.000Z">1 hour ago - TipRanks</div>
                    </div>
                    <div class="flex flex-col">
                        <h3 class="mb-2 mt-3 text-xl">
                            <a href="https://www.invezz.com/news/tech-stock-rallies">Tech stock rallies</a>
                        </h3>
                        <div class="mt-1 text-sm text-faded sm:order-1 sm:mt-0" title="Aug 13, 2026, 6:00 PM EDT">2 hours ago - Invezz</div>
                    </div>
                </div>
            </div>
        </body>
    </html>
    """


def test_scraper_initialization(scraper):
    """Test StockAnalysisScraper initializes correctly."""
    assert scraper.timeout == 5
    assert scraper.base_url == "https://stockanalysis.com"
    assert "User-Agent" in scraper.headers


@patch("resources.stockanalysis_scraper.requests.get")
def test_fetch_news_success(mock_get, scraper, mock_html):
    """Test successful news fetching."""
    mock_response = MagicMock()
    mock_response.content = mock_html.encode()
    mock_response.raise_for_status = MagicMock()
    mock_get.return_value = mock_response

    news = scraper.fetch_news("MSFT", max_news=5)

    assert isinstance(news, list)
    assert len(news) == 2
    assert all(isinstance(item, NewsItem) for item in news)
    assert news[0].ticker == "MSFT"
    assert "Microsoft" in news[0].headline
    assert news[0].source == "TipRanks"  # Source taken from the timestamp line


@patch("resources.stockanalysis_scraper.requests.get")
def test_fetch_news_parses_iso_timestamp(mock_get, scraper, mock_html):
    """Test the ISO title attribute is parsed as an exact UTC time."""
    mock_response = MagicMock()
    mock_response.content = mock_html.encode()
    mock_response.raise_for_status = MagicMock()
    mock_get.return_value = mock_response

    news = scraper.fetch_news("MSFT")

    assert news[0].timestamp == datetime(2026, 8, 14, 13, 54, 56, tzinfo=UTC)


@patch("resources.stockanalysis_scraper.requests.get")
def test_fetch_news_parses_us_market_timestamp(mock_get, scraper, mock_html):
    """Test "Aug 13, 2026, 6:00 PM EDT" is converted to UTC."""
    mock_response = MagicMock()
    mock_response.content = mock_html.encode()
    mock_response.raise_for_status = MagicMock()
    mock_get.return_value = mock_response

    news = scraper.fetch_news("MSFT")

    # 6:00 PM EDT is 22:00 UTC
    assert news[1].timestamp == datetime(2026, 8, 13, 22, 0, tzinfo=UTC)


@patch("resources.stockanalysis_scraper.requests.get")
def test_fetch_news_sorted_newest_first(mock_get, scraper, mock_html):
    """Test news items are returned newest first."""
    mock_response = MagicMock()
    mock_response.content = mock_html.encode()
    mock_response.raise_for_status = MagicMock()
    mock_get.return_value = mock_response

    news = scraper.fetch_news("MSFT")

    assert news[0].timestamp > news[1].timestamp


@patch("resources.stockanalysis_scraper.requests.get")
def test_fetch_news_without_headline_link(mock_get, scraper):
    """Test video items (ETF pages) without a headline link are kept."""
    mock_html = """
    <html>
        <body>
            <div class="flex flex-col">
                <h3 class="mb-2 mt-3 text-xl">India: the "perfect" emerging market</h3>
                <div class="text-faded" title="Dec 20, 2024, 11:58 AM EST">1 year ago - CNBC Television</div>
                <a href="/etf/emqq/">EMQQ</a>
            </div>
        </body>
    </html>
    """
    mock_response = MagicMock()
    mock_response.content = mock_html.encode()
    mock_response.raise_for_status = MagicMock()
    mock_get.return_value = mock_response

    news = scraper.fetch_news("INQQ", asset_type="etf")

    assert len(news) == 1
    assert news[0].source == "CNBC Television"
    # Falls back to the ticker page, never to an unrelated ticker link
    assert news[0].url == "https://stockanalysis.com/etf/inqq/"


@patch("resources.stockanalysis_scraper.requests.get")
def test_fetch_news_falls_back_to_relative_time(mock_get, scraper):
    """Test items without a title attribute use the relative time text."""
    mock_html = """
    <html>
        <body>
            <div class="flex flex-col">
                <h3><a href="https://www.invezz.com/news/article">Tech stock rallies</a></h3>
                <div class="text-faded">2 hours ago - Invezz</div>
            </div>
        </body>
    </html>
    """
    mock_response = MagicMock()
    mock_response.content = mock_html.encode()
    mock_response.raise_for_status = MagicMock()
    mock_get.return_value = mock_response

    news = scraper.fetch_news("MSFT")

    assert len(news) == 1
    elapsed = datetime.now(UTC) - news[0].timestamp
    assert 7000 < elapsed.total_seconds() < 7400


@patch("resources.stockanalysis_scraper.requests.get")
def test_fetch_news_ignores_non_news_faded_text(mock_get, scraper):
    """Test the price header, which shares the text-faded class, is skipped."""
    mock_html = """
    <html>
        <body>
            <div>
                <div class="text-faded">NASDAQ: MSFT · Real-Time Price · USD</div>
                <div class="max-w-[50%] text-faded">At close:Aug 14, 2026, 4:00 PM EDT</div>
            </div>
        </body>
    </html>
    """
    mock_response = MagicMock()
    mock_response.content = mock_html.encode()
    mock_response.raise_for_status = MagicMock()
    mock_get.return_value = mock_response

    assert scraper.fetch_news("MSFT") == []


@patch("resources.stockanalysis_scraper.requests.get")
def test_fetch_news_empty_ticker(mock_get, scraper):
    """Test fetching news with empty ticker raises error."""
    with pytest.raises(ValueError, match="Ticker cannot be empty"):
        scraper.fetch_news("")


@patch("resources.stockanalysis_scraper.requests.get")
def test_fetch_news_no_news_section(mock_get, scraper):
    """Test handling missing news section."""
    mock_response = MagicMock()
    mock_response.content = b"<html><body>No news section</body></html>"
    mock_response.raise_for_status = MagicMock()
    mock_get.return_value = mock_response

    news = scraper.fetch_news("MSFT")

    assert isinstance(news, list)
    assert len(news) == 0


@patch("resources.stockanalysis_scraper.requests.get")
def test_fetch_news_http_error(mock_get, scraper):
    """Test handling HTTP errors."""
    mock_get.side_effect = Exception("Network error")

    with pytest.raises(Exception, match="Network error"):
        scraper.fetch_news("MSFT")


@patch("resources.stockanalysis_scraper.requests.get")
def test_fetch_multiple_tickers(mock_get, scraper, mock_html):
    """Test fetching news for multiple tickers."""
    mock_response = MagicMock()
    mock_response.content = mock_html.encode()
    mock_response.raise_for_status = MagicMock()
    mock_get.return_value = mock_response

    results = scraper.fetch_multiple_tickers(["MSFT", "AAPL"], max_news_per_ticker=3)

    assert isinstance(results, dict)
    assert "MSFT" in results
    assert "AAPL" in results
    assert isinstance(results["MSFT"], list)
    assert isinstance(results["AAPL"], list)


@patch("resources.stockanalysis_scraper.requests.get")
def test_fetch_multiple_tickers_with_failure(mock_get, scraper):
    """Test fetching multiple tickers when one fails."""

    def side_effect(*args, **kwargs):
        if "msft" in str(args).lower():
            raise Exception("Error")
        mock_response = MagicMock()
        mock_response.content = b"<html><body></body></html>"
        mock_response.raise_for_status = MagicMock()
        return mock_response

    mock_get.side_effect = side_effect

    results = scraper.fetch_multiple_tickers(["MSFT", "AAPL"])

    assert results["MSFT"] == []
    assert isinstance(results["AAPL"], list)


@patch("resources.stockanalysis_scraper.requests.get")
def test_fetch_news_url_formatting(mock_get, scraper):
    """Test URL formatting for external news links."""
    mock_html = """
    <html>
        <body>
            <div>
                <h2>News</h2>
                <div>
                    <div class="flex">
                        <h3>
                            <a href="https://www.tipranks.com/news/article1">News from TipRanks</a>
                        </h3>
                        <div class="mt-1 text-sm text-faded">1 hour ago - TipRanks</div>
                    </div>
                    <div class="flex">
                        <h3>
                            <a href="https://www.invezz.com/news/article2">News from Invezz</a>
                        </h3>
                        <div class="mt-1 text-sm text-faded">2 hours ago - Invezz</div>
                    </div>
                </div>
            </div>
        </body>
    </html>
    """
    mock_response = MagicMock()
    mock_response.content = mock_html.encode()
    mock_response.raise_for_status = MagicMock()
    mock_get.return_value = mock_response

    news = scraper.fetch_news("MSFT")

    assert len(news) == 2
    assert news[0].url.startswith("https://")
    assert news[1].url.startswith("https://")
    assert "tipranks.com" in news[0].url or "invezz.com" in news[0].url
    assert "tipranks.com" in news[1].url or "invezz.com" in news[1].url


@patch("resources.stockanalysis_scraper.requests.get")
def test_fetch_news_lowercase_ticker(mock_get, scraper):
    """Test that ticker is converted to lowercase for URL."""
    mock_response = MagicMock()
    mock_response.content = b"<html><body></body></html>"
    mock_response.raise_for_status = MagicMock()
    mock_get.return_value = mock_response

    scraper.fetch_news("MSFT")

    mock_get.assert_called_once()
    call_args = mock_get.call_args[0][0]
    assert "/msft/" in call_args

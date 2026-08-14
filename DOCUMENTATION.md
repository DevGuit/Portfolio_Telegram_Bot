# Stock News Monitor - Technical Documentation

This document provides technical details for developers and AI agents working on this project.

## Architecture Overview

The Stock News Monitor is a Telegram bot that tracks stock and ETF news from **StockAnalysis**, classifies sentiment using FinBERT, and sends updates to users.

```
User Portfolio (Stocks + ETFs) → StockAnalysis Scraper → News Items
                                                              ↓
                                           FinBERT Classifier → Sentiment Analysis
                                                              ↓
User ← Telegram Bot ← Formatted Messages ← Filtered Relevant News ←──────────┘
  ↓
Portfolio Updates (add/remove stocks and ETFs via chat commands)
```

## Data Flow

### News Monitoring Flow
1. **Portfolio Loading**: `helpers.load_portfolio()` reads stock and ETF tickers from `json/portfolio.json` as dict: `{"stocks": [...], "etf": [...]}`
2. **Startup Validation**: `helpers.validate_portfolio_tickers()` validates all tickers against StockAnalysis
   - Checks each stock ticker against StockAnalysis stocks page
   - Checks each ETF ticker against StockAnalysis ETF page
   - Sends validation summary to Telegram with valid/invalid tickers
   - Logs validation results to console
3. **Cache Loading**: `helpers.load_news_cache()` loads previously sent headlines from `data/news_cache.json`
4. **News Fetching**: `StockAnalysisScraper` fetches news from StockAnalysis.com
   - Supports both stocks (`/stocks/{ticker}/`) and ETFs (`/etf/{ticker}/`)
   - Parses HTML with BeautifulSoup
   - Fetches news for all tickers in portfolio (both stocks and ETFs)
5. **Date Filtering**: Only news from today is processed (ignores older news)
6. **Within-Fetch Duplicate Detection**: Same headline appearing multiple times is deduplicated
7. **Sentiment Analysis**: `SentimentClassifier` (FinBERT) classifies each headline as positive/negative/neutral
8. **Relevance Filtering**: Only relevant news (positive/negative with confidence ≥ 50%) is kept
9. **Cross-Time Duplicate Filtering**: `helpers.filter_new_news()` removes headlines that were already sent
10. **Delivery**: Formatted messages sent via Telegram bot to user's chat
11. **Cache Update**: `helpers.save_news_cache()` saves new headlines to prevent future duplicates

### Telegram Bot Flow
1. **User Commands**: `/addstock TICKER`, `/addetf TICKER`, `/remove TICKER`, `/list`, `/help`, `/status`
2. **Portfolio Updates**: Commands modify `json/portfolio.json` in real-time, updating the dict structure with separate stocks and ETF lists
3. **Periodic Updates**: Background task fetches news every N seconds (configurable, default: 30s)
4. **On-Demand Updates**: `/status` command triggers immediate news fetch independent of periodic checks
5. **Message Formatting**: News grouped by ticker, with sentiment emoji and confidence scores

## Module Breakdown

### main.py
- **Purpose**: Entry point - starts Telegram bot with periodic news monitoring
- **Responsibilities**: Orchestration only - no business logic
- **Pattern**: `from helpers import *` for clean access to helper functions
- **Async**: Uses `asyncio` to run bot polling and periodic news fetching concurrently

### helpers.py
- **Purpose**: Bridge between main.py and resources/ classes
- **Key Functions**:
  - `load_paths()`: Loads file paths from `json/paths.json` (ONLY place that hardcodes a path)
  - `setup_logging()`: Configures application logging
  - `load_portfolio()` / `save_portfolio()`: Manage stock and ETF ticker dict: `{"stocks": [...], "etf": [...]}`
  - `load_telegram_config()`: Load bot token and chat ID from environment variables and config file
  - `validate_portfolio_tickers(portfolio)`: Validate all tickers in portfolio at startup
    - Checks each stock against StockAnalysis stocks page
    - Checks each ETF against StockAnalysis ETF page
    - Returns dict with valid/invalid lists for both asset types
  - `fetch_and_classify_news(tickers, max_news_per_ticker, relevance_threshold, classifier)`: Orchestrates news scraping + sentiment analysis + date filtering (today only)
    - Accepts dict format: `{"stocks": [...], "etf": [...]}` or list (assumes stocks)
    - Fetches from StockAnalysis.com for all tickers (both stocks and ETFs)
    - Deduplicates headlines appearing multiple times
    - Filters news to today only (timezone-aware)
    - Classifies sentiment and filters by relevance
    - **Optional `classifier` parameter**: Pass pre-loaded SentimentClassifier to avoid reloading model (~500MB)
  - `setup_bot()`: Initialize Telegram bot with callbacks
  - `load_news_cache()`: Load previously sent headlines from cache
  - `save_news_cache()`: Save sent headlines to cache
  - `filter_new_news()`: Filter out news that was already sent
  - `get_user_timezone()`: Get user's timezone from environment variable
- **Pattern**: Functions instantiate classes from `resources/` inside function body
- **Exports**: Defines `__all__` for clean wildcard import in main.py

### resources/stockanalysis_scraper.py
- **Purpose**: Fetch latest stock and ETF news from StockAnalysis.com
- **Class**: `StockAnalysisScraper`
  - `__init__(timeout)`: Initialize with HTTP timeout
  - `fetch_news(ticker, max_news, asset_type)`: Scrape news for single ticker
    - `asset_type`: "stocks" or "etf" (default: "stocks")
  - `fetch_multiple_tickers(tickers, max_news_per_ticker)`: Batch scraping
    - Accepts dict: `{"stocks": [...], "etf": [...]}` or list (assumes stocks)
  - `_parse_article_url(heading, fallback_url)`: Resolve the external article link
  - `_parse_source(time_text)`: Publisher name from the timestamp line
  - `_parse_absolute_time(time_title)`: Exact publish time from the `title` attribute
  - `_parse_relative_time(time_text)`: Fallback for relative timestamps ("1 hour ago")
- **Data Class**: `NewsItem` - timestamp, headline, source, url, ticker
- **URL Patterns**:
  - Stocks: `https://stockanalysis.com/stocks/{ticker}/` (lowercase ticker)
  - ETFs: `https://stockanalysis.com/etf/{ticker}/` (lowercase ticker)
- **HTML Parsing** (rewritten 2026-08-14, see Gotchas):
  - Each news item is a container with an `<h3>` headline and a `div.text-faded`
    timestamp; the scraper iterates those divs and keeps the ones next to an `<h3>`
  - The `div.text-faded` class is also used by the price header, so items without a
    headline are skipped
  - The article link is the `<a>` inside the `<h3>`. Video items (common on ETF pages)
    have no link, and fall back to the ticker page URL — other links inside the
    container are unrelated ticker links (`/stocks/cat/`) and must not be used
  - The news section heading is NOT used as an anchor (it was unreliable)
- **Timestamp Extraction**:
  - Primary: the `title` attribute of `div.text-faded`, in one of two formats -
    `2026-08-14T13:54:56.000Z` (ISO/UTC) or `Aug 13, 2026, 6:00 PM EDT` (US market
    time; offsets in the module-level `timezone_offsets` map)
  - Fallback: the visible relative text ("7 hours ago - TipRanks"), supporting
    seconds through years
  - Items whose time cannot be parsed are dropped, never defaulted to "now"
  - **All `NewsItem.timestamp` values are timezone-aware, in UTC**, so
    `astimezone(user_tz)` in `helpers.py` is correct regardless of host timezone
    (the container runs UTC, the Pi runs CEST)
- **Source Attribution**: Publisher name taken from the timestamp line after " - "
  (e.g. "TipRanks", "Schwab Network", "CNBC Television"); works for link-less items
  and preserves the publisher's casing
- **Ordering**: Results are sorted newest-first before `max_news` is applied
- **Dependencies**: `requests` for HTTP, `beautifulsoup4` for HTML parsing, `re` for timestamp parsing
- **Runnable**: Contains `if __name__ == "__main__":` example with both stocks and ETFs

### resources/sentiment_classifier.py
- **Purpose**: Financial sentiment analysis using FinBERT
- **Class**: `SentimentClassifier`
  - `__init__(model_cache_dir)`: Load FinBERT model (ProsusAI/finbert)
  - `classify(text)`: Classify single headline → SentimentResult
  - `classify_batch(texts)`: Batch classification
  - `is_relevant(text, threshold)`: Filter neutral/low-confidence news
- **Data Class**: `SentimentResult` - label, score, label_scores dict
- **Model**: Pre-trained FinBERT (ProsusAI/finbert) from HuggingFace
- **Device**: Auto-detects CUDA GPU if available, falls back to CPU
- **Dependencies**: `torch`, `transformers` (HuggingFace)
- **Runnable**: Contains `if __name__ == "__main__":` example

### resources/telegram_bot.py
- **Purpose**: Handle user interactions and deliver news updates
- **Class**: `StockNewsBot`
  - `__init__(bot_token, portfolio_path, callbacks, model_cache_dir)`: Initialize with token, path, and model cache
    - **Performance optimization**: Loads FinBERT model once in `__init__` and reuses it for all news updates
    - Previous behavior: Reloaded ~500MB model on every `/news` command and automatic poll
  - `classifier`: Pre-loaded SentimentClassifier instance (shared across all news updates)
  - Command handlers: `/start`, `/help`, `/list`, `/addstock`, `/addetf`, `/remove`, `/remove_all`, `/status`, `/news`, `/run`, `/stop`
  - `send_news_update(chat_id, news_items)`: Format and send news messages
  - `run_polling()`: Start bot in polling mode
  - `_add_ticker(update, ticker, asset_type, asset_label)`: Shared helper for adding stocks/ETFs with validation
  - `_load_portfolio()` / `_save_portfolio()`: Load/save dict format: `{"stocks": [...], "etf": [...]}`
  - `_validate_ticker(ticker, asset_type)`: Validate ticker against StockAnalysis by asset type
  - `polling_enabled`: Boolean flag to control automatic news fetching
- **Commands**:
  - `/addstock TICKER` - Add stock to portfolio (validates ticker via StockAnalysis stocks page)
  - `/addetf TICKER` - Add ETF to portfolio (validates ticker via StockAnalysis ETF page)
  - `/remove TICKER` - Remove stock or ETF from portfolio (auto-detects which category)
  - `/remove_all` - Remove all tickers from portfolio
  - `/remove_invalid` - Remove all invalid tickers (validates and removes automatically)
  - `/list` - View current portfolio (shows stocks and ETFs separately with validation)
  - `/status` - Show portfolio status with StockAnalysis links
  - `/news` - Fetch latest news manually (on-demand, independent of automatic polling)
  - `/run` - Start automatic news polling (every 30 seconds)
  - `/stop` - Stop automatic news polling
  - `/help` - Show help message
- **Ticker Validation**: Before adding, validates ticker against correct StockAnalysis page (stocks vs ETF)
- **Portfolio Format**: `{"stocks": ["AAPL", ...], "etf": ["INQQ", ...]}` - backward compatible with old "etfs" key
- **Message Format**: Grouped by ticker, sentiment emoji, confidence %, source, timestamp
- **Dependencies**: `python-telegram-bot` (async version)
- **Runnable**: Contains `if __name__ == "__main__":` example

### json/portfolio.json
- **Purpose**: User's stock and ETF watchlist
- **Format**: Dict with separate lists for stocks and ETFs
- **Fields**:
  - `stocks`: List of stock ticker symbols (e.g., ["AAPL", "MSFT", "GOOGL"])
  - `etf`: List of ETF ticker symbols (e.g., ["INQQ", "SGLD", "QDV5"])
  - Nothing else: `save_portfolio()` writes exactly these two keys. A `last_check`
    field was documented but never written or read by any code; it no longer appears
    here or in the tests.
- **Modified by**: Telegram bot commands (`/addstock`, `/addetf`, `/remove`)
- **Backward Compatibility**: Supports old "etfs" key (mapped to "etf" on load)
- **Note**: Check interval configuration moved to `telegram_config.json`

### json/telegram_config.json
- **Purpose**: Telegram bot settings (credentials now in .env)
- **Fields**:
  - `polling_interval_seconds`: How often to poll Telegram API (default: 2s)
  - `news_check_interval_seconds`: How often to fetch news (default: 30s)
- **Security**: Bot token and chat ID moved to `.env` file for better security

### .env
- **Purpose**: Sensitive credentials (gitignored)
- **Fields**:
  - `TELEGRAM_BOT_TOKEN`: Telegram Bot API token (from @BotFather)
  - `TELEGRAM_CHAT_ID`: Your Telegram chat ID (where messages are sent)
- **Security**: **NEVER commit this file to git** - added to .gitignore
- **Setup**: Copy from `.env.example` and fill in your credentials

### json/paths.json
- **Purpose**: Central configuration for all file paths
- **Keys**:
  - `portfolio`: Path to portfolio.json
  - `telegram_config`: Path to telegram_config.json
  - `news_cache`: Path to cached news headlines (prevents duplicate sending)
  - `model_cache`: Directory for FinBERT model cache
- **Rule**: ALL file/folder paths in the project come from this file

### data/news_cache.json
- **Purpose**: Tracks previously sent news headlines to prevent duplicates
- **Fields**:
  - `sent_headlines`: List of headline strings that have been sent to user
  - `last_updated`: ISO timestamp of last cache update
- **Behavior**:
  - Headlines are compared exactly (case-sensitive)
  - Cache persists across bot restarts
  - Prevents sending same news multiple times
  - Automatically created on first run

## Design Decisions

### Why HTML Scraping (Not APIs)?
- **No API Keys Required**: Free access to news data from StockAnalysis
- **Real-Time**: Latest news as soon as published
- **Rich Metadata**: Source, timestamp, URL from HTML structure
- **Trade-off**: May break if site changes HTML structure (handled with try-except)

### Why FinBERT Instead of Generic BERT?
- **Financial Domain**: Pre-trained on financial news corpus
- **Better Accuracy**: Understands financial terminology (bearish, bullish, earnings, etc.)
- **Three Classes**: Positive, negative, neutral (not just positive/negative)
- **Production Ready**: No fine-tuning required

### Why Polling Mode Instead of Webhooks?
- **Simplicity**: No public server or SSL certificate required
- **Local Development**: Can run on laptop without port forwarding
- **Trade-off**: Slight delay in receiving commands (2-second polling interval)

### Why Async (asyncio) Architecture?
- **Concurrent Operations**: Bot polling + periodic news fetching run simultaneously
- **Non-Blocking**: News fetching doesn't block command handling
- **Telegram Library**: `python-telegram-bot` v20+ is async-first

## Dependencies

### Runtime
- `requests`: HTTP client for news scraping (StockAnalysis)
- `beautifulsoup4`: HTML parsing for news extraction
- `lxml`: XML/HTML parser backend for BeautifulSoup (faster than default)
- `python-telegram-bot`: Async Telegram Bot API client
- `transformers`: HuggingFace library for FinBERT
- `torch`: PyTorch (FinBERT backend) - **CPU-only version recommended**
- `python-dotenv`: Load environment variables from .env file

**Note on PyTorch**: By default, PyTorch installs with CUDA support (~2GB download). For this bot, **CPU-only is sufficient** and much smaller (~200MB). To install CPU-only version:

```bash
# Local development (same command as Docker)
uv sync --extra-index-url https://download.pytorch.org/whl/cpu --index-strategy unsafe-best-match

# Docker (already configured in Dockerfile)
# Uses CPU-only PyTorch automatically with the same command
```

### Development
- `pytest`: Test runner and framework
- `pytest-asyncio`: Required for the async bot command tests (`@pytest.mark.asyncio`)
- `ipykernel`: Jupyter notebook support for interactive testing
- `ruff`: Fast Python linter and formatter

## Configuration Setup

### 1. Create Telegram Bot
1. Message @BotFather on Telegram
2. Send `/newbot` and follow prompts
3. Copy bot token to `json/telegram_config.json`

### 2. Get Your Chat ID
1. Message your bot
2. Visit: `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates`
3. Find your `chat.id` in the JSON response
4. Add to `json/telegram_config.json`

### 3. Set Up Environment Variables
1. Copy the example file: `cp .env.example .env`
2. Edit `.env` and add your credentials:
   ```env
   TELEGRAM_BOT_TOKEN=your_bot_token_here
   TELEGRAM_CHAT_ID=your_chat_id_here
   ```

### 4. Configure Portfolio
Edit `json/portfolio.json` and add your stocks:
```json
{
  "stocks": ["AAPL", "MSFT", "GOOGL", "TSLA"],
  "etf": ["INQQ"]
}
```

### 5. Configure Check Intervals (Optional)
Edit `json/telegram_config.json`:
```json
{
  "polling_interval_seconds": 2,
  "news_check_interval_seconds": 30
}
```

### 6. Run the Bot

**Option A: Local Development (using uv)**
```bash
uv run python main.py
```

**Option B: Docker (recommended for production/servers)**
```bash
docker-compose up -d
```

See [Docker Deployment](#docker-deployment) section below for detailed Docker instructions.

## Current Features

### News Monitoring
- **StockAnalysis scraping**: Fetches news from StockAnalysis.com for both stocks and ETFs
- HTML parsing with BeautifulSoup
- Timestamp extraction and parsing
- Fetching for all portfolio stocks and ETFs
- **Startup validation**: Validates all tickers in portfolio against StockAnalysis at startup
  - Sends validation summary to Telegram
  - Logs valid/invalid tickers to console
  - Helps identify broken tickers before monitoring begins
- **Graceful error handling**: Handles network and parsing errors
- **Date filtering**: Only today's news is processed (ignores older news)
- **Duplicate detection**:
  - Within-fetch: Deduplicates same headline appearing multiple times
  - Cross-time: Tracks sent headlines to prevent re-sending same news
- **News cache**: Persistent cache across bot restarts

### Sentiment Analysis
- FinBERT-based classification (positive/negative/neutral)
- Confidence scores for each prediction
- Relevance filtering (removes neutral news with <50% confidence)
- Batch processing support

### Telegram Bot
- Interactive commands for portfolio management (separate commands for stocks and ETFs)
- Real-time stock and ETF additions/removals via chat
- Ticker validation before adding to portfolio (validates against correct asset type page)
- **Manual news fetching**: Use `/news` to fetch latest news on demand
- **Automatic polling control**: Use `/run` to start and `/stop` to stop automatic news updates
- **Startup behavior**: Sends welcome message only, no automatic news fetching until `/run` or `/news` is used
- Formatted news updates with emoji indicators and sentiment analysis
- **Periodic updates when enabled**: Checks every 30 seconds when `/run` is active
- Graceful error handling and logging
- Secure credential management via `.env` file

## Future Enhancements

Potential features to add:

- ✅ ~~**News Deduplication**: Cache seen news items to avoid repeats~~ (IMPLEMENTED)
- ✅ ~~**Date Filtering**: Only show today's news~~ (IMPLEMENTED)
- ✅ ~~**Fast Updates**: Check every 30 seconds instead of 60 minutes~~ (IMPLEMENTED)
- ✅ ~~**Multi-Source Scraping**: Aggregate news from multiple sources~~ (REMOVED - now uses only StockAnalysis)
- **Additional News Sources**: Add more scrapers (Bloomberg, Reuters, CNBC, etc.)
- **Price Alerts**: Integrate price data and alert on movements
- **Custom Filters**: User-defined keywords or sentiment thresholds
- **Historical Analysis**: Track sentiment trends over time
- **Multi-User Support**: Different portfolios per chat_id
- **Database**: Store news history in SQLite for analysis
- **Web Dashboard**: Flask/FastAPI frontend for visualization
- **Cache Cleanup**: Auto-clear old headlines from cache (>7 days)

When adding features, follow the established patterns documented above.

## Gotchas and Pitfalls

1. **Never hardcode paths**: Even for Telegram config - use `json/paths.json`
2. **All imports at top**: No lazy imports inside functions
3. **No module-level code in helpers.py**: Only function definitions
4. **Async everywhere**: Telegram bot operations must be `async`/`await`
5. **Type hints required**: All public functions must have type hints
6. **FinBERT is large**: ~500MB model download on first run
7. **Rate limiting**: StockAnalysis may rate-limit if too many requests too fast
8. **Credentials in .env**: Never commit `.env` file - use `.env.example` template
9. **News cache grows**: `data/news_cache.json` accumulates headlines over time (future: auto-cleanup)
10. **Check interval**: Set `news_check_interval_seconds` carefully - too low may hit rate limits
11. **Ticker symbols must be exact**: "SP500" is invalid, use "SPY" for S&P 500 ETF. Common mistakes:
   - ❌ SP500 → ✅ SPY (S&P 500)
   - ❌ NASDAQ → ✅ QQQ (Nasdaq-100)
   - ❌ DOW → ✅ DIA (Dow Jones)
12. **Single-source scraping**: Uses only StockAnalysis for consistent, reliable news
13. **Scraping breaks silently**: The old parser anchored on the "News" `<h2>` heading and
   on links whose href contained `/news/`. StockAnalysis changed its markup, and the
   result was 1 item for a stock page and 0 for an ETF page — no error, just an empty
   feed. If news volume drops, run `uv run python resources/stockanalysis_scraper.py`
   first: a healthy stock page yields ~25 items.
14. **Never default a missing timestamp to `now()`**: the old parser did, so unparsed
   items looked like breaking news and passed the "today only" filter.
15. **Timestamps are UTC-aware**: `NewsItem.timestamp` carries `tzinfo`. Comparing it to
   a naive `datetime.now()` raises `TypeError` - use `datetime.now(UTC)`
   (see `scripts/verify_timestamp_fix.py`).
16. **ETFs have almost no news**: INQQ's newest item is from 2025, so the "today only"
   filter legitimately yields nothing for it. That is the site, not a bug.

## Troubleshooting

### Bot doesn't receive messages
- Check bot token is correct
- Verify chat_id matches your Telegram user
- Ensure you've sent `/start` to the bot first

### News not fetching
- Check StockAnalysis is accessible (test scraper standalone):
  - `uv run python resources/stockanalysis_scraper.py`
- Verify ticker symbols are valid
- Check logs for HTTP errors

### Sentiment always neutral
- FinBERT may need warm-up (first prediction slow)
- Some headlines are genuinely neutral
- Adjust `relevance_threshold` if too aggressive

### High memory usage
- FinBERT model stays in RAM (~1GB)
- Reduce batch size or use CPU instead of GPU
- Close other applications

### Invalid ticker error when adding stock
- Bot validates tickers by checking StockAnalysis
- Use exact ticker symbols (e.g., "AAPL" not "Apple")
- For indices, use ETF tickers: SPY (S&P 500), QQQ (Nasdaq), DIA (Dow)
- The bot will suggest correct alternatives for common mistakes:
  - `/add SP500` → Suggests: SPY, VOO, IVV
  - `/add NASDAQ` → Suggests: QQQ, ONEQ
  - `/add BITCOIN` → Suggests: BITO, GBTC
- Search ticker on StockAnalysis first if unsure

## Docker Deployment

### Prerequisites
- Docker Engine 20.10+ and Docker Compose 2.0+
- Configured `.env` file with bot credentials

### Quick Start (Production/Server)

1. **Ensure `.env` file is configured** (see Configuration Setup above)

2. **Build and start the container:**
   ```bash
   docker-compose up -d
   ```

3. **Check logs:**
   ```bash
   docker-compose logs -f
   ```

4. **Stop the container:**
   ```bash
   docker-compose down
   ```

### Docker Commands Reference

**Build the image:**
```bash
docker-compose build
```

**Start in foreground (see logs):**
```bash
docker-compose up
```

**Start in background (detached):**
```bash
docker-compose down -d
```

**View logs:**
```bash
# All logs
docker-compose logs

# Follow logs (live)
docker-compose logs -f

# Last 100 lines
docker-compose logs --tail=100
```

**Restart the bot:**
```bash
docker-compose restart
```

**Stop and remove container:**
```bash
docker-compose down
```

**Check container status:**
```bash
docker-compose ps
```

**Execute commands inside container:**
```bash
# Open shell
docker-compose exec stock-news-bot /bin/bash

# Run a Python script
docker-compose exec stock-news-bot uv run python -c "print('Hello')"
```

### Persistent Data with Docker

The Docker setup uses volumes to persist important data:

1. **Model cache** (`data/models/`): FinBERT model (~500MB) - persists across restarts
2. **News cache** (`data/news_cache.json`): Prevents duplicate notifications
3. **Portfolio** (`json/portfolio.json`): Can be edited on host or via Telegram commands

**To edit portfolio on server:**
```bash
# Edit on host (changes reflected in container)
nano json/portfolio.json

# OR use Telegram commands
# /addstock AAPL
# /remove AAPL
```

### Server Deployment Workflow

**Initial deployment on server:**
```bash
# 1. Clone or copy repository to server
git clone <your-repo-url> /opt/stock-news-bot
cd /opt/stock-news-bot

# 2. Configure environment
cp .env.example .env
nano .env  # Add your TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID

# 3. Configure portfolio (optional - can also use Telegram commands)
nano json/portfolio.json

# 4. Start the bot
docker-compose up -d

# 5. Verify it's running
docker-compose logs -f
```

**Updating the bot on server:**
```bash
# 1. Pull latest changes
git pull

# 2. Rebuild and restart
docker-compose down
docker-compose build
docker-compose up -d

# 3. Check logs
docker-compose logs -f
```

### Resource Requirements

**Minimum:**
- RAM: 512MB (container will use ~1GB with FinBERT loaded)
- CPU: 1 core
- Disk: 1GB (mainly for FinBERT model cache)

**Recommended:**
- RAM: 2GB
- CPU: 2 cores
- Disk: 2GB

The `docker-compose.yml` includes resource limits that can be adjusted based on your server.

### Docker Image Details

**Base Image:** `python:3.12-slim-bookworm`
**Build Strategy:** Multi-stage build for smaller image size
**Security:** Runs as non-root user (`appuser`)
**Health Check:** Monitors Python process every 30 seconds

### Troubleshooting Docker Deployment

**Container exits immediately:**
```bash
# Check logs
docker-compose logs

# Common issues:
# - Missing .env file
# - Invalid TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID
# - Network connectivity issues
```

**High memory usage:**
```bash
# Check memory usage
docker stats stock-news-bot

# FinBERT model uses ~1GB RAM (this is normal)
# Adjust limits in docker-compose.yml if needed
```

**Can't connect to Telegram:**
```bash
# Check if container has internet access
docker-compose exec stock-news-bot ping -c 3 api.telegram.org

# Check firewall rules on server
# Ensure outbound HTTPS (443) is allowed
```

**Model not downloading:**
```bash
# Check volume permissions
ls -la data/models/

# Ensure the directory is writable
chmod -R 755 data/
```

## Testing the System

### Test Individual Scrapers
```bash
# Test StockAnalysis scraper
uv run python resources/stockanalysis_scraper.py
```

### Test Sentiment Classifier
```bash
uv run python resources/sentiment_classifier.py
```

### Test Telegram Bot (Interactive)
```bash
uv run python resources/telegram_bot.py
```

### Run All Unit Tests
```bash
# Run all tests
uv run pytest -v

# Run specific test files
uv run pytest tests/test_stockanalysis_scraper.py -v
uv run pytest tests/test_helpers.py -v
```

### Full System Test (Local)
```bash
uv run python main.py
```

### Full System Test (Docker)
```bash
docker-compose up
```

Then interact via Telegram:
1. Send `/start` to your bot
2. Send `/addstock AAPL`
3. Wait for news update
4. Send `/list` to confirm
5. Press Ctrl+C to stop (local) or `docker-compose down` (Docker)

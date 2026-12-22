from decimal import Decimal, InvalidOperation
import json
import logging
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from .errors import PortfolioTrackerError

ALPHA_VANTAGE_URL = "https://www.alphavantage.co/query"
DEFAULT_TIMEOUT_SECONDS = 10

logger = logging.getLogger("portfolio_tracker")


class MarketDataError(PortfolioTrackerError):

    pass


def _fail(symbol: str, reason: str, message: str) -> None:
    logger.warning("Market data request failed for %s: %s", symbol or "<unknown>", reason)
    raise MarketDataError(message)


def _load_env_api_key() -> str | None:
    key = os.getenv("ALPHA_VANTAGE_API_KEY")
    if key and key.strip():
        return key.strip()

    env_path = os.path.join(os.getcwd(), ".env")
    if not os.path.isfile(env_path):
        return None

    with open(env_path, encoding="utf-8") as fh:
        for raw_line in fh:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == "ALPHA_VANTAGE_API_KEY":
                cleaned = v.strip().strip('"').strip("'")
                return cleaned or None
    return None


def fetch_quote_price(symbol: str, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> Decimal:
    cleaned_symbol = (symbol or "").strip().upper()
    if not cleaned_symbol:
        _fail(cleaned_symbol, "missing ticker symbol", "Ticker symbol is required to fetch a quote.")

    api_key = _load_env_api_key()
    if not api_key:
        _fail(
            cleaned_symbol,
            "missing API key configuration",
            "ALPHA_VANTAGE_API_KEY is not set in the environment or .env.",
        )

    query = urlencode(
        {
            "function": "GLOBAL_QUOTE",
            "symbol": cleaned_symbol,
            "apikey": api_key,
        }
    )
    url = f"{ALPHA_VANTAGE_URL}?{query}"

    try:
        with urlopen(url, timeout=timeout) as response:
            raw_bytes = response.read()
    except TimeoutError:
        _fail(cleaned_symbol, "request timed out", f"Timed out while fetching quote for {cleaned_symbol}.")
    except HTTPError as err:
        _fail(
            cleaned_symbol,
            f"HTTP status {err.code}",
            f"Failed to fetch quote for {cleaned_symbol} (HTTP {err.code}).",
        )
    except (URLError, OSError):
        _fail(
            cleaned_symbol,
            "network or transport error",
            f"Unable to reach market data service for {cleaned_symbol}.",
        )

    try:
        raw_body = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        _fail(
            cleaned_symbol,
            "malformed UTF-8 response",
            f"Received malformed response for {cleaned_symbol}.",
        )

    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError:
        _fail(
            cleaned_symbol,
            "malformed JSON response",
            f"Invalid JSON response for {cleaned_symbol}.",
        )

    if not isinstance(payload, dict):
        _fail(
            cleaned_symbol,
            "unexpected JSON payload type",
            f"Unexpected response structure for {cleaned_symbol}.",
        )

    if "Note" in payload or "Information" in payload:
        _fail(
            cleaned_symbol,
            "provider rate limit or notice",
            f"Market data provider limited or delayed quote for {cleaned_symbol}.",
        )
    if "Error Message" in payload:
        _fail(
            cleaned_symbol,
            "provider rejected symbol or request",
            f"Market data provider rejected request for {cleaned_symbol}.",
        )

    quote = payload.get("Global Quote")
    if not isinstance(quote, dict) or not quote:
        _fail(
            cleaned_symbol,
            "empty Global Quote payload",
            f"No quote data returned for {cleaned_symbol}.",
        )

    raw_price = quote.get("05. price")
    if raw_price is None or str(raw_price).strip() == "":
        _fail(
            cleaned_symbol,
            "missing price field",
            f"Missing price field in quote for {cleaned_symbol}.",
        )

    try:
        price = Decimal(str(raw_price).strip())
    except InvalidOperation:
        _fail(
            cleaned_symbol,
            "non-decimal price value",
            f"Invalid price value returned for {cleaned_symbol}.",
        )

    if not price.is_finite() or price < 0:
        _fail(
            cleaned_symbol,
            "non-finite or negative price",
            f"Invalid market price returned for {cleaned_symbol}.",
        )

    return price

# Portfolio Tracker CLI

A Python command-line application for managing registered assets and prices, organizing portfolios, executing trades against a shared cash balance, and logging activity to disk.

## Setup and Run Instructions

1. **Navigate to the project root** and verify Python 3 is installed:

   ```bash
   python3 --version
   ```

2. **Run the application** from the project root so package imports resolve cleanly:

   ```bash
   python3 -m main
   ```

   If `main.py` is inside `portfolio_tracker/`, run `python3 -m portfolio_tracker.main` from the project root instead.

3. **Environment setup**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
   ```

4. **MySQL installation and setup**

In Terminal:
```bash
brew install mysql
brew services start mysql
mysql -u root
   ```

Followed by:
```bash
CREATE DATABASE portfolio_tracker_a2;

CREATE USER 'portfolio_app'@'localhost'
IDENTIFIED BY 'your_password_here';

GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, INDEX, REFERENCES
ON portfolio_tracker_a2.*
TO 'portfolio_app'@'localhost';
   ```
5. **Environment Config**

In Terminal:
```bash
cp .env.example .env
   ```
In .env file:
```bash
DB_HOST=localhost
DB_PORT=3306
DB_USER=portfolio_app
DB_PASSWORD=StrongPassword123!
DB_NAME=portfolio_tracker_a2
   ```
5. **Flash Startup**

```bash
FLASK_PORT=5001 python -m portfolio_tracker.web
```

## Modules

* `main.py`: Configures file logging, creates single shared service instances, and starts the CLI loop.
* `portfolio_tracker/cli.py`: Prompts the user for menu actions and inputs, formats output, and catches invalid inputs or domain errors cleanly.
* `portfolio_tracker/asset_service.py`: Registers normalized tickers and asset names while validating and storing current prices.
* `portfolio_tracker/portfolio.py`: Defines `Portfolio` and `Position` state including share quantities, average cost, realized gains, and trade history.
* `portfolio_tracker/portfolio_service.py`: Manages portfolio creation, selection, listing, deletion rules, and the selected portfolio valuation view.
* `portfolio_tracker/trading_service.py`: Holds the shared cash balance and executes buy and sell trades against the active portfolio and asset registry.
* `portfolio_tracker/errors.py`: Defines custom `PortfolioTrackerError` exception subclasses for validation and domain rule violations.

## Design Decisions

| Decision | Implementation | Reason |
| --- | --- | --- |
| Current price storage | MySQL | Prices remain available after restarting |
| Decimal precision | Cash `2`, quantities `6`, prices `4` | Financial accuracy and fractional share support |
| Database constraints | Primary keys, unique tickers, unique portfolio names, and foreign keys | Prevent duplicate and invalid relationships |

1. **Single shared cash pool in `TradingService`**: Keeping cash on `TradingService` rather than duplicating balances per portfolio models a shared account across strategies and prevents split-cash drift.
2. **Explicit wiring between `AssetService`, `PortfolioService`, and `TradingService`**: Requiring `AssetService` and linking `TradingService` with `PortfolioService` ensures trades only use registered tickers, prices stay consistent across views, and portfolio selection changes apply immediately.
3. **Zero starting cash with positive deposit validation**: Starting cash at `0.0` and requiring deposits greater than zero prevents negative starting balances and makes funding explicit.
4. **Weighted-average cost on buys and realized gain retention on sells**: Updating average cost dynamically on buys and adding `(sale price - average cost) * quantity sold` on sells keeps accounting clear and preserves realized gains even after a position is sold down to zero shares.
5. **Domain exceptions plus file logging in the entry loop**: Raising specific `PortfolioTrackerError` subclasses and catching them alongside `ValueError` in the CLI lets invalid inputs or rejected trades log to file and return to the menu without crashing the session.
6. **Current price storage in MySQL**: Persisting asset prices in MySQL rather than keeping them only in memory ensures prices remain available after restarting the application.
7. **Fixed decimal precision across cash, quantities, and prices**: Using `2` decimal places for cash, `6` for quantities, and `4` for prices preserves financial accuracy while supporting fractional share quantities and sub-cent price precision.
8. **Database constraints on keys, uniqueness, and relationships**: Enforcing primary keys, unique tickers, unique portfolio names, and foreign keys prevents duplicate records and invalid relationships across trades, portfolios, and assets.

### Rounding Policy (`ROUND_HALF_UP`)

Values are quantized using `Decimal.quantize` with `ROUND_HALF_UP` (rounding ties of `5` and above away from zero) at their defined scales `0.01` for cash, `0.000001` for quantities, and `0.0001` for prices before enforcing business rules and persisting changes.

For example, buying `3` shares at `33.3333`:

$$3 \times 33.3333 = 99.9999$$

Rounded cash deduction = **$100.00**.

### Automated Testing

In Terminal:

``` Bash
python -m pytest
```

### Bug Demonstration

| Detail | Result |
| --- | --- |
| File modified | `portfolio_service.py` |
| Deliberate change | Replaced subtraction with addition in unrealized gain calculation |
| Detecting test | `test_market_value_and_unrealized_gain_with_controlled_price` |
| Shares | 10 |
| Average cost | $100 |
| Current price | $125 |
| Expected result | $250 |
| Incorrect result | $2,250 |
| Pytest result | 1 failed, 54 passed |

``` Bash
.......................F...............................                                                                                                                                                                          [100%]
=============================================================================================================== FAILURES ===============================================================================================================
_____________________________________________________________________________________ test_market_value_and_unrealized_gain_with_controlled_price ______________________________________________________________________________________

funded_portfolio = <portfolio_tracker.portfolio.Portfolio object at 0x10a3b0850>, portfolio_service = <portfolio_tracker.portfolio_service.PortfolioService object at 0x10a3ab110>
trading_service = <portfolio_tracker.trading_service.TradingService object at 0x10a24fe10>, monkeypatch = <_pytest.monkeypatch.MonkeyPatch object at 0x10a3b8d60>

    def test_market_value_and_unrealized_gain_with_controlled_price(
        funded_portfolio, portfolio_service, trading_service, monkeypatch
    ):
        trading_service.buy("AAPL", Decimal("10"), Decimal("100.00"))
    
        monkeypatch.setattr(
            portfolio_service_module,
            "get_asset_by_ticker",
            lambda session, ticker: _PriceRecord(Decimal("125.0000") if ticker == "AAPL" else None),
        )
    
        view = portfolio_service.get_selected_portfolio_view()
    
        assert len(view["holdings"]) == 1
        assert view["holdings"][0]["ticker"] == "AAPL"
        assert view["holdings"][0]["quantity"] == Decimal("10.000000")
        assert view["holdings"][0]["avg_cost"] == Decimal("100.000000")
        assert view["holdings"][0]["market_value"] == Decimal("1250.000000")
>       assert view["holdings"][0]["unrealized_gain"] == Decimal("250.000000")
E       AssertionError: assert Decimal('2250.0000000000') == Decimal('250.000000')
E        +  where Decimal('250.000000') = Decimal('250.000000')

tests/test_portfolios.py:172: AssertionError
======================================================================================================= short test summary info ========================================================================================================
FAILED tests/test_portfolios.py::test_market_value_and_unrealized_gain_with_controlled_price - AssertionError: assert Decimal('2250.0000000000') == Decimal('250.000000')
1 failed, 54 passed in 0.19s
```

### API Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/cash` | View cash balance |
| POST | `/deposits` | Deposit funds |
| GET | `/assets` | List assets |
| POST | `/assets` | Register asset |
| GET | `/portfolios` | List portfolios |
| POST | `/portfolios` | Create portfolio |
| GET | `/portfolios/<name>` | Portfolio summary |
| DELETE | `/portfolios/<name>` | Delete portfolio |
| POST | `/portfolios/<name>/purchases` | Buy shares |
| POST | `/portfolios/<name>/sales` | Sell shares |

## Run Tests

```bash
python -m pytest
```

Tests use isolated in-memory SQLite databases and controlled market prices. They require neither MySQL nor an Alpha Vantage API key.
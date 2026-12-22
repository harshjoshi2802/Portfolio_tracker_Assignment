from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from .errors import (
    InsufficientCashError,
    InsufficientSharesError,
    InvalidQuantityError,
    UnknownPortfolioError,
    UnknownTickerError,
)
from .market_data import fetch_quote_price
from .storage import (
    SessionLocal,
    get_asset_by_ticker,
    get_ordered_trades,
    get_portfolio_by_name,
    get_shared_cash,
    session_scope,
    store_trade,
    update_shared_cash,
)

CASH_QUANT = Decimal("0.01")
QTY_QUANT = Decimal("0.000001")
PRICE_QUANT = Decimal("0.0001")


def _to_decimal(value, error_cls) -> Decimal:
    if isinstance(value, bool):
        raise error_cls("Boolean is not a valid numeric value.")
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, ValueError, AttributeError) as err:
        raise error_cls("Invalid numeric value.") from err
    if not dec.is_finite():
        raise error_cls("Value must be finite.")
    return dec


def _quantize(value: Decimal, scale: Decimal) -> Decimal:
    return Decimal(value).quantize(scale, rounding=ROUND_HALF_UP)


class TradingService:

    def __init__(
        self,
        asset_service=None,
        portfolio_service=None,
        session_factory=SessionLocal,
        quote_fetcher=fetch_quote_price,
    ):
        self.asset_service = asset_service
        self.portfolio_service = portfolio_service
        self.session_factory = session_factory
        self.quote_fetcher = quote_fetcher

    def get_cash(self) -> Decimal:
        with session_scope(self.session_factory) as session:
            shared_cash = get_shared_cash(session)
            if shared_cash is None:
                return Decimal("0.00")
            return _quantize(Decimal(shared_cash.balance), CASH_QUANT)

    def deposit_cash(self, amount) -> Decimal:
        dec_amount = _to_decimal(amount, InvalidQuantityError)
        if dec_amount <= 0:
            raise InvalidQuantityError("Deposit amount must be greater than zero.")

        rounded_deposit = _quantize(dec_amount, CASH_QUANT)
        if rounded_deposit <= 0:
            raise InvalidQuantityError("Deposit amount is too small after rounding.")

        with session_scope(self.session_factory) as session:
            shared_cash = get_shared_cash(session)
            current_balance = (
                _quantize(Decimal(shared_cash.balance), CASH_QUANT)
                if shared_cash is not None
                else Decimal("0.00")
            )
            updated = _quantize(current_balance + rounded_deposit, CASH_QUANT)
            update_shared_cash(session, updated)
            return updated

    def _current_position(self, session, portfolio_id: int, asset_id: int) -> tuple[Decimal, Decimal]:
        trades = get_ordered_trades(session, portfolio_id=portfolio_id, asset_id=asset_id)
        qty_held = Decimal("0.000000")
        avg_cost = Decimal("0.000000")

        for trade in trades:
            qty = _quantize(Decimal(trade.quantity), QTY_QUANT)
            price = _quantize(Decimal(trade.price), PRICE_QUANT)
            side = (trade.side or "").upper()
            if side == "BUY":
                new_qty = _quantize(qty_held + qty, QTY_QUANT)
                avg_cost = ((qty_held * avg_cost) + (qty * price)) / new_qty
                qty_held = new_qty
            elif side == "SELL":
                qty_held = _quantize(qty_held - qty, QTY_QUANT)
                if qty_held == 0:
                    avg_cost = Decimal("0.000000")

        return qty_held, avg_cost

    def buy(self, portfolio_name: str, ticker: str, quantity) -> dict:
        clean_portfolio = (portfolio_name or "").strip()
        norm_ticker = (ticker or "").strip().upper()
        dec_qty = _to_decimal(quantity, InvalidQuantityError)
        if dec_qty <= 0:
            raise InvalidQuantityError("Buy quantity must be greater than zero.")

        rounded_qty = _quantize(dec_qty, QTY_QUANT)
        if rounded_qty <= 0:
            raise InvalidQuantityError("Buy quantity is too small after rounding.")

        with session_scope(self.session_factory) as session:
            portfolio = get_portfolio_by_name(session, clean_portfolio)
            if portfolio is None:
                raise UnknownPortfolioError(f"Unknown portfolio '{clean_portfolio}'.")

            asset = get_asset_by_ticker(session, norm_ticker)
            if asset is None:
                raise UnknownTickerError(f"Unknown ticker '{norm_ticker}'.")

        execution_price = _quantize(self.quote_fetcher(norm_ticker), PRICE_QUANT)
        total_cost = _quantize(rounded_qty * execution_price, CASH_QUANT)

        with session_scope(self.session_factory) as session:
            portfolio = get_portfolio_by_name(session, clean_portfolio)
            if portfolio is None:
                raise UnknownPortfolioError(f"Unknown portfolio '{clean_portfolio}'.")

            asset = get_asset_by_ticker(session, norm_ticker)
            if asset is None:
                raise UnknownTickerError(f"Unknown ticker '{norm_ticker}'.")

            shared_cash = get_shared_cash(session)
            current_cash = (
                _quantize(Decimal(shared_cash.balance), CASH_QUANT)
                if shared_cash is not None
                else Decimal("0.00")
            )
            if current_cash < total_cost:
                raise InsufficientCashError(
                    f"Insufficient cash: need {total_cost}, have {current_cash}."
                )

            new_cash = _quantize(current_cash - total_cost, CASH_QUANT)
            update_shared_cash(session, new_cash)
            store_trade(
                session,
                portfolio_id=portfolio.id,
                asset_id=asset.id,
                side="BUY",
                quantity=rounded_qty,
                price=execution_price,
                executed_at=datetime.now(timezone.utc),
            )

        return {
            "portfolio": clean_portfolio,
            "ticker": norm_ticker,
            "side": "BUY",
            "quantity": rounded_qty,
            "price": execution_price,
            "total": total_cost,
        }

    def sell(self, portfolio_name: str, ticker: str, quantity) -> dict:
        clean_portfolio = (portfolio_name or "").strip()
        norm_ticker = (ticker or "").strip().upper()
        dec_qty = _to_decimal(quantity, InvalidQuantityError)
        if dec_qty <= 0:
            raise InvalidQuantityError("Sell quantity must be greater than zero.")

        rounded_qty = _quantize(dec_qty, QTY_QUANT)
        if rounded_qty <= 0:
            raise InvalidQuantityError("Sell quantity is too small after rounding.")

        with session_scope(self.session_factory) as session:
            portfolio = get_portfolio_by_name(session, clean_portfolio)
            if portfolio is None:
                raise UnknownPortfolioError(f"Unknown portfolio '{clean_portfolio}'.")

            asset = get_asset_by_ticker(session, norm_ticker)
            if asset is None:
                raise UnknownTickerError(f"Unknown ticker '{norm_ticker}'.")

            qty_held, avg_cost = self._current_position(session, portfolio.id, asset.id)
            if qty_held < rounded_qty:
                raise InsufficientSharesError(
                    f"Insufficient shares of {norm_ticker}: have {qty_held}, tried to sell {rounded_qty}."
                )

        execution_price = _quantize(self.quote_fetcher(norm_ticker), PRICE_QUANT)
        proceeds = _quantize(rounded_qty * execution_price, CASH_QUANT)
        realized_gain = _quantize((execution_price - avg_cost) * rounded_qty, CASH_QUANT)

        with session_scope(self.session_factory) as session:
            portfolio = get_portfolio_by_name(session, clean_portfolio)
            if portfolio is None:
                raise UnknownPortfolioError(f"Unknown portfolio '{clean_portfolio}'.")

            asset = get_asset_by_ticker(session, norm_ticker)
            if asset is None:
                raise UnknownTickerError(f"Unknown ticker '{norm_ticker}'.")

            qty_held_final, _ = self._current_position(session, portfolio.id, asset.id)
            if qty_held_final < rounded_qty:
                raise InsufficientSharesError(
                    f"Insufficient shares of {norm_ticker}: have {qty_held_final}, tried to sell {rounded_qty}."
                )

            shared_cash = get_shared_cash(session)
            current_cash = (
                _quantize(Decimal(shared_cash.balance), CASH_QUANT)
                if shared_cash is not None
                else Decimal("0.00")
            )
            new_cash = _quantize(current_cash + proceeds, CASH_QUANT)
            update_shared_cash(session, new_cash)
            store_trade(
                session,
                portfolio_id=portfolio.id,
                asset_id=asset.id,
                side="SELL",
                quantity=rounded_qty,
                price=execution_price,
                executed_at=datetime.now(timezone.utc),
            )

        return {
            "portfolio": clean_portfolio,
            "ticker": norm_ticker,
            "side": "SELL",
            "quantity": rounded_qty,
            "price": execution_price,
            "proceeds": proceeds,
            "realized_gain": realized_gain,
        }

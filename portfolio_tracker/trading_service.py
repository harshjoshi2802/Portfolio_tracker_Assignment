from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

from .errors import (
    InsufficientCashError,
    InsufficientSharesError,
    InvalidPriceError,
    InvalidQuantityError,
    NoSelectedPortfolioError,
    UnknownTickerError,
)
from .portfolio_service import _replay_trades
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

CASH_SCALE = Decimal("0.01")
QUANTITY_SCALE = Decimal("0.000001")
PRICE_SCALE = Decimal("0.0001")


def _quantize_value(raw_value, scale: Decimal, rounding=ROUND_HALF_UP) -> Decimal:
    dec = Decimal(raw_value) if isinstance(raw_value, int) else raw_value
    return dec.quantize(scale, rounding=rounding)


class TradingService:
    def __init__(self, asset_service, portfolio_service, session_factory=SessionLocal):
        if asset_service is None:
            raise ValueError("asset_service is required.")
        if portfolio_service is None:
            raise ValueError("portfolio_service is required.")

        self.asset_service = asset_service
        self.portfolio_service = portfolio_service
        self._session_factory = session_factory

    def deposit_cash(self, amount):
        validated_amount = self._validate_positive_decimal(
            amount,
            CASH_SCALE,
            InvalidQuantityError,
            "Deposit amount must be greater than zero.",
        )
        with session_scope(self._session_factory) as session:
            record = get_shared_cash(session)
            current_cash = (
                _quantize_value(record.balance, CASH_SCALE)
                if record is not None
                else Decimal("0.00")
            )
            new_balance = _quantize_value(current_cash + validated_amount, CASH_SCALE)
            updated = update_shared_cash(session, new_balance)
            return _quantize_value(updated.balance, CASH_SCALE)

    def get_cash(self):
        with session_scope(self._session_factory) as session:
            record = get_shared_cash(session)
            if record is None:
                return Decimal("0.00")
            return _quantize_value(record.balance, CASH_SCALE)

    def buy(self, ticker, quantity, price):
        portfolio_name = self._require_selected_portfolio_name()
        norm_ticker = ticker.strip().upper()
        qty = self._validate_positive_decimal(
            quantity,
            QUANTITY_SCALE,
            InvalidQuantityError,
            "Quantity must be greater than zero.",
        )
        px = self._validate_positive_decimal(
            price,
            PRICE_SCALE,
            InvalidPriceError,
            "Buy price must be greater than zero.",
        )
        cost = _quantize_value(qty * px, CASH_SCALE)

        with session_scope(self._session_factory) as session:
            portfolio = get_portfolio_by_name(session, portfolio_name)
            if portfolio is None:
                raise NoSelectedPortfolioError("No portfolio is currently selected.")

            asset = get_asset_by_ticker(session, norm_ticker)
            if asset is None:
                raise UnknownTickerError(f"Ticker {norm_ticker} is not registered.")

            cash_record = get_shared_cash(session)
            current_cash = (
                _quantize_value(cash_record.balance, CASH_SCALE)
                if cash_record is not None
                else Decimal("0.00")
            )
            if cost > current_cash:
                raise InsufficientCashError(
                    f"Insufficient cash: need {cost:.2f}, available {current_cash:.2f}."
                )

            new_cash = _quantize_value(current_cash - cost, CASH_SCALE)
            update_shared_cash(session, new_cash)
            store_trade(
                session,
                portfolio_id=portfolio.id,
                asset_id=asset.id,
                side="BUY",
                quantity=qty,
                price=px,
                executed_at=datetime.now(timezone.utc),
            )

        return {
            "side": "BUY",
            "ticker": norm_ticker,
            "quantity": qty,
            "price": px,
            "total": cost,
        }

    def sell(self, ticker, quantity, price):
        portfolio_name = self._require_selected_portfolio_name()
        norm_ticker = ticker.strip().upper()
        qty = self._validate_positive_decimal(
            quantity,
            QUANTITY_SCALE,
            InvalidQuantityError,
            "Quantity must be greater than zero.",
        )
        px = self._validate_non_negative_decimal(price, PRICE_SCALE)

        with session_scope(self._session_factory) as session:
            portfolio = get_portfolio_by_name(session, portfolio_name)
            if portfolio is None:
                raise NoSelectedPortfolioError("No portfolio is currently selected.")

            asset = get_asset_by_ticker(session, norm_ticker)
            if asset is None:
                raise UnknownTickerError(f"Ticker {norm_ticker} is not registered.")

            asset_trades = get_ordered_trades(
                session, portfolio_id=portfolio.id, asset_id=asset.id
            )
            positions, _ = _replay_trades(asset_trades)
            position = positions.get(norm_ticker)
            if position is None or position.quantity < qty:
                available = (
                    _quantize_value(position.quantity, QUANTITY_SCALE)
                    if position is not None
                    else Decimal("0.000000")
                )
                raise InsufficientSharesError(
                    f"Insufficient shares for {norm_ticker}: need {qty}, available {available}."
                )

            avg_cost = Decimal(position.avg_cost)
            realized_gain = _quantize_value((px - avg_cost) * qty, CASH_SCALE)
            proceeds = _quantize_value(px * qty, CASH_SCALE)

            cash_record = get_shared_cash(session)
            current_cash = (
                _quantize_value(cash_record.balance, CASH_SCALE)
                if cash_record is not None
                else Decimal("0.00")
            )
            new_cash = _quantize_value(current_cash + proceeds, CASH_SCALE)
            update_shared_cash(session, new_cash)

            store_trade(
                session,
                portfolio_id=portfolio.id,
                asset_id=asset.id,
                side="SELL",
                quantity=qty,
                price=px,
                executed_at=datetime.now(timezone.utc),
            )

        return {
            "side": "SELL",
            "ticker": norm_ticker,
            "quantity": qty,
            "price": px,
            "proceeds": proceeds,
            "realized_gain": realized_gain,
        }

    def _require_selected_portfolio_name(self) -> str:
        selected = getattr(self.portfolio_service, "selected_portfolio", None)
        if selected is not None:
            return selected.name if hasattr(selected, "name") else str(selected)

        selected_name = getattr(self.portfolio_service, "selected_portfolio_name", None)
        if selected_name:
            return selected_name

        raise NoSelectedPortfolioError("No portfolio is currently selected.")

    @staticmethod
    def _validate_positive_decimal(value, scale: Decimal, error_cls, message) -> Decimal:
        if isinstance(value, bool) or not isinstance(value, (int, Decimal)):
            raise error_cls(message)
        dec = Decimal(value) if isinstance(value, int) else value
        if not dec.is_finite():
            raise error_cls(message)
        quantized = dec.quantize(scale, rounding=ROUND_HALF_UP)
        if quantized <= 0:
            raise error_cls(message)
        return quantized

    @staticmethod
    def _validate_non_negative_decimal(value, scale: Decimal) -> Decimal:
        if isinstance(value, bool) or not isinstance(value, (int, Decimal)):
            raise InvalidPriceError("Sell price must be finite and zero or greater.")
        dec = Decimal(value) if isinstance(value, int) else value
        if not dec.is_finite():
            raise InvalidPriceError("Sell price must be finite and zero or greater.")
        quantized = dec.quantize(scale, rounding=ROUND_HALF_UP)
        if quantized < 0:
            raise InvalidPriceError("Sell price must be finite and zero or greater.")
        return quantized

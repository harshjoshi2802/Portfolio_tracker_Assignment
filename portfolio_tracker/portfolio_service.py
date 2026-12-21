from decimal import Decimal

from .errors import (
    DuplicatePortfolioError,
    NoSelectedPortfolioError,
    PortfolioHasSharesError,
    UnknownPortfolioError,
)
from .portfolio import Portfolio, Position
from .storage import (
    SessionLocal,
    create_portfolio as repo_create_portfolio,
    delete_portfolio as repo_delete_portfolio,
    get_asset_by_ticker,
    get_ordered_trades,
    get_portfolio_by_name,
    get_shared_cash,
    list_portfolios as repo_list_portfolios,
    session_scope,
)


def _replay_trades(trades) -> tuple[dict[str, Position], Decimal]:
    state: dict[str, dict[str, Decimal]] = {}
    realized_gain = Decimal("0.00")

    for trade in trades:
        raw_ticker = trade.asset.ticker if trade.asset is not None else str(trade.asset_id)
        ticker = raw_ticker.strip().upper()

        if ticker not in state:
            state[ticker] = {
                "quantity": Decimal("0"),
                "avg_cost": Decimal("0"),
            }

        entry = state[ticker]
        qty = Decimal(trade.quantity)
        price = Decimal(trade.price)
        current_qty = entry["quantity"]
        current_avg = entry["avg_cost"]

        if trade.side == "BUY":
            total_cost = (current_qty * current_avg) + (qty * price)
            new_qty = current_qty + qty
            entry["quantity"] = new_qty
            entry["avg_cost"] = total_cost / new_qty if new_qty > 0 else Decimal("0")
        elif trade.side == "SELL":
            realized_gain += (price - current_avg) * qty
            new_qty = current_qty - qty
            entry["quantity"] = new_qty
            if new_qty == 0:
                entry["avg_cost"] = Decimal("0")

    positions: dict[str, Position] = {}
    for ticker, entry in state.items():
        qty = entry["quantity"]
        avg_cost = entry["avg_cost"]
        if qty > 0:
            positions[ticker] = Position(ticker, quantity=qty, avg_cost=avg_cost)

    return positions, realized_gain


class PortfolioService:
    def __init__(self, asset_service, trading_service=None, session_factory=SessionLocal):
        if asset_service is None:
            raise ValueError("asset_service is required.")
        self._session_factory = session_factory
        self.selected_portfolio: Portfolio | None = None
        self.asset_service = asset_service
        self.trading_service = trading_service

    def attach_trading_service(self, trading_service):
        self.trading_service = trading_service

    def create_portfolio(self, name, strategy):
        with session_scope(self._session_factory) as session:
            if get_portfolio_by_name(session, name) is not None:
                raise DuplicatePortfolioError(f"Portfolio with name {name} already exists")
            db_portfolio = repo_create_portfolio(session, name, strategy)
            return Portfolio(db_portfolio.name, db_portfolio.strategy)

    def get_portfolio(self, name):
        with session_scope(self._session_factory) as session:
            db_portfolio = get_portfolio_by_name(session, name)
            if db_portfolio is None:
                raise UnknownPortfolioError(f"Portfolio with name {name} does not exist")
            portfolio = Portfolio(db_portfolio.name, db_portfolio.strategy)

        self.selected_portfolio = portfolio
        return portfolio

    def list_portfolios(self):
        selected_name = (
            self.selected_portfolio.name if self.selected_portfolio is not None else None
        )
        with session_scope(self._session_factory) as session:
            portfolios = repo_list_portfolios(session)
            return [
                (portfolio.name, portfolio.strategy, portfolio.name == selected_name)
                for portfolio in portfolios
            ]

    def delete_portfolio(self, name):
        clear_selected = False
        with session_scope(self._session_factory) as session:
            db_portfolio = get_portfolio_by_name(session, name)
            if db_portfolio is None:
                raise UnknownPortfolioError(f"Portfolio with name {name} does not exist")

            trades = get_ordered_trades(session, portfolio_id=db_portfolio.id)
            positions, _ = _replay_trades(trades)
            if any(position.quantity > 0 for position in positions.values()):
                raise PortfolioHasSharesError(
                    f"Cannot delete portfolio with name {name} because it has shares."
                )

            repo_delete_portfolio(session, db_portfolio)
            if self.selected_portfolio is not None and self.selected_portfolio.name == name:
                clear_selected = True

        if clear_selected:
            self.selected_portfolio = None

    def get_selected_portfolio_view(self):
        if self.selected_portfolio is None:
            raise NoSelectedPortfolioError("No portfolio is currently selected.")

        selected_name = self.selected_portfolio.name

        with session_scope(self._session_factory) as session:
            db_portfolio = get_portfolio_by_name(session, selected_name)
            if db_portfolio is None:
                self.selected_portfolio = None
                raise NoSelectedPortfolioError("No portfolio is currently selected.")

            trades = get_ordered_trades(session, portfolio_id=db_portfolio.id)
            positions, realized_gain = _replay_trades(trades)

            holdings = []
            total_market_value = Decimal("0.00")
            total_unrealized_gain = Decimal("0.00")
            active_holdings_count = 0
            priced_holdings_count = 0

            for ticker, position in positions.items():
                if position.quantity <= 0:
                    continue

                active_holdings_count += 1
                asset = get_asset_by_ticker(session, ticker)
                current_price = asset.current_price if asset is not None else None

                if current_price is None:
                    market_value = None
                    unrealized_gain = None
                else:
                    priced_holdings_count += 1
                    price_dec = (
                        current_price
                        if isinstance(current_price, Decimal)
                        else Decimal(str(current_price))
                    )
                    market_value = position.quantity * price_dec
                    unrealized_gain = (price_dec - position.avg_cost) * position.quantity
                    total_market_value += market_value
                    total_unrealized_gain += unrealized_gain

                holdings.append(
                    {
                        "ticker": ticker,
                        "quantity": position.quantity,
                        "avg_cost": position.avg_cost,
                        "current_price": current_price,
                        "market_value": market_value,
                        "unrealized_gain": unrealized_gain,
                    }
                )

            if active_holdings_count == 0:
                totals_label = "all holdings"
                displayed_market_value = Decimal("0.00")
                displayed_unrealized_gain = Decimal("0.00")
            elif priced_holdings_count == active_holdings_count:
                totals_label = "all holdings"
                displayed_market_value = total_market_value
                displayed_unrealized_gain = total_unrealized_gain
            elif priced_holdings_count > 0:
                totals_label = "priced holdings only"
                displayed_market_value = total_market_value
                displayed_unrealized_gain = total_unrealized_gain
            else:
                totals_label = "priced holdings only"
                displayed_market_value = Decimal("0.00")
                displayed_unrealized_gain = Decimal("0.00")

            cash_record = get_shared_cash(session)
            cash_balance = cash_record.balance if cash_record is not None else Decimal("0.00")

            return {
                "name": db_portfolio.name,
                "strategy": db_portfolio.strategy,
                "cash": cash_balance,
                "holdings": holdings,
                "totals_label": totals_label,
                "total_market_value": displayed_market_value,
                "total_unrealized_gain": displayed_unrealized_gain,
                "realized_gain": realized_gain,
            }

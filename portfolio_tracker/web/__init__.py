import logging
from pathlib import Path
from flask import Flask, request
from sqlalchemy.exc import SQLAlchemyError

from ..asset_service import AssetService
from ..portfolio_service import PortfolioService
from ..storage import SessionLocal, init_db
from ..trading_service import TradingService
from .assets import assets_bp
from .errors import register_error_handlers
from .portfolios import portfolios_bp
from .trading import trading_bp

_FILE_HANDLER_ATTR = "_portfolio_tracker_file_handler"


def configure_file_logging(log_path: str = "portfolio_tracker.log") -> logging.Logger:
    tracker_logger = logging.getLogger("portfolio_tracker")
    tracker_logger.setLevel(logging.INFO)

    existing = getattr(tracker_logger, _FILE_HANDLER_ATTR, None)
    if existing is None:
        path = Path(log_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(path, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        tracker_logger.addHandler(handler)
        setattr(tracker_logger, _FILE_HANDLER_ATTR, handler)

    return tracker_logger


def create_app(
    session_factory=SessionLocal,
    asset_service=None,
    portfolio_service=None,
    trading_service=None,
    run_init_db: bool = True,
    log_path: str = "portfolio_tracker.log",
) -> Flask:
    tracker_logger = configure_file_logging(log_path=log_path)

    app = Flask(__name__)
    app.logger.handlers = tracker_logger.handlers
    app.logger.setLevel(logging.INFO)

    @app.after_request
    def log_refused_requests(response):
        if response.status_code >= 400:
            app.logger.warning(
                "Refused request: %s %s -> %d",
                request.method,
                request.path,
                response.status_code,
            )
        return response

    if run_init_db:
        try:
            init_db()
        except (SQLAlchemyError, ValueError) as err:
            app.logger.exception("Database initialization failed during app startup: %s", err)
            raise

    resolved_assets = asset_service or AssetService(session_factory=session_factory)
    resolved_portfolios = portfolio_service or PortfolioService(
        resolved_assets, session_factory=session_factory
    )
    resolved_trading = trading_service or TradingService(
        resolved_assets, resolved_portfolios, session_factory=session_factory
    )
    resolved_portfolios.attach_trading_service(resolved_trading)

    app.config["asset_service"] = resolved_assets
    app.config["portfolio_service"] = resolved_portfolios
    app.config["trading_service"] = resolved_trading

    register_error_handlers(app)
    app.register_blueprint(assets_bp)
    app.register_blueprint(portfolios_bp)
    app.register_blueprint(trading_bp)

    return app

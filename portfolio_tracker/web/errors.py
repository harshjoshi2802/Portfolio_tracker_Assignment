from decimal import Decimal
from flask import current_app, jsonify
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.exceptions import MethodNotAllowed, NotFound

from ..errors import (
    DuplicatePortfolioError,
    DuplicateTickerError,
    InsufficientCashError,
    InsufficientSharesError,
    InvalidPriceError,
    InvalidQuantityError,
    NoSelectedPortfolioError,
    PortfolioHasSharesError,
    PortfolioTrackerError,
    UnknownPortfolioError,
    UnknownTickerError,
)
from ..market_data import MarketDataError


def _json_safe(obj):
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, dict):
        return {k: _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_json_safe(item) for item in obj]
    if isinstance(obj, tuple):
        return [_json_safe(item) for item in obj]
    return obj


def error_response(message: str, status_code: int, code: str):
    return jsonify({"error": {"code": code, "message": message}}), status_code


def register_error_handlers(app):
    def handle_validation_error(err: ValidationError):
        details = [
            {
                "field": ".".join(str(part) for part in item.get("loc", ())),
                "message": item.get("msg", "Invalid input."),
            }
            for item in err.errors()
        ]
        return (
            jsonify(
                {
                    "error": {
                        "code": "validation_error",
                        "message": "Request validation failed.",
                        "details": details,
                    }
                }
            ),
            400,
        )

    def handle_value_error(err: ValueError):
        return error_response(str(err) or "Invalid value.", 400, "invalid_value")

    def handle_not_found(err: Exception):
        return error_response(str(err) or "Resource not found.", 404, "not_found")

    def handle_method_not_allowed(err: MethodNotAllowed):
        return error_response("HTTP method not allowed for this endpoint.", 405, "method_not_allowed")

    def handle_conflict(err: PortfolioTrackerError):
        return error_response(str(err), 409, "conflict")

    def handle_domain_rule(err: PortfolioTrackerError):
        return error_response(str(err), 422, "business_rule_violation")

    def handle_market_data_error(err: MarketDataError):
        current_app.logger.warning("Market data error: %s", err)
        return error_response(str(err), 502, "market_data_error")

    def handle_tracker_error(err: PortfolioTrackerError):
        return error_response(str(err), 400, "portfolio_tracker_error")

    def handle_db_error(err: SQLAlchemyError):
        current_app.logger.exception("Database error in API request: %s", err)
        return error_response("A database error occurred.", 500, "database_error")

    def handle_unexpected_error(err: Exception):
        current_app.logger.exception("Unexpected error in API request: %s", err)
        return error_response("An unexpected error occurred.", 500, "internal_server_error")

    app.register_error_handler(ValidationError, handle_validation_error)
    app.register_error_handler(ValueError, handle_value_error)

    app.register_error_handler(NotFound, handle_not_found)
    app.register_error_handler(UnknownTickerError, handle_not_found)
    app.register_error_handler(UnknownPortfolioError, handle_not_found)

    app.register_error_handler(MethodNotAllowed, handle_method_not_allowed)

    app.register_error_handler(DuplicateTickerError, handle_conflict)
    app.register_error_handler(DuplicatePortfolioError, handle_conflict)

    app.register_error_handler(InsufficientCashError, handle_domain_rule)
    app.register_error_handler(InsufficientSharesError, handle_domain_rule)
    app.register_error_handler(InvalidPriceError, handle_domain_rule)
    app.register_error_handler(InvalidQuantityError, handle_domain_rule)
    app.register_error_handler(NoSelectedPortfolioError, handle_domain_rule)
    app.register_error_handler(PortfolioHasSharesError, handle_domain_rule)

    app.register_error_handler(MarketDataError, handle_market_data_error)
    app.register_error_handler(PortfolioTrackerError, handle_tracker_error)
    app.register_error_handler(SQLAlchemyError, handle_db_error)
    app.register_error_handler(Exception, handle_unexpected_error)

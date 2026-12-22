from flask import Blueprint, current_app, jsonify, request

from .errors import _json_safe
from .schemas import PortfolioCreateRequest

portfolios_bp = Blueprint("portfolios", __name__)


@portfolios_bp.post("/portfolios")
def create_portfolio():
    payload = PortfolioCreateRequest.model_validate(request.get_json(silent=True) or {})
    portfolio_service = current_app.config["portfolio_service"]
    portfolio = portfolio_service.create_portfolio(payload.name, payload.strategy)
    return jsonify({"name": portfolio.name, "strategy": portfolio.strategy}), 201


@portfolios_bp.get("/portfolios")
def list_portfolios():
    portfolio_service = current_app.config["portfolio_service"]
    rows = portfolio_service.list_portfolios()
    items = [{"name": name, "strategy": strategy} for name, strategy in rows]
    return jsonify({"portfolios": _json_safe(items)}), 200


@portfolios_bp.get("/portfolios/<name>")
def get_portfolio_summary(name: str):
    portfolio_service = current_app.config["portfolio_service"]
    view = portfolio_service.get_portfolio_view(name)
    return jsonify(_json_safe(view)), 200


@portfolios_bp.delete("/portfolios/<name>")
def delete_portfolio(name: str):
    portfolio_service = current_app.config["portfolio_service"]
    portfolio_service.delete_portfolio(name)
    return jsonify({"deleted": name}), 200

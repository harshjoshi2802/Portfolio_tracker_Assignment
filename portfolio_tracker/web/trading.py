from flask import Blueprint, current_app, jsonify, request

from .errors import _json_safe
from .schemas import DepositRequest, TradeRequest

trading_bp = Blueprint("trading", __name__)


@trading_bp.get("/cash")
def get_cash():
    trading_service = current_app.config["trading_service"]
    balance = trading_service.get_cash()
    return jsonify({"cash": str(balance)}), 200


@trading_bp.post("/deposits")
def deposit_cash():
    payload = DepositRequest.model_validate(request.get_json(silent=True) or {})
    trading_service = current_app.config["trading_service"]
    balance = trading_service.deposit_cash(payload.amount)
    return jsonify({"cash": str(balance)}), 201


@trading_bp.post("/portfolios/<name>/purchases")
def buy_shares(name: str):
    payload = TradeRequest.model_validate(request.get_json(silent=True) or {})
    trading_service = current_app.config["trading_service"]
    trade = trading_service.buy(name, payload.ticker, payload.quantity)
    return jsonify(_json_safe(trade)), 201


@trading_bp.post("/portfolios/<name>/sales")
def sell_shares(name: str):
    payload = TradeRequest.model_validate(request.get_json(silent=True) or {})
    trading_service = current_app.config["trading_service"]
    trade = trading_service.sell(name, payload.ticker, payload.quantity)
    return jsonify(_json_safe(trade)), 201

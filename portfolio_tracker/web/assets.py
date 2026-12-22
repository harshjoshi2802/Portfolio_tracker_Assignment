from flask import Blueprint, current_app, jsonify, request

from .errors import _json_safe
from .schemas import AssetCreateRequest

assets_bp = Blueprint("assets", __name__)


@assets_bp.post("/assets")
def create_asset():
    payload = AssetCreateRequest.model_validate(request.get_json(silent=True) or {})
    asset_service = current_app.config["asset_service"]
    asset = asset_service.add_asset(payload.ticker, payload.name)
    return jsonify({"ticker": asset.ticker, "name": asset.name}), 201


@assets_bp.get("/assets")
def list_assets():
    asset_service = current_app.config["asset_service"]
    rows = asset_service.list_assets()
    items = [{"ticker": ticker, "name": name} for ticker, name in rows]
    return jsonify({"assets": _json_safe(items)}), 200

from decimal import Decimal
import pytest


def _assert_json_strings_for_financial_fields(payload):
    financial_keys = {
        "cash",
        "quantity",
        "price",
        "total",
        "proceeds",
        "realized_gain",
        "avg_cost",
        "market_value",
        "unrealized_gain",
        "total_market_value",
        "total_unrealized_gain",
    }
    if isinstance(payload, dict):
        for key, val in payload.items():
            if key in financial_keys and val is not None:
                assert isinstance(val, str), (
                    f"Expected '{key}' to be a JSON string, got {type(val).__name__}"
                )
            else:
                _assert_json_strings_for_financial_fields(val)
    elif isinstance(payload, list):
        for item in payload:
            _assert_json_strings_for_financial_fields(item)


def _assert_error_envelope(response, expected_status: int, expected_code: str):
    assert response.status_code == expected_status
    body = response.get_json()
    assert isinstance(body, dict)
    assert "error" in body
    err = body["error"]
    assert err.get("code") == expected_code
    assert isinstance(err.get("message"), str) and len(err["message"]) > 0
    return err


def test_get_cash_returns_initial_balance_and_json_string(client):
    response = client.get("/cash")

    assert response.status_code == 200
    body = response.get_json()
    assert body == {"cash": "0.00"}
    assert isinstance(body["cash"], str)


def test_post_deposits_adds_funds_and_returns_updated_balance(client):
    response = client.post("/deposits", json={"amount": "250.555"})

    assert response.status_code == 201
    body = response.get_json()
    assert body == {"cash": "250.56"}
    assert isinstance(body["cash"], str)

    check = client.get("/cash")
    assert check.status_code == 200
    assert check.get_json() == {"cash": "250.56"}


@pytest.mark.parametrize(
    "bad_payload,expected_field",
    [
        ({"amount": 100.50}, "amount"),
        ({"amount": "0"}, "amount"),
        ({"amount": "-25.00"}, "amount"),
        ({"amount": "not-a-number"}, "amount"),
        ({"amount": "10.00", "extra": "disallowed"}, "extra"),
        ({}, "amount"),
    ],
)
def test_post_deposits_rejects_invalid_amounts_identifies_field_and_preserves_cash(
    client, bad_payload, expected_field
):
    client.post("/deposits", json={"amount": "100.00"})

    response = client.post("/deposits", json=bad_payload)
    err = _assert_error_envelope(response, 400, "validation_error")
    assert any(expected_field in detail.get("field", "") for detail in err.get("details", []))

    after = client.get("/cash")
    assert after.status_code == 200
    assert after.get_json() == {"cash": "100.00"}


def test_post_and_get_assets_round_trip(client):
    create_resp = client.post("/assets", json={"ticker": "  aapl ", "name": "Apple Inc."})
    assert create_resp.status_code == 201
    assert create_resp.get_json() == {"ticker": "AAPL", "name": "Apple Inc."}

    list_resp = client.get("/assets")
    assert list_resp.status_code == 200
    assert list_resp.get_json() == {
        "assets": [{"ticker": "AAPL", "name": "Apple Inc."}]
    }


def test_post_assets_rejects_duplicate_ticker_and_preserves_assets(client):
    client.post("/assets", json={"ticker": "AAPL", "name": "Apple Inc."})

    response = client.post("/assets", json={"ticker": "aapl", "name": "Duplicate Apple"})
    _assert_error_envelope(response, 409, "conflict")

    after = client.get("/assets")
    assert after.status_code == 200
    assert after.get_json() == {
        "assets": [{"ticker": "AAPL", "name": "Apple Inc."}]
    }


@pytest.mark.parametrize(
    "bad_payload,expected_field",
    [
        ({"ticker": "", "name": "Apple Inc."}, "ticker"),
        ({"ticker": "AAPL", "name": ""}, "name"),
        ({"ticker": "AAPL"}, "name"),
        ({"name": "Apple Inc."}, "ticker"),
        ({}, "ticker"),
    ],
)
def test_post_assets_rejects_invalid_body_identifies_field_and_preserves_assets(
    client, bad_payload, expected_field
):
    client.post("/assets", json={"ticker": "MSFT", "name": "Microsoft Corp."})

    response = client.post("/assets", json=bad_payload)
    err = _assert_error_envelope(response, 400, "validation_error")
    assert any(expected_field in detail.get("field", "") for detail in err.get("details", []))

    after = client.get("/assets")
    assert after.status_code == 200
    assert after.get_json() == {
        "assets": [{"ticker": "MSFT", "name": "Microsoft Corp."}]
    }


def test_post_and_get_portfolios_round_trip(client):
    create_resp = client.post(
        "/portfolios", json={"name": "Growth", "strategy": "Long-term tech"}
    )
    assert create_resp.status_code == 201
    assert create_resp.get_json() == {
        "name": "Growth",
        "strategy": "Long-term tech",
    }

    list_resp = client.get("/portfolios")
    assert list_resp.status_code == 200
    assert list_resp.get_json() == {
        "portfolios": [{"name": "Growth", "strategy": "Long-term tech"}]
    }


def test_post_portfolios_rejects_duplicate_name_and_preserves_list(client):
    client.post("/portfolios", json={"name": "Growth", "strategy": "Tech"})

    response = client.post("/portfolios", json={"name": "Growth", "strategy": "Other"})
    _assert_error_envelope(response, 409, "conflict")

    after = client.get("/portfolios")
    assert after.status_code == 200
    assert after.get_json() == {
        "portfolios": [{"name": "Growth", "strategy": "Tech"}]
    }


@pytest.mark.parametrize(
    "bad_payload,expected_field",
    [
        ({"name": "", "strategy": "Tech"}, "name"),
        ({"name": "Growth", "strategy": ""}, "strategy"),
        ({"name": "Growth"}, "strategy"),
        ({"strategy": "Tech"}, "name"),
        ({}, "name"),
    ],
)
def test_post_portfolios_rejects_invalid_body_identifies_field_and_preserves_list(
    client, bad_payload, expected_field
):
    response = client.post("/portfolios", json=bad_payload)
    err = _assert_error_envelope(response, 400, "validation_error")
    assert any(expected_field in detail.get("field", "") for detail in err.get("details", []))

    after = client.get("/portfolios")
    assert after.status_code == 200
    assert after.get_json() == {"portfolios": []}


def test_get_portfolio_summary_returns_valuation_and_string_fields(
    client, funded_portfolio, price_provider
):
    price_provider.set_price("AAPL", "100.0000")
    buy_resp = client.post(
        "/portfolios/Core/purchases", json={"ticker": "AAPL", "quantity": "10"}
    )
    assert buy_resp.status_code == 201

    price_provider.set_price("AAPL", "125.0000")
    response = client.get("/portfolios/Core")

    assert response.status_code == 200
    body = response.get_json()
    assert body["name"] == "Core"
    assert body["strategy"] == "Long-term growth"
    assert body["total_market_value"] == "1250.00"
    assert body["total_unrealized_gain"] == "250.00"
    assert body["totals_label"] == "all holdings"
    assert len(body["holdings"]) == 1

    holding = body["holdings"][0]
    assert holding["ticker"] == "AAPL"
    assert holding["quantity"] == "10.000000"
    assert holding["avg_cost"] == "100.000000"
    assert holding["current_price"] == "125.0000"
    assert isinstance(holding["market_value"], str)
    assert isinstance(holding["unrealized_gain"], str)
    assert Decimal(holding["market_value"]) == Decimal("1250.0000000000")
    assert Decimal(holding["unrealized_gain"]) == Decimal("250.0000000000")
    _assert_json_strings_for_financial_fields(body)


def test_get_portfolio_summary_unknown_portfolio_returns_404(client):
    response = client.get("/portfolios/DoesNotExist")
    _assert_error_envelope(response, 404, "not_found")


def test_get_portfolio_summary_handles_missing_market_price_gracefully(
    client, funded_portfolio, price_provider
):
    price_provider.set_price("AAPL", "100.0000")
    price_provider.set_price("MSFT", "200.0000")
    client.post("/portfolios/Core/purchases", json={"ticker": "AAPL", "quantity": "10"})
    client.post("/portfolios/Core/purchases", json={"ticker": "MSFT", "quantity": "2"})

    price_provider.set_price("AAPL", "120.0000")
    price_provider.set_unavailable("MSFT")

    response = client.get("/portfolios/Core")

    assert response.status_code == 200
    body = response.get_json()
    assert body["excluded_tickers"] == ["MSFT"]
    assert body["totals_label"] == "priced holdings only"
    assert body["total_market_value"] == "1200.00"
    assert body["total_unrealized_gain"] == "200.00"

    holdings_by_ticker = {item["ticker"]: item for item in body["holdings"]}
    assert holdings_by_ticker["MSFT"]["quantity"] == "2.000000"
    assert holdings_by_ticker["MSFT"]["avg_cost"] == "200.000000"
    assert holdings_by_ticker["MSFT"]["current_price"] is None
    assert holdings_by_ticker["MSFT"]["market_value"] is None
    assert holdings_by_ticker["MSFT"]["unrealized_gain"] is None


def test_delete_portfolio_rejects_active_shares_and_preserves_portfolio(
    client, funded_portfolio, price_provider
):
    price_provider.set_price("AAPL", "100.0000")
    client.post("/portfolios/Core/purchases", json={"ticker": "AAPL", "quantity": "5"})

    refused = client.delete("/portfolios/Core")
    _assert_error_envelope(refused, 422, "business_rule_violation")

    still_there = client.get("/portfolios/Core")
    assert still_there.status_code == 200


def test_delete_portfolio_succeeds_after_selling_all_shares(
    client, funded_portfolio, price_provider
):
    price_provider.set_price("AAPL", "100.0000")
    client.post("/portfolios/Core/purchases", json={"ticker": "AAPL", "quantity": "5"})

    price_provider.set_price("AAPL", "110.0000")
    sell_resp = client.post(
        "/portfolios/Core/sales", json={"ticker": "AAPL", "quantity": "5"}
    )
    assert sell_resp.status_code == 201

    deleted = client.delete("/portfolios/Core")
    assert deleted.status_code == 200
    assert deleted.get_json() == {"deleted": "Core"}

    after_delete = client.get("/portfolios/Core")
    _assert_error_envelope(after_delete, 404, "not_found")


def test_delete_portfolio_unknown_returns_404_and_preserves_existing(client):
    client.post("/portfolios", json={"name": "KeepMe", "strategy": "Value"})

    response = client.delete("/portfolios/MissingPortfolio")
    _assert_error_envelope(response, 404, "not_found")

    after = client.get("/portfolios")
    assert after.status_code == 200
    assert after.get_json() == {
        "portfolios": [{"name": "KeepMe", "strategy": "Value"}]
    }


def test_purchase_endpoint_succeeds_and_updates_cash(
    client, funded_portfolio, price_provider
):
    price_provider.set_price("AAPL", "100.0000")
    buy_resp = client.post(
        "/portfolios/Core/purchases", json={"ticker": "AAPL", "quantity": "10"}
    )
    assert buy_resp.status_code == 201
    buy_body = buy_resp.get_json()
    assert buy_body["portfolio"] == "Core"
    assert buy_body["ticker"] == "AAPL"
    assert buy_body["side"] == "BUY"
    assert buy_body["quantity"] == "10.000000"
    assert buy_body["price"] == "100.0000"
    assert buy_body["total"] == "1000.00"
    _assert_json_strings_for_financial_fields(buy_body)

    cash_resp = client.get("/cash")
    assert cash_resp.status_code == 200
    assert cash_resp.get_json() == {"cash": "9000.00"}


def test_sale_endpoint_succeeds_and_updates_cash_and_realized_gain(
    client, funded_portfolio, price_provider
):
    price_provider.set_price("AAPL", "100.0000")
    assert (
        client.post(
            "/portfolios/Core/purchases", json={"ticker": "AAPL", "quantity": "10"}
        ).status_code
        == 201
    )

    price_provider.set_price("AAPL", "120.0000")
    sell_resp = client.post(
        "/portfolios/Core/sales", json={"ticker": "AAPL", "quantity": "4"}
    )
    assert sell_resp.status_code == 201
    sell_body = sell_resp.get_json()
    assert sell_body["portfolio"] == "Core"
    assert sell_body["ticker"] == "AAPL"
    assert sell_body["side"] == "SELL"
    assert sell_body["quantity"] == "4.000000"
    assert sell_body["price"] == "120.0000"
    assert sell_body["proceeds"] == "480.00"
    assert sell_body["realized_gain"] == "80.00"
    _assert_json_strings_for_financial_fields(sell_body)

    cash_resp = client.get("/cash")
    assert cash_resp.status_code == 200
    assert cash_resp.get_json() == {"cash": "9480.00"}


@pytest.mark.parametrize(
    "url,payload,expected_status,expected_code,expected_field",
    [
        ("/portfolios/UnknownPort/purchases", {"ticker": "AAPL", "quantity": "1"}, 404, "not_found", None),
        ("/portfolios/Core/purchases", {"ticker": "NOPE", "quantity": "1"}, 404, "not_found", None),
        ("/portfolios/Core/purchases", {"ticker": "AAPL", "quantity": 1}, 400, "validation_error", "quantity"),
        ("/portfolios/Core/purchases", {"ticker": "AAPL", "quantity": "0"}, 400, "validation_error", "quantity"),
        ("/portfolios/Core/purchases", {"ticker": "AAPL", "quantity": "-3"}, 400, "validation_error", "quantity"),
    ],
)
def test_purchase_refusals_skip_price_provider_and_preserve_state(
    client, funded_portfolio, price_provider, url, payload, expected_status, expected_code, expected_field
):
    before_cash = client.get("/cash").get_json()
    before_summary = client.get("/portfolios/Core").get_json()
    before_calls = len(price_provider.calls)

    response = client.post(url, json=payload)
    err = _assert_error_envelope(response, expected_status, expected_code)
    if expected_field is not None:
        assert any(expected_field in detail.get("field", "") for detail in err.get("details", []))

    assert len(price_provider.calls) == before_calls
    assert client.get("/cash").get_json() == before_cash
    assert client.get("/portfolios/Core").get_json() == before_summary


def test_purchase_insufficient_cash_fetches_quote_once_and_preserves_state(
    client, funded_portfolio, price_provider
):
    price_provider.set_price("AAPL", "100.0000")
    before_cash = client.get("/cash").get_json()
    before_summary = client.get("/portfolios/Core").get_json()
    before_calls = len(price_provider.calls)

    response = client.post(
        "/portfolios/Core/purchases", json={"ticker": "AAPL", "quantity": "500"}
    )
    _assert_error_envelope(response, 422, "business_rule_violation")

    assert len(price_provider.calls) == before_calls + 1
    assert client.get("/cash").get_json() == before_cash
    assert client.get("/portfolios/Core").get_json() == before_summary


def test_purchase_with_unavailable_price_returns_502_and_preserves_state(
    client, funded_portfolio, price_provider
):
    price_provider.set_unavailable("AAPL")
    before_cash = client.get("/cash").get_json()
    before_summary = client.get("/portfolios/Core").get_json()

    response = client.post(
        "/portfolios/Core/purchases", json={"ticker": "AAPL", "quantity": "2"}
    )
    _assert_error_envelope(response, 502, "market_data_error")

    assert client.get("/cash").get_json() == before_cash
    assert client.get("/portfolios/Core").get_json() == before_summary


@pytest.mark.parametrize(
    "url,payload,expected_status,expected_code,expected_field",
    [
        ("/portfolios/UnknownPort/sales", {"ticker": "AAPL", "quantity": "1"}, 404, "not_found", None),
        ("/portfolios/Core/sales", {"ticker": "NOPE", "quantity": "1"}, 404, "not_found", None),
        ("/portfolios/Core/sales", {"ticker": "AAPL", "quantity": 1}, 400, "validation_error", "quantity"),
        ("/portfolios/Core/sales", {"ticker": "AAPL", "quantity": "0"}, 400, "validation_error", "quantity"),
        ("/portfolios/Core/sales", {"ticker": "AAPL", "quantity": "-2"}, 400, "validation_error", "quantity"),
        ("/portfolios/Core/sales", {"ticker": "AAPL", "quantity": "10"}, 422, "business_rule_violation", None),
    ],
)
def test_sale_refusals_skip_price_provider_and_preserve_state(
    client, funded_portfolio, price_provider, url, payload, expected_status, expected_code, expected_field
):
    price_provider.set_price("AAPL", "100.0000")
    assert (
        client.post(
            "/portfolios/Core/purchases", json={"ticker": "AAPL", "quantity": "5"}
        ).status_code
        == 201
    )

    before_cash = client.get("/cash").get_json()
    before_summary = client.get("/portfolios/Core").get_json()
    before_calls = len(price_provider.calls)

    response = client.post(url, json=payload)
    err = _assert_error_envelope(response, expected_status, expected_code)
    if expected_field is not None:
        assert any(expected_field in detail.get("field", "") for detail in err.get("details", []))

    assert len(price_provider.calls) == before_calls
    assert client.get("/cash").get_json() == before_cash
    assert client.get("/portfolios/Core").get_json() == before_summary


def test_sale_with_unavailable_price_returns_502_and_preserves_state(
    client, funded_portfolio, price_provider
):
    price_provider.set_price("AAPL", "100.0000")
    assert (
        client.post(
            "/portfolios/Core/purchases", json={"ticker": "AAPL", "quantity": "5"}
        ).status_code
        == 201
    )
    price_provider.set_unavailable("AAPL")

    before_cash = client.get("/cash").get_json()
    before_summary = client.get("/portfolios/Core").get_json()

    response = client.post(
        "/portfolios/Core/sales", json={"ticker": "AAPL", "quantity": "2"}
    )
    _assert_error_envelope(response, 502, "market_data_error")

    assert client.get("/cash").get_json() == before_cash
    assert client.get("/portfolios/Core").get_json() == before_summary


def test_malformed_json_returns_400_and_preserves_cash(client):
    client.post("/deposits", json={"amount": "100.00"})

    response = client.post(
        "/deposits",
        data='{"amount": "50.00",',
        content_type="application/json",
    )
    _assert_error_envelope(response, 400, "validation_error")

    assert client.get("/cash").get_json() == {"cash": "100.00"}


def test_unknown_url_returns_404_json(client):
    response = client.get("/nonexistent-endpoint")
    _assert_error_envelope(response, 404, "not_found")


def test_wrong_http_method_returns_405_json(client):
    response = client.delete("/cash")
    _assert_error_envelope(response, 405, "method_not_allowed")


def test_unexpected_exception_returns_generic_500_json(client, flask_app, monkeypatch):
    flask_app.config["PROPAGATE_EXCEPTIONS"] = False
    asset_service = flask_app.config["asset_service"]

    def raise_boom():
        raise RuntimeError("sensitive internal stack details")

    monkeypatch.setattr(asset_service, "list_assets", raise_boom)

    response = client.get("/assets")
    err = _assert_error_envelope(response, 500, "internal_server_error")
    assert "sensitive internal stack details" not in err["message"]

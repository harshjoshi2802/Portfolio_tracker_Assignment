from decimal import Decimal
from typing import Any
from pydantic import BaseModel, ConfigDict, Field, field_validator


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _require_string_before_decimal(value: Any, field_label: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field_label} must be provided as a string.")
    return value.strip()


class DepositRequest(_StrictModel):
    amount: Decimal = Field(..., gt=Decimal("0"))

    @field_validator("amount", mode="before")
    @classmethod
    def validate_amount_is_string(cls, value: Any) -> str:
        return _require_string_before_decimal(value, "Amount")

    @field_validator("amount")
    @classmethod
    def validate_finite_amount(cls, value: Decimal) -> Decimal:
        if not value.is_finite():
            raise ValueError("Amount must be a finite number.")
        return value


class AssetCreateRequest(_StrictModel):
    ticker: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)


class PortfolioCreateRequest(_StrictModel):
    name: str = Field(..., min_length=1)
    strategy: str = Field(..., min_length=1)


class TradeRequest(_StrictModel):
    ticker: str = Field(..., min_length=1)
    quantity: Decimal = Field(..., gt=Decimal("0"))

    @field_validator("quantity", mode="before")
    @classmethod
    def validate_quantity_is_string(cls, value: Any) -> str:
        return _require_string_before_decimal(value, "Quantity")

    @field_validator("quantity")
    @classmethod
    def validate_finite_quantity(cls, value: Decimal) -> Decimal:
        if not value.is_finite():
            raise ValueError("Quantity must be a finite number.")
        return value

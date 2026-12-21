from decimal import Decimal
class Portfolio:
    def __init__(self, name, strategy):
        self.name = name
        self.strategy = strategy
        self.positions = {}
        self.trade_history = []
        self.realized_gain = Decimal("0")

class Position:
    def __init__(self, ticker, quantity = Decimal("0"), avg_cost = Decimal("0")):
        self.ticker = ticker
        self.quantity = Decimal(quantity)
        self.avg_cost = Decimal(avg_cost)

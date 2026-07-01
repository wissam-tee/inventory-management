"""
Tests for the restocking recommendations endpoint and the create-order (submit
restocking order) endpoint.
"""
from datetime import datetime


class TestRestockingRecommendations:
    """Test suite for GET /api/restocking/recommendations."""

    def test_get_recommendations_returns_list(self, client):
        """Recommendations endpoint returns a non-empty list with the expected shape."""
        response = client.get("/api/restocking/recommendations")
        assert response.status_code == 200

        data = response.json()
        assert isinstance(data, list)
        assert len(data) > 0

        first = data[0]
        for field in (
            "id", "item_sku", "item_name", "current_demand", "forecasted_demand",
            "trend", "unit_cost", "recommended_qty", "estimated_cost",
            "warehouse", "category",
        ):
            assert field in first

    def test_recommendations_filter_by_warehouse(self, client):
        """The warehouse filter (from the global FilterBar) narrows recommendations."""
        data = client.get("/api/restocking/recommendations?warehouse=Tokyo").json()
        assert len(data) > 0
        for rec in data:
            assert rec["warehouse"] == "Tokyo"

    def test_recommendations_filter_by_category(self, client):
        """The category filter is case-insensitive and narrows recommendations."""
        data = client.get("/api/restocking/recommendations?category=sensors").json()
        assert len(data) > 0
        for rec in data:
            assert rec["category"].lower() == "sensors"

    def test_recommended_qty_and_cost_are_derived(self, client):
        """recommended_qty == demand gap (>0) and estimated_cost == qty * unit_cost."""
        data = client.get("/api/restocking/recommendations").json()

        for rec in data:
            expected_qty = rec["forecasted_demand"] - rec["current_demand"]
            assert rec["recommended_qty"] == expected_qty
            assert rec["recommended_qty"] > 0  # only restockable items are returned
            assert abs(rec["estimated_cost"] - rec["recommended_qty"] * rec["unit_cost"]) < 0.01

    def test_decreasing_item_is_excluded(self, client):
        """Items forecast to shrink (e.g. MTR-304, decreasing) are not recommended."""
        data = client.get("/api/restocking/recommendations").json()
        skus = [rec["item_sku"] for rec in data]
        assert "MTR-304" not in skus


class TestCreateOrder:
    """Test suite for POST /api/orders (submit a restocking order)."""

    def test_create_order_happy_path(self, client):
        """A valid order is created with Submitted status and a 14-day lead time."""
        payload = {"items": [{"sku": "FLT-405", "quantity": 150}, {"sku": "GSK-203", "quantity": 100}]}
        response = client.post("/api/orders", json=payload)
        assert response.status_code == 200

        order = response.json()
        assert order["status"] == "Submitted"
        assert order["order_number"].startswith("ORD-2025-")
        assert order["category"] == "Restocking"

        # Total is computed from server-side unit costs (6.25 and 8.75).
        expected_total = 150 * 6.25 + 100 * 8.75
        assert abs(order["total_value"] - expected_total) < 0.01

        # Lead time between order date and expected delivery is 14 days.
        order_date = datetime.fromisoformat(order["order_date"])
        expected_delivery = datetime.fromisoformat(order["expected_delivery"])
        assert (expected_delivery - order_date).days == 14

    def test_create_order_ignores_client_price(self, client):
        """A client-supplied price is ignored; the server uses the forecast unit_cost."""
        # Attempt to spoof a $0.01 price for a $6.25 item.
        payload = {"items": [{"sku": "FLT-405", "quantity": 100, "unit_price": 0.01}]}
        order = client.post("/api/orders", json=payload).json()
        assert order["items"][0]["unit_price"] == 6.25
        assert abs(order["total_value"] - 100 * 6.25) < 0.01

    def test_create_order_clamps_quantity(self, client):
        """Quantity above the recommended max is clamped down to the recommendation."""
        # FLT-405 recommended gap is 950 - 800 = 150.
        payload = {"items": [{"sku": "FLT-405", "quantity": 99999}]}
        order = client.post("/api/orders", json=payload).json()
        assert order["items"][0]["quantity"] == 150

    def test_create_order_unknown_sku(self, client):
        """An unknown SKU is rejected with 400."""
        response = client.post("/api/orders", json={"items": [{"sku": "NOPE-999", "quantity": 5}]})
        assert response.status_code == 400
        assert "detail" in response.json()

    def test_create_order_non_restockable_item(self, client):
        """A decreasing item clamps to 0 qty, leaving no valid items -> 400."""
        response = client.post("/api/orders", json={"items": [{"sku": "MTR-304", "quantity": 10}]})
        assert response.status_code == 400

    def test_submitted_order_appears_in_orders(self, client):
        """A submitted order shows up in GET /api/orders with Submitted status."""
        before = len([o for o in client.get("/api/orders").json() if o["status"] == "Submitted"])
        client.post("/api/orders", json={"items": [{"sku": "WDG-001", "quantity": 150}]})
        after = client.get("/api/orders").json()
        submitted = [o for o in after if o["status"] == "Submitted"]
        assert len(submitted) == before + 1

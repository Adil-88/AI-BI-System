from app import create_app, db
from app.models.activity_log import ActivityLog
from app.models.product import Product
from app.models.sale import Sale
from app.models.service import Service
from app.models.stock_movement import StockMovement
from app.models.user import User
from app.utils.auth import generate_token


def test_sale_total_includes_attached_service_price():
    """A service attached to a product line must be reflected in the
    persisted sale's total_amount, not just mentioned somewhere in a
    preview - guards against a service being silently dropped between
    propose_create_sale and the actual write (see chatbot_tools.py's
    stateful sale-draft merge).
    """
    app = create_app()
    with app.app_context():
        product = Product.query.filter(Product.stock_quantity > 0).first()
        service = Service.query.first()
        owner = User.query.filter_by(role="business_owner").first()
        assert product is not None, "test requires at least one product with stock"
        assert service is not None, "test requires at least one service in the catalog"
        assert owner is not None, "test requires a business_owner user"

        stock_before = product.stock_quantity
        token = generate_token(owner)

    client = app.test_client()
    headers = {"Authorization": f"Bearer {token}"}

    payload = {
        "items": [
            {
                "product_id": product.id,
                "quantity": 1,
                "services": [{"service_id": service.id, "quantity": 1}],
            }
        ],
        "payment_status": "paid",
        "channel": "in_store",
    }
    response = client.post("/api/sales", json=payload, headers=headers)
    assert response.status_code == 201, response.get_json()
    body = response.get_json()

    with app.app_context():
        product_price = float(Product.query.get(product.id).selling_price)
        service_price = float(Service.query.get(service.id).price)
    expected_total = round(product_price + service_price, 2)

    # The response body already carries the service nested under its
    # product line, but the assertion that actually matters is on the
    # persisted total_amount - a service could still show up in a preview
    # or response payload while never having been folded into the number
    # that's actually stored and charged.
    assert body["total_amount"] == expected_total, (
        f"persisted total_amount {body['total_amount']} does not include the service's "
        f"price (expected product {product_price} + service {service_price} = {expected_total})"
    )

    sale_id = body["id"]

    try:
        with app.app_context():
            sale = Sale.query.get(sale_id)
            assert float(sale.total_amount) == expected_total

            product_lines = [item for item in sale.sale_items if item.parent_sale_item_id is None]
            assert len(product_lines) == 1
            assert len(product_lines[0].attached_services) == 1
            assert product_lines[0].attached_services[0].service_id == service.id
            assert float(product_lines[0].attached_services[0].subtotal) == service_price
    finally:
        # This test creates a real sale, stock movement, and activity_log
        # entry - clean all three up and restore stock so repeated runs
        # stay side-effect free.
        with app.app_context():
            sale = Sale.query.get(sale_id)
            if sale:
                db.session.delete(sale)
            movement = (
                StockMovement.query.filter_by(product_id=product.id)
                .order_by(StockMovement.id.desc())
                .first()
            )
            if movement and movement.new_stock == stock_before - 1:
                db.session.delete(movement)
            log_entry = (
                ActivityLog.query.filter_by(action="sale.created")
                .order_by(ActivityLog.id.desc())
                .first()
            )
            if log_entry and f"sale #{sale_id} " in log_entry.details.lower():
                db.session.delete(log_entry)
            restored_product = Product.query.get(product.id)
            restored_product.stock_quantity = stock_before
            db.session.commit()

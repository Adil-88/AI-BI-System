from app import db


class ProductSupplier(db.Model):
    __tablename__ = "product_suppliers"

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False)
    supplier_id = db.Column(db.Integer, db.ForeignKey("suppliers.id"), nullable=False)
    cost_price = db.Column(db.Numeric(10, 2), nullable=False)

    product = db.relationship("Product")
    supplier = db.relationship("Supplier")

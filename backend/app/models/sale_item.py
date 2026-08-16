from app import db


class SaleItem(db.Model):
    __tablename__ = "sale_items"
    __table_args__ = (
        db.CheckConstraint(
            "product_id IS NOT NULL OR service_id IS NOT NULL",
            name="ck_sale_item_product_or_service",
        ),
        db.CheckConstraint(
            "parent_sale_item_id IS NULL OR service_id IS NOT NULL",
            name="ck_sale_item_parent_only_for_service",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    sale_id = db.Column(db.Integer, db.ForeignKey("sales.id"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=True)
    service_id = db.Column(db.Integer, db.ForeignKey("services.id"), nullable=True)
    # Only ever set on a service row, pointing at the product row (same
    # sale) it's attached to - a product row's own parent_sale_item_id is
    # always null. NULL on a service row means either it hasn't been
    # migrated to the nested model yet (legacy data from before this
    # column existed) or, going forward, is disallowed at the application
    # layer (see validate_and_build_sale) - every new service line must be
    # attached to a product line, never standalone.
    parent_sale_item_id = db.Column(db.Integer, db.ForeignKey("sale_items.id"), nullable=True)
    quantity = db.Column(db.Integer, nullable=False)
    unit_price = db.Column(db.Numeric(10, 2), nullable=False)
    subtotal = db.Column(db.Numeric(10, 2), nullable=False)

    sale = db.relationship("Sale", back_populates="sale_items")
    product = db.relationship("Product", back_populates="sale_items")
    service = db.relationship("Service", back_populates="sale_items")
    attached_services = db.relationship(
        "SaleItem",
        back_populates="parent_line",
        cascade="all, delete-orphan",
    )
    parent_line = db.relationship("SaleItem", back_populates="attached_services", remote_side=[id])
    returns = db.relationship("SaleItemReturn", back_populates="sale_item", cascade="all, delete-orphan")

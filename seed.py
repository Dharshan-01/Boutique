import json
import uuid
from datetime import datetime, timedelta

from database import (
    Boutique,
    Category,
    Product,
    Order,
    Coupon,
    User,
    MeasurementProfile,
    SessionLocal,
    DEFAULT_THEME,
    ensure_schema,
)
from auth import hash_password


def run_seed_and_migration():
    """Ensure DB schema and seed the default demonstration boutique."""
    ensure_schema()

    with SessionLocal() as db:
        # 1. Ensure default demonstration boutique exists
        demo = db.query(Boutique).filter(Boutique.slug == "lumiere-atelier").first()
        if not demo:
            # Make sure no other boutique is marked default
            db.query(Boutique).update({Boutique.is_default: False})
            demo = Boutique(
                slug="lumiere-atelier",
                name="Lumière Atelier",
                tagline="Curated Couture & Bespoke Tailoring",
                logo_url="/static/images/demo/logo.svg",
                favicon_url="/static/images/demo/favicon.svg",
                hero_image_url="/static/images/demo/hero-banner.jpg",
                size_chart_url="/static/images/demo/size-chart.svg",
                **DEFAULT_THEME,
                announcement_text="Complimentary Custom Tailoring on Every Order · Free Shipping Above ₹2,999",
                promo_banner_text="New Season Showcase · Enjoy 10% Off Your First Order with Code WELCOME10",
                hero_badge="Curated Season Edit",
                hero_title="Every silhouette, tailored for your radiance.",
                hero_subtitle="Discover handcrafted ethnic wear, modern western silhouettes, designer couture, kidswear, and artisanal accessories crafted for timeless elegance.",
                hero_cta_text="Explore Collections",
                bespoke_title="Bespoke Tailoring",
                bespoke_description="True luxury lies in the perfect fit. Select a standard size or share your exact measurements and alteration preferences, and our master tailors will craft each piece to your silhouette.",
                about_title="Our Atelier Story",
                about_text="Lumière Atelier is a modern multi-category boutique celebrating slow craftsmanship, refined textiles, and custom-fitted silhouettes for every occasion.",
                contact_email="concierge@lumiereatelier.com",
                contact_phone="+91 98400 12345",
                whatsapp_number="919840012345",
                working_hours="Monday – Saturday · 10:00 AM – 8:00 PM IST",
                store_address="24 Heritage Courtyard, Indiranagar, Bengaluru 560038",
                instagram_url="https://instagram.com",
                facebook_url="https://facebook.com",
                pinterest_url="https://pinterest.com",
                currency_symbol="₹",
                shipping_fee=60.0,
                free_shipping_threshold=2999.0,
                is_default=True,
                is_active=True,
            )
            db.add(demo)
            db.commit()
            db.refresh(demo)
        else:
            # Ensure at least one boutique is default
            if not db.query(Boutique).filter(Boutique.is_default.is_(True)).first():
                demo.is_default = True
                db.commit()

        # 3. Seed realistic categories for demo boutique
        if db.query(Category).filter(Category.boutique_id == demo.id).count() == 0:
            demo_categories = [
                Category(
                    boutique_id=demo.id,
                    name="Ethnic Wear",
                    image_url="/static/images/demo/ethnic-plum-kurta.jpg",
                    description="Handloom silk kurtas, embroidered anarkalis & festive ensembles.",
                    display_order=1,
                ),
                Category(
                    boutique_id=demo.id,
                    name="Western Wear",
                    image_url="/static/images/demo/western-wrap-dress.jpg",
                    description="Tailored wrap dresses, satin midis & contemporary separates.",
                    display_order=2,
                ),
                Category(
                    boutique_id=demo.id,
                    name="Designer Wear",
                    image_url="/static/images/demo/designer-organza-gown.jpg",
                    description="Signature couture lehengas, organza gowns & eveningwear.",
                    display_order=3,
                ),
                Category(
                    boutique_id=demo.id,
                    name="Kidswear",
                    image_url="/static/images/demo/kidswear-velvet-frock.jpg",
                    description="Soft velvet frocks & celebratory outfits for little ones.",
                    display_order=4,
                ),
                Category(
                    boutique_id=demo.id,
                    name="Accessories",
                    image_url="/static/images/demo/accessories-clutch.jpg",
                    description="Embroidered clutches, pearl accents & artisan finishing touches.",
                    display_order=5,
                ),
            ]
            db.add_all(demo_categories)
            db.commit()

        # 4. Seed realistic sample products for demo boutique
        if db.query(Product).filter(Product.boutique_id == demo.id).count() == 0:
            demo_products = [
                Product(
                    boutique_id=demo.id,
                    name="Plum Silk Zari Kurta Set",
                    category="Ethnic Wear",
                    price=2890.0,
                    image_url="/static/images/demo/ethnic-plum-kurta.jpg",
                    extra_images_json=json.dumps(["/static/images/demo/designer-organza-gown.jpg"]),
                    sizes_json=json.dumps({"XS": 4, "S": 6, "M": 8, "L": 5, "XL": 3, "XXL": 2}),
                    in_stock=28,
                    description="Crafted in breathable mulberry silk blend with delicate gold zari neckline embroidery and matching organza dupatta.\n\nMaterial: Pure Silk Blend\nLength: 45 inches (customisable)\nModel Wearing: Size M",
                    alterations_json=json.dumps(["lining", "feeding_zip", "length_48", "length_50"]),
                    is_featured=True,
                    is_new_arrival=True,
                ),
                Product(
                    boutique_id=demo.id,
                    name="Champagne Satin Wrap Midi Dress",
                    category="Western Wear",
                    price=2450.0,
                    image_url="/static/images/demo/western-wrap-dress.jpg",
                    extra_images_json=json.dumps([]),
                    sizes_json=json.dumps({"XS": 3, "S": 5, "M": 7, "L": 4, "XL": 2, "XXL": 0}),
                    in_stock=21,
                    description="Fluid champagne-rose satin wrap silhouette with tailored waist tie and soft-drape sleeves for effortless day-to-evening dressing.\n\nMaterial: Matte Crêpe Satin\nLength: 46 inches",
                    alterations_json=json.dumps(["lining", "length_48"]),
                    is_featured=True,
                    is_new_arrival=False,
                ),
                Product(
                    boutique_id=demo.id,
                    name="Rosewater Pearl Organza Couture Gown",
                    category="Designer Wear",
                    price=6490.0,
                    image_url="/static/images/demo/designer-organza-gown.jpg",
                    extra_images_json=json.dumps(["/static/images/demo/ethnic-plum-kurta.jpg"]),
                    sizes_json=json.dumps({"XS": 2, "S": 3, "M": 4, "L": 3, "XL": 2, "XXL": 1}),
                    in_stock=15,
                    description="Hand-embellished dusty rose silk organza couture gown featuring tonal pearl work and layered flared skirt.\n\nMaterial: Silk Organza with Mulmul Lining\nComplimentary custom bodice fit included.",
                    alterations_json=json.dumps(["lining", "center_zip", "length_50"]),
                    is_featured=True,
                    is_new_arrival=True,
                ),
                Product(
                    boutique_id=demo.id,
                    name="Dusty Rose Velvet Heirloom Frock",
                    category="Kidswear",
                    price=1790.0,
                    image_url="/static/images/demo/kidswear-velvet-frock.jpg",
                    extra_images_json=json.dumps([]),
                    sizes_json=json.dumps({"XS": 5, "S": 6, "M": 5, "L": 4, "XL": 2, "XXL": 0}),
                    in_stock=22,
                    description="Plush micro-velvet festive frock lined with ultra-soft organic cotton for all-day comfort at celebrations.\n\nMaterial: Silk Velvet & Cotton Lining\nGentle gold threadwork along hem.",
                    alterations_json=json.dumps(["lining", "length_46"]),
                    is_featured=False,
                    is_new_arrival=True,
                ),
                Product(
                    boutique_id=demo.id,
                    name="Velvet Atelier Clutch & Pearl Drops",
                    category="Accessories",
                    price=1290.0,
                    image_url="/static/images/demo/accessories-clutch.jpg",
                    extra_images_json=json.dumps([]),
                    sizes_json=json.dumps({"XS": 0, "S": 0, "M": 10, "L": 0, "XL": 0, "XXL": 0}),
                    in_stock=10,
                    description="Hand-finished plum velvet evening clutch with antique brass clasp, paired with freshwater pearl drop accents.\n\nIncludes detachable gold chain strap.",
                    alterations_json=json.dumps([]),
                    is_featured=True,
                    is_new_arrival=True,
                ),
                Product(
                    boutique_id=demo.id,
                    name="Ivory & Gold Pleated Anarkali",
                    category="Ethnic Wear",
                    price=3490.0,
                    image_url="/static/images/demo/designer-organza-gown.jpg",
                    extra_images_json=json.dumps(["/static/images/demo/ethnic-plum-kurta.jpg"]),
                    sizes_json=json.dumps({"XS": 2, "S": 4, "M": 5, "L": 4, "XL": 2, "XXL": 1}),
                    in_stock=18,
                    description="Floor-grazing kalidar silhouette with subtle champagne border and detachable waist belt.\n\nMaterial: Chanderi Silk\nNursing-friendly zip option available.",
                    alterations_json=json.dumps(["lining", "feeding_zip", "double_zip", "length_48", "length_50"]),
                    is_featured=False,
                    is_new_arrival=True,
                ),
            ]
            db.add_all(demo_products)
            db.commit()

        # 5. Seed sample coupons for demo boutique
        if db.query(Coupon).filter(Coupon.boutique_id == demo.id).count() == 0:
            db.add_all([
                Coupon(
                    boutique_id=demo.id,
                    code="WELCOME10",
                    discount_type="percent",
                    discount_value=10.0,
                    min_order_amount=999.0,
                    max_uses=0,
                    expires_at=datetime.utcnow() + timedelta(days=365),
                    is_active=True,
                ),
                Coupon(
                    boutique_id=demo.id,
                    code="ATELIER500",
                    discount_type="flat",
                    discount_value=500.0,
                    min_order_amount=2500.0,
                    max_uses=100,
                    expires_at=datetime.utcnow() + timedelta(days=180),
                    is_active=True,
                ),
            ])
            db.commit()

        # 6. Seed demo admin, superadmin, and customer accounts
        if not db.query(User).filter(User.email == "admin@lumiereatelier.com").first():
            db.add(
                User(
                    id=str(uuid.uuid4()),
                    boutique_id=demo.id,
                    name="Atelier Admin",
                    email="admin@lumiereatelier.com",
                    phone="+919840012345",
                    password=hash_password("Admin@123"),
                    role="admin",
                )
            )
            db.commit()

        if not db.query(User).filter(User.email == "owner@atelierplatform.com").first():
            db.add(
                User(
                    id=str(uuid.uuid4()),
                    boutique_id=None,
                    name="Platform Owner",
                    email="owner@atelierplatform.com",
                    phone=None,
                    password=hash_password("Platform@123"),
                    role="superadmin",
                )
            )
            db.commit()

        customer = db.query(User).filter(User.email == "claire@example.com").first()
        if not customer:
            customer = User(
                id=str(uuid.uuid4()),
                boutique_id=demo.id,
                name="Claire Laurent",
                email="claire@example.com",
                phone="+919840099999",
                password=hash_password("Customer@123"),
                role="customer",
            )
            db.add(customer)
            db.commit()
            db.refresh(customer)

        if db.query(MeasurementProfile).filter(MeasurementProfile.user_id == customer.id).count() == 0:
            db.add(
                MeasurementProfile(
                    id=str(uuid.uuid4()),
                    user_id=customer.id,
                    profile_name="Standard Festive Fit",
                    bust=36.0,
                    waist=29.5,
                    hips=39.0,
                    length=46.0,
                    notes="Slightly relaxed sleeve opening, 46 inch dress length.",
                )
            )
            db.commit()


if __name__ == "__main__":
    run_seed_and_migration()
    print("Seed and migration completed.")

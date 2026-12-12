import os
import json
from datetime import datetime
from dotenv import load_dotenv
from sqlalchemy import (
    create_engine,
    Column,
    Integer,
    String,
    Float,
    Text,
    Boolean,
    DateTime,
    text,
)
from sqlalchemy.orm import sessionmaker, declarative_base

# Load environment variables from .env
load_dotenv()

# Fetch the URL, default to local sqlite if not found
DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///./boutique.db")

if DATABASE_URL.startswith("sqlite"):
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
else:
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

DEFAULT_THEME = {
    "primary_color": "#6C3B5D",     # Elegant Plum
    "secondary_color": "#C69C6D",   # Champagne Gold
    "accent_color": "#D9A5B3",      # Dusty Rose
    "bg_color": "#FFF9F6",          # Warm Ivory
    "surface_color": "#FFFFFF",     # White
    "text_color": "#30242C",        # Deep Charcoal
    "muted_color": "#887984",       # Muted Mauve
}


class Boutique(Base):
    __tablename__ = "boutiques"

    id = Column(Integer, primary_key=True, index=True)
    slug = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, nullable=False)
    tagline = Column(String, default="Curated Couture & Bespoke Tailoring")

    # Media
    logo_url = Column(String, default="/static/images/demo/logo.svg")
    favicon_url = Column(String, default="/static/images/demo/favicon.svg")
    hero_image_url = Column(String, default="/static/images/demo/hero-banner.png")
    size_chart_url = Column(String, default="")

    # Theme Colors
    primary_color = Column(String, default=DEFAULT_THEME["primary_color"])
    secondary_color = Column(String, default=DEFAULT_THEME["secondary_color"])
    accent_color = Column(String, default=DEFAULT_THEME["accent_color"])
    bg_color = Column(String, default=DEFAULT_THEME["bg_color"])
    surface_color = Column(String, default=DEFAULT_THEME["surface_color"])
    text_color = Column(String, default=DEFAULT_THEME["text_color"])
    muted_color = Column(String, default=DEFAULT_THEME["muted_color"])

    # Storefront Banners & Content
    announcement_text = Column(
        String,
        default="Complimentary Custom Tailoring on Every Order · Free Shipping Above ₹2,999",
    )
    promo_banner_text = Column(
        String,
        default="Seasonal Atelier Offer — Use code WELCOME10 for 10% off your first bespoke order",
    )
    hero_badge = Column(String, default="Curated Season Edit")
    hero_title = Column(String, default="Every silhouette, tailored for your radiance.")
    hero_subtitle = Column(
        Text,
        default="Discover handcrafted ethnic wear, modern western silhouettes, designer couture, kidswear, and artisanal accessories tailored to your exact measurements.",
    )
    hero_cta_text = Column(String, default="Explore Collections")

    bespoke_title = Column(String, default="Bespoke Tailoring")
    bespoke_description = Column(
        Text,
        default="True luxury lies in the perfect fit. Choose a standard size or share your unique measurements and alteration preferences, and our master artisans will craft a garment tailored to your silhouette.",
    )

    about_title = Column(String, default="Our Atelier Story")
    about_text = Column(
        Text,
        default="Founded as a modern fashion house celebrating craftsmanship and personal expression, our boutique brings together timeless textiles, contemporary silhouettes, and made-to-measure tailoring.",
    )

    # Contact & Social
    contact_email = Column(String, default="concierge@lumiereatelier.com")
    contact_phone = Column(String, default="+91 98400 12345")
    whatsapp_number = Column(String, default="919840012345")
    working_hours = Column(String, default="Monday – Saturday · 10:00 AM – 8:00 PM")
    store_address = Column(
        Text,
        default="24 Heritage Courtyard, Indiranagar, Bengaluru 560038",
    )
    instagram_url = Column(String, default="https://instagram.com")
    facebook_url = Column(String, default="https://facebook.com")
    pinterest_url = Column(String, default="")

    # Shipping & Policies
    currency_symbol = Column(String, default="₹")
    shipping_fee = Column(Float, default=60.0)
    free_shipping_threshold = Column(Float, default=2999.0)
    shipping_policy = Column(
        Text,
        default="Standard dispatch within 2–4 business days for ready-to-wear pieces and 5–7 business days for bespoke tailored orders. Complimentary shipping applies on orders above ₹2,999.",
    )
    return_policy = Column(
        Text,
        default="Unworn ready-to-wear garments with original tags may be exchanged within 7 days of delivery. Custom-tailored and altered orders are eligible for complimentary fit refinements.",
    )
    size_guide_faq = Column(
        Text,
        default="Measure around the fullest part of your bust, the narrowest part of your waist, and the widest part of your hips. If you are between sizes, choose the larger size or include exact measurements in the Bespoke Adjustments field.",
    )

    is_default = Column(Boolean, default=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class Category(Base):
    __tablename__ = "categories"

    id = Column(Integer, primary_key=True, index=True)
    boutique_id = Column(Integer, index=True, nullable=True)
    name = Column(String, index=True, nullable=False)
    image_url = Column(String, default="")
    description = Column(String, default="")
    display_order = Column(Integer, default=0)


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True)
    boutique_id = Column(Integer, index=True, nullable=True)
    name = Column(String, index=True, nullable=False)
    category = Column(String, index=True, nullable=False)
    price = Column(Float, nullable=False)
    image_url = Column(String, default="")
    extra_images_json = Column(String, default="[]")
    sizes_json = Column(String, default="{}")
    in_stock = Column(Integer, default=10)
    description = Column(Text, default="")
    alterations_json = Column(String, default="[]")
    is_featured = Column(Boolean, default=False)
    is_new_arrival = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, index=True)
    boutique_id = Column(Integer, index=True, nullable=True)
    user_id = Column(String, index=True, nullable=True)
    customer_name = Column(String, nullable=False)
    customer_email = Column(String, default="")
    address = Column(String, nullable=False)
    phone = Column(String, nullable=False)
    subtotal = Column(Float, default=0.0)
    shipping_fee = Column(Float, default=0.0)
    discount_amount = Column(Float, default=0.0)
    coupon_code = Column(String, default="")
    total_price = Column(Float, nullable=False)
    payment_method = Column(String, default="Online Payment")
    items_json = Column(String, default="[]")
    status = Column(String, default="Pending")
    created_at = Column(DateTime, default=datetime.utcnow)


class Coupon(Base):
    __tablename__ = "coupons"

    id = Column(Integer, primary_key=True, index=True)
    boutique_id = Column(Integer, index=True, nullable=False)
    code = Column(String, index=True, nullable=False)
    discount_type = Column(String, default="percent")  # 'percent' or 'flat'
    discount_value = Column(Float, nullable=False)
    min_order_amount = Column(Float, default=0.0)
    max_uses = Column(Integer, default=0)  # 0 = unlimited
    uses_count = Column(Integer, default=0)
    expires_at = Column(DateTime, nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class User(Base):
    __tablename__ = "users"

    id = Column(String, primary_key=True, index=True)
    boutique_id = Column(Integer, index=True, nullable=True)
    name = Column(String, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    phone = Column(String, nullable=True)
    password = Column(String, nullable=False)
    role = Column(String, default="customer")  # 'customer', 'admin', 'superadmin'
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class MeasurementProfile(Base):
    __tablename__ = "measurement_profiles"

    id = Column(String, primary_key=True, index=True)
    user_id = Column(String, index=True, nullable=False)
    profile_name = Column(String, nullable=False)
    bust = Column(Float, nullable=True)
    waist = Column(Float, nullable=True)
    hips = Column(Float, nullable=True)
    length = Column(Float, nullable=True)
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


def ensure_schema():
    """Create missing tables and safely add new columns on existing deployments."""
    Base.metadata.create_all(bind=engine)

    is_pg = not str(engine.url).startswith("sqlite")
    if_not = "IF NOT EXISTS " if is_pg else ""
    bool_false = "FALSE" if is_pg else "0"
    ts_now = "CURRENT_TIMESTAMP"

    alter_statements = [
        # categories
        f"ALTER TABLE categories ADD COLUMN {if_not}boutique_id INTEGER;",
        f"ALTER TABLE categories ADD COLUMN {if_not}description VARCHAR DEFAULT '';",
        f"ALTER TABLE categories ADD COLUMN {if_not}display_order INTEGER DEFAULT 0;",
        # products
        f"ALTER TABLE products ADD COLUMN {if_not}boutique_id INTEGER;",
        f"ALTER TABLE products ADD COLUMN {if_not}in_stock INTEGER DEFAULT 10;",
        f"ALTER TABLE products ADD COLUMN {if_not}extra_images_json VARCHAR DEFAULT '[]';",
        f"ALTER TABLE products ADD COLUMN {if_not}sizes_json VARCHAR DEFAULT '{{}}';",
        f"ALTER TABLE products ADD COLUMN {if_not}description TEXT DEFAULT '';",
        f"ALTER TABLE products ADD COLUMN {if_not}alterations_json VARCHAR DEFAULT '[]';",
        f"ALTER TABLE products ADD COLUMN {if_not}is_featured BOOLEAN DEFAULT {bool_false};",
        f"ALTER TABLE products ADD COLUMN {if_not}is_new_arrival BOOLEAN DEFAULT {bool_false};",
        f"ALTER TABLE products ADD COLUMN {if_not}created_at TIMESTAMP DEFAULT {ts_now};",
        # orders
        f"ALTER TABLE orders ADD COLUMN {if_not}boutique_id INTEGER;",
        f"ALTER TABLE orders ADD COLUMN {if_not}user_id VARCHAR;",
        f"ALTER TABLE orders ADD COLUMN {if_not}customer_email VARCHAR DEFAULT '';",
        f"ALTER TABLE orders ADD COLUMN {if_not}subtotal FLOAT DEFAULT 0;",
        f"ALTER TABLE orders ADD COLUMN {if_not}shipping_fee FLOAT DEFAULT 0;",
        f"ALTER TABLE orders ADD COLUMN {if_not}discount_amount FLOAT DEFAULT 0;",
        f"ALTER TABLE orders ADD COLUMN {if_not}coupon_code VARCHAR DEFAULT '';",
        f"ALTER TABLE orders ADD COLUMN {if_not}payment_method VARCHAR DEFAULT 'Online Payment';",
        f"ALTER TABLE orders ADD COLUMN {if_not}created_at TIMESTAMP DEFAULT {ts_now};",
        # users
        f"ALTER TABLE users ADD COLUMN {if_not}boutique_id INTEGER;",
    ]

    with engine.begin() as conn:
        for ddl in alter_statements:
            try:
                conn.execute(text(ddl))
            except Exception:
                pass

        # Drop legacy global unique constraint/index on categories.name so each boutique can own its category names
        if is_pg:
            for stmt in [
                "ALTER TABLE categories DROP CONSTRAINT IF EXISTS categories_name_key;",
                "DROP INDEX IF EXISTS categories_name_key;",
                "DROP INDEX IF EXISTS ix_categories_name;",
                "CREATE INDEX IF NOT EXISTS ix_categories_name ON categories (name);",
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_categories_boutique_name ON categories (boutique_id, name);",
            ]:
                try:
                    conn.execute(text(stmt))
                except Exception:
                    pass
        else:
            # SQLite: ensure composite index if possible
            try:
                conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS ix_categories_boutique_name ON categories (boutique_id, name);"
                    )
                )
            except Exception:
                pass

import json
import re
import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func

from database import (
    Boutique,
    Category,
    Coupon,
    DEFAULT_THEME,
    MeasurementProfile,
    Order,
    Product,
    SessionLocal,
    User,
)
from auth import (
    ADMIN_COOKIE,
    CUSTOMER_COOKIE,
    SESSION_MAX_AGE,
    create_session_token,
    get_current_admin,
    get_current_customer,
    hash_password,
    verify_password,
)
from seed import run_seed_and_migration

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_ROOT = BASE_DIR / "static" / "uploads"
UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)

ALTERATION_MAP = {
    "lining": ("Lining (Add on)", "Lining", 100),
    "feeding_zip": ("Feeding Zip (Add on)", "Feeding Zip", 120),
    "double_zip": ("Feeding Zip (Add on)", "Double Zip", 120),
    "center_zip": ("Feeding Zip (Add on)", "Center Zip", 100),
    "length_46": ("Length (Add on)", "46 inch", 50),
    "length_48": ("Length (Add on)", "48 inch", 80),
    "length_50": ("Length (Add on)", "50 inch", 100),
}

VALID_SIZES = ("XS", "S", "M", "L", "XL", "XXL")

# Ensure schema & seed/migration on startup
run_seed_and_migration()

app = FastAPI(title="Atelier Multi-Boutique E-Commerce Platform")
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")
    return slug or f"boutique-{uuid.uuid4().hex[:6]}"


def _save_upload(upload: Optional[UploadFile], boutique_slug: str) -> Optional[str]:
    if not upload or not upload.filename:
        return None
    safe_name = Path(upload.filename).name
    if not safe_name:
        return None
    target_dir = UPLOAD_ROOT / boutique_slug
    target_dir.mkdir(parents=True, exist_ok=True)
    unique_name = f"{uuid.uuid4().hex[:8]}_{safe_name}"
    file_path = target_dir / unique_name
    with open(file_path, "wb+") as f:
        shutil.copyfileobj(upload.file, f)
    return f"/static/uploads/{boutique_slug}/{unique_name}"


def _resolve_boutique(request: Request, db):
    """Resolve the active boutique from /b/{slug} path prefix or default boutique."""
    path_slug = request.path_params.get("boutique_slug")
    if path_slug:
        boutique = (
            db.query(Boutique)
            .filter(Boutique.slug == path_slug, Boutique.is_active.is_(True))
            .first()
        )
        if not boutique:
            raise HTTPException(status_code=404, detail="Boutique not found")
        return boutique, f"/b/{boutique.slug}"

    query_slug = request.query_params.get("boutique")
    if query_slug:
        boutique = (
            db.query(Boutique)
            .filter(Boutique.slug == query_slug, Boutique.is_active.is_(True))
            .first()
        )
        if boutique:
            return boutique, f"/b/{boutique.slug}"

    boutique = (
        db.query(Boutique)
        .filter(Boutique.is_default.is_(True), Boutique.is_active.is_(True))
        .first()
    )
    if not boutique:
        boutique = db.query(Boutique).filter(Boutique.is_active.is_(True)).order_by(Boutique.id.asc()).first()
    if not boutique:
        raise HTTPException(status_code=500, detail="No active boutique configured")
    return boutique, ""


def _parse_sizes(sizes_json: Optional[str]) -> dict:
    default = {s: 0 for s in VALID_SIZES}
    if not sizes_json or sizes_json == "{}":
        return default
    try:
        parsed = json.loads(sizes_json)
        if isinstance(parsed, dict) and parsed:
            return {s: int(parsed.get(s, 0) or 0) for s in VALID_SIZES}
    except Exception:
        pass
    return default


def _parse_json_list(raw: Optional[str]) -> list:
    if not raw:
        return []
    try:
        val = json.loads(raw)
        return val if isinstance(val, list) else []
    except Exception:
        return []


def _base_context(request: Request, boutique: Boutique, base_path: str, customer: Optional[User] = None):
    return {
        "request": request,
        "boutique": boutique,
        "base_path": base_path,
        "logo_url": boutique.logo_url or "/static/images/demo/logo.svg",
        "favicon_url": boutique.favicon_url or "/static/images/demo/favicon.svg",
        "size_chart_url": boutique.size_chart_url or "/static/images/demo/size-chart.svg",
        "customer": customer,
        "currency": boutique.currency_symbol or "₹",
    }


def _evaluate_coupon(db, boutique_id: int, code: str, subtotal: float):
    clean_code = (code or "").strip().upper()
    if not clean_code:
        return None, 0.0, "Please enter a coupon code."

    coupon = (
        db.query(Coupon)
        .filter(
            Coupon.boutique_id == boutique_id,
            func.upper(Coupon.code) == clean_code,
            Coupon.is_active.is_(True),
        )
        .first()
    )
    if not coupon:
        return None, 0.0, "Invalid or inactive coupon code."

    if coupon.expires_at and coupon.expires_at < datetime.utcnow():
        return None, 0.0, "This coupon has expired."

    if coupon.max_uses and coupon.max_uses > 0 and (coupon.uses_count or 0) >= coupon.max_uses:
        return None, 0.0, "This coupon has reached its usage limit."

    if subtotal < (coupon.min_order_amount or 0):
        return None, 0.0, f"Minimum order of ₹{int(coupon.min_order_amount)} required for this coupon."

    if coupon.discount_type == "percent":
        discount = round(subtotal * (float(coupon.discount_value) / 100.0), 2)
    else:
        discount = round(min(float(coupon.discount_value), subtotal), 2)

    return coupon, discount, f"Coupon {coupon.code} applied! You save ₹{discount:,.2f}."


store_router = APIRouter()


# ---------------------------------------------------------------------------
# 1. STOREFRONT ROUTES
# ---------------------------------------------------------------------------

@store_router.get("/", response_class=HTMLResponse)
async def read_home(request: Request):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        customer = get_current_customer(request, boutique.id)
        categories = (
            db.query(Category)
            .filter(Category.boutique_id == boutique.id)
            .order_by(Category.display_order.asc(), Category.id.asc())
            .all()
        )
        featured_products = (
            db.query(Product)
            .filter(Product.boutique_id == boutique.id, Product.is_featured.is_(True))
            .order_by(Product.id.desc())
            .limit(8)
            .all()
        )
        new_arrivals = (
            db.query(Product)
            .filter(Product.boutique_id == boutique.id, Product.is_new_arrival.is_(True))
            .order_by(Product.id.desc())
            .limit(8)
            .all()
        )
        if not featured_products:
            featured_products = (
                db.query(Product)
                .filter(Product.boutique_id == boutique.id)
                .order_by(Product.id.desc())
                .limit(4)
                .all()
            )
        if not new_arrivals:
            new_arrivals = featured_products[:4]

        ctx = _base_context(request, boutique, base_path, customer)
        ctx.update({
            "categories": categories,
            "featured_products": featured_products,
            "new_arrivals": new_arrivals,
        })
        return templates.TemplateResponse(request, "index.html", ctx)


@store_router.get("/shop", response_class=HTMLResponse)
async def browse_shop(
    request: Request,
    q: str = "",
    category: str = "",
    sort: str = "newest",
    tag: str = "",
):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        customer = get_current_customer(request, boutique.id)
        categories = (
            db.query(Category)
            .filter(Category.boutique_id == boutique.id)
            .order_by(Category.display_order.asc(), Category.id.asc())
            .all()
        )

        query = db.query(Product).filter(Product.boutique_id == boutique.id)
        if category:
            query = query.filter(Product.category == category)
        if q:
            query = query.filter(
                Product.name.ilike(f"%{q}%")
                | Product.category.ilike(f"%{q}%")
                | Product.description.ilike(f"%{q}%")
            )
        if tag == "featured":
            query = query.filter(Product.is_featured.is_(True))
        elif tag == "new":
            query = query.filter(Product.is_new_arrival.is_(True))
        elif tag == "instock":
            query = query.filter(Product.in_stock > 0)

        if sort == "price_asc":
            query = query.order_by(Product.price.asc())
        elif sort == "price_desc":
            query = query.order_by(Product.price.desc())
        else:
            query = query.order_by(Product.id.desc())

        products = query.all()
        ctx = _base_context(request, boutique, base_path, customer)
        ctx.update({
            "query": q,
            "selected_category": category,
            "sort": sort,
            "tag": tag,
            "categories": categories,
            "products": products,
        })
        return templates.TemplateResponse(request, "search.html", ctx)


@store_router.get("/category/{category_name}", response_class=HTMLResponse)
async def read_category(
    request: Request,
    category_name: str,
    sort: str = "newest",
    q: str = "",
    in_stock: str = "",
):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        customer = get_current_customer(request, boutique.id)
        categories = (
            db.query(Category)
            .filter(Category.boutique_id == boutique.id)
            .order_by(Category.display_order.asc(), Category.id.asc())
            .all()
        )

        query = db.query(Product).filter(
            Product.boutique_id == boutique.id, Product.category == category_name
        )
        if q:
            query = query.filter(Product.name.ilike(f"%{q}%"))
        if in_stock == "1":
            query = query.filter(Product.in_stock > 0)

        if sort == "price_asc":
            query = query.order_by(Product.price.asc())
        elif sort == "price_desc":
            query = query.order_by(Product.price.desc())
        else:
            query = query.order_by(Product.id.desc())

        products = query.all()
        ctx = _base_context(request, boutique, base_path, customer)
        ctx.update({
            "category_name": category_name,
            "categories": categories,
            "products": products,
            "sort": sort,
            "q": q,
            "in_stock": in_stock,
        })
        return templates.TemplateResponse(request, "category.html", ctx)


@store_router.get("/product/{product_id}", response_class=HTMLResponse)
async def read_product(request: Request, product_id: int):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        customer = get_current_customer(request, boutique.id)
        product = (
            db.query(Product)
            .filter(Product.id == product_id, Product.boutique_id == boutique.id)
            .first()
        )
        if not product:
            return RedirectResponse(url=f"{base_path or '/'}", status_code=303)

        sizes = _parse_sizes(product.sizes_json)
        enabled_alterations = _parse_json_list(product.alterations_json)
        related_products = (
            db.query(Product)
            .filter(
                Product.boutique_id == boutique.id,
                Product.id != product.id,
            )
            .order_by((Product.category == product.category).desc(), Product.id.desc())
            .limit(4)
            .all()
        )

        measurement_profiles = []
        if customer:
            measurement_profiles = (
                db.query(MeasurementProfile)
                .filter(MeasurementProfile.user_id == customer.id)
                .order_by(MeasurementProfile.created_at.desc())
                .all()
            )

        ctx = _base_context(request, boutique, base_path, customer)
        ctx.update({
            "product": product,
            "sizes": sizes,
            "enabled_alterations": enabled_alterations,
            "alteration_map": ALTERATION_MAP,
            "related_products": related_products,
            "measurement_profiles": measurement_profiles,
            "size_chart_exists": True,
        })
        return templates.TemplateResponse(request, "product.html", ctx)


@store_router.get("/search", response_class=HTMLResponse)
async def search_products(
    request: Request,
    q: str = "",
    category: str = "",
    sort: str = "newest",
    tag: str = "",
):
    return await browse_shop(request, q=q, category=category, sort=sort, tag=tag)


@store_router.get("/checkout", response_class=HTMLResponse)
async def checkout_page(request: Request):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        customer = get_current_customer(request, boutique.id)
        ctx = _base_context(request, boutique, base_path, customer)
        return templates.TemplateResponse(request, "checkout.html", ctx)


@store_router.post("/api/validate-coupon")
async def validate_coupon_api(request: Request, payload: dict):
    with SessionLocal() as db:
        boutique, _ = _resolve_boutique(request, db)
        code = str(payload.get("code") or "")
        subtotal = float(payload.get("subtotal") or 0)
        coupon, discount, message = _evaluate_coupon(db, boutique.id, code, subtotal)
        return {
            "valid": coupon is not None,
            "code": coupon.code if coupon else "",
            "discount_amount": discount,
            "message": message,
        }


@store_router.post("/create-order")
async def create_order(request: Request, order_data: dict):
    with SessionLocal() as db:
        boutique, _ = _resolve_boutique(request, db)
        customer = get_current_customer(request, boutique.id)

        name = (order_data.get("name") or "").strip()
        phone = (order_data.get("phone") or "").strip()
        address = (order_data.get("address") or "").strip()
        email = (order_data.get("email") or (customer.email if customer else "")).strip()
        payment_method = (order_data.get("payment_method") or "Online Payment").strip()
        coupon_code = (order_data.get("coupon_code") or "").strip()
        items = order_data.get("items") or []

        if not name or not phone or not address:
            return JSONResponse(
                {"status": "error", "message": "Name, phone, and address are required."},
                status_code=400,
            )
        if not isinstance(items, list) or len(items) == 0:
            return JSONResponse(
                {"status": "error", "message": "Your bag is empty."},
                status_code=400,
            )

        try:
            computed_subtotal = 0.0
            normalized_items = []
            products_to_update = {}

            for item in items:
                prod = None
                if item.get("product_id"):
                    prod = (
                        db.query(Product)
                        .filter(Product.id == int(item["product_id"]), Product.boutique_id == boutique.id)
                        .first()
                    )
                if not prod and item.get("name"):
                    prod = (
                        db.query(Product)
                        .filter(Product.name == item["name"], Product.boutique_id == boutique.id)
                        .first()
                    )

                size = str(item.get("size") or "Standard")
                notes = str(item.get("notes") or "Standard Fit")

                if prod:
                    # Verify & decrement stock on tracked product
                    if prod.id not in products_to_update:
                        products_to_update[prod.id] = (prod, _parse_sizes(prod.sizes_json))
                    p_obj, sizes_dict = products_to_update[prod.id]

                    if size in sizes_dict:
                        if sizes_dict[size] <= 0:
                            return JSONResponse(
                                {
                                    "status": "error",
                                    "message": f"Sorry, {p_obj.name} (Size {size}) is out of stock.",
                                },
                                status_code=400,
                            )
                        sizes_dict[size] -= 1
                    elif p_obj.in_stock <= 0:
                        return JSONResponse(
                            {
                                "status": "error",
                                "message": f"Sorry, {p_obj.name} is out of stock.",
                            },
                            status_code=400,
                        )

                    # Compute server-authoritative unit price
                    enabled_alts = set(_parse_json_list(p_obj.alterations_json))
                    alt_keys = item.get("alteration_keys") or []
                    if isinstance(alt_keys, list) and alt_keys:
                        alt_cost = sum(
                            ALTERATION_MAP[k][2]
                            for k in alt_keys
                            if k in ALTERATION_MAP and k in enabled_alts
                        )
                        unit_price = float(p_obj.price) + float(alt_cost)
                    else:
                        # Respect client price only if >= base price (e.g. legacy notes-only cart item)
                        client_price = float(item.get("price") or p_obj.price)
                        unit_price = max(float(p_obj.price), client_price)
                else:
                    unit_price = max(0.0, float(item.get("price") or 0))

                computed_subtotal += unit_price
                normalized_items.append({
                    "product_id": prod.id if prod else None,
                    "name": prod.name if prod else str(item.get("name") or "Item"),
                    "size": size,
                    "notes": notes,
                    "price": unit_price,
                })

            # Apply coupon if valid
            discount_amount = 0.0
            applied_code = ""
            if coupon_code:
                coupon_obj, discount_amount, _msg = _evaluate_coupon(
                    db, boutique.id, coupon_code, computed_subtotal
                )
                if coupon_obj:
                    applied_code = coupon_obj.code
                    coupon_obj.uses_count = (coupon_obj.uses_count or 0) + 1

            # Shipping calculation from boutique config
            threshold = float(boutique.free_shipping_threshold or 0)
            if threshold > 0 and computed_subtotal >= threshold:
                shipping_fee = 0.0
            else:
                shipping_fee = float(boutique.shipping_fee or 0)

            final_total = max(0.0, round(computed_subtotal - discount_amount + shipping_fee, 2))

            # Persist decremented inventory
            for _pid, (p_obj, sizes_dict) in products_to_update.items():
                p_obj.sizes_json = json.dumps(sizes_dict)
                p_obj.in_stock = sum(sizes_dict.values())

            new_order = Order(
                boutique_id=boutique.id,
                user_id=customer.id if customer else None,
                customer_name=name,
                customer_email=email,
                address=address,
                phone=phone,
                subtotal=round(computed_subtotal, 2),
                shipping_fee=shipping_fee,
                discount_amount=discount_amount,
                coupon_code=applied_code,
                total_price=final_total,
                payment_method=payment_method,
                items_json=json.dumps(normalized_items),
                status="Pending",
            )
            db.add(new_order)
            db.commit()
            db.refresh(new_order)

            return {
                "status": "success",
                "order_id": new_order.id,
                "message": f"Order #{new_order.id} confirmed! Thank you for shopping with {boutique.name}.",
            }
        except Exception as e:
            db.rollback()
            print(f"Error saving order: {e}")
            return JSONResponse(
                {"status": "error", "message": "Failed to place order."}, status_code=500
            )


# ---------------------------------------------------------------------------
# 2. CUSTOMER AUTHENTICATION & ACCOUNT ROUTES
# ---------------------------------------------------------------------------

@store_router.get("/login", response_class=HTMLResponse)
async def customer_login_page(request: Request, error: str = ""):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        customer = get_current_customer(request, boutique.id)
        if customer:
            return RedirectResponse(url=f"{base_path}/account", status_code=303)
        ctx = _base_context(request, boutique, base_path)
        ctx.update({"error": error})
        return templates.TemplateResponse(request, "login.html", ctx)


@store_router.post("/login")
async def customer_login_submit(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        user = db.query(User).filter(func.lower(User.email) == email.strip().lower()).first()
        if not user or not verify_password(password, user.password):
            ctx = _base_context(request, boutique, base_path)
            ctx.update({"error": "Invalid email or password."})
            return templates.TemplateResponse(request, "login.html", ctx, status_code=401)

        if user.boutique_id is not None and user.boutique_id != boutique.id and user.role != "superadmin":
            ctx = _base_context(request, boutique, base_path)
            ctx.update({"error": "This account belongs to another boutique storefront."})
            return templates.TemplateResponse(request, "login.html", ctx, status_code=403)

        token = create_session_token(user.id, user.role, user.boutique_id)
        resp = RedirectResponse(url=f"{base_path}/account", status_code=303)
        resp.set_cookie(
            key=CUSTOMER_COOKIE,
            value=token,
            httponly=True,
            samesite="lax",
            max_age=SESSION_MAX_AGE,
        )
        return resp


@store_router.get("/register", response_class=HTMLResponse)
async def customer_register_page(request: Request, error: str = ""):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        customer = get_current_customer(request, boutique.id)
        if customer:
            return RedirectResponse(url=f"{base_path}/account", status_code=303)
        ctx = _base_context(request, boutique, base_path)
        ctx.update({"error": error})
        return templates.TemplateResponse(request, "register.html", ctx)


@store_router.post("/register")
async def customer_register_submit(
    request: Request,
    name: str = Form(...),
    email: str = Form(...),
    phone: str = Form(""),
    password: str = Form(...),
):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        clean_email = email.strip().lower()
        clean_phone = phone.strip() or None

        if len(password) < 6:
            ctx = _base_context(request, boutique, base_path)
            ctx.update({"error": "Password must be at least 6 characters."})
            return templates.TemplateResponse(request, "register.html", ctx, status_code=400)

        if db.query(User).filter(func.lower(User.email) == clean_email).first():
            ctx = _base_context(request, boutique, base_path)
            ctx.update({"error": "An account with this email already exists."})
            return templates.TemplateResponse(request, "register.html", ctx, status_code=400)

        if clean_phone and db.query(User).filter(User.phone == clean_phone).first():
            ctx = _base_context(request, boutique, base_path)
            ctx.update({"error": "An account with this phone number already exists."})
            return templates.TemplateResponse(request, "register.html", ctx, status_code=400)

        user = User(
            id=str(uuid.uuid4()),
            boutique_id=boutique.id,
            name=name.strip(),
            email=clean_email,
            phone=clean_phone,
            password=hash_password(password),
            role="customer",
        )
        db.add(user)
        db.commit()

        token = create_session_token(user.id, user.role, user.boutique_id)
        resp = RedirectResponse(url=f"{base_path}/account", status_code=303)
        resp.set_cookie(
            key=CUSTOMER_COOKIE,
            value=token,
            httponly=True,
            samesite="lax",
            max_age=SESSION_MAX_AGE,
        )
        return resp


@store_router.get("/logout")
async def customer_logout(request: Request):
    with SessionLocal() as db:
        _, base_path = _resolve_boutique(request, db)
    resp = RedirectResponse(url=f"{base_path or '/'}", status_code=303)
    resp.delete_cookie(CUSTOMER_COOKIE)
    return resp


@store_router.get("/account", response_class=HTMLResponse)
async def customer_account(request: Request):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        customer = get_current_customer(request, boutique.id)
        if not customer:
            return RedirectResponse(url=f"{base_path}/login", status_code=303)

        orders_query = db.query(Order).filter(Order.boutique_id == boutique.id)
        if customer.phone:
            orders_query = orders_query.filter(
                (Order.user_id == customer.id)
                | (Order.customer_email == customer.email)
                | (Order.phone == customer.phone)
            )
        else:
            orders_query = orders_query.filter(
                (Order.user_id == customer.id) | (Order.customer_email == customer.email)
            )

        orders = orders_query.order_by(Order.id.desc()).all()
        for o in orders:
            o.items_list = _parse_json_list(o.items_json)
            o.normalized_status = (o.status or "Pending").capitalize()

        profiles = (
            db.query(MeasurementProfile)
            .filter(MeasurementProfile.user_id == customer.id)
            .order_by(MeasurementProfile.created_at.desc())
            .all()
        )

        ctx = _base_context(request, boutique, base_path, customer)
        ctx.update({"orders": orders, "profiles": profiles})
        return templates.TemplateResponse(request, "account.html", ctx)


@store_router.post("/account/measurements/add")
async def add_measurement_profile(
    request: Request,
    profile_name: str = Form(...),
    bust: Optional[float] = Form(None),
    waist: Optional[float] = Form(None),
    hips: Optional[float] = Form(None),
    length: Optional[float] = Form(None),
    notes: str = Form(""),
):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        customer = get_current_customer(request, boutique.id)
        if not customer:
            return RedirectResponse(url=f"{base_path}/login", status_code=303)

        profile = MeasurementProfile(
            id=str(uuid.uuid4()),
            user_id=customer.id,
            profile_name=profile_name.strip(),
            bust=bust,
            waist=waist,
            hips=hips,
            length=length,
            notes=notes.strip(),
        )
        db.add(profile)
        db.commit()
        return RedirectResponse(url=f"{base_path}/account", status_code=303)


@store_router.post("/account/measurements/delete/{profile_id}")
async def delete_measurement_profile(request: Request, profile_id: str):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        customer = get_current_customer(request, boutique.id)
        if not customer:
            return RedirectResponse(url=f"{base_path}/login", status_code=303)

        profile = (
            db.query(MeasurementProfile)
            .filter(MeasurementProfile.id == profile_id, MeasurementProfile.user_id == customer.id)
            .first()
        )
        if profile:
            db.delete(profile)
            db.commit()
        return RedirectResponse(url=f"{base_path}/account", status_code=303)


# ---------------------------------------------------------------------------
# 3. ADMIN AUTHENTICATION & DASHBOARD ROUTES
# ---------------------------------------------------------------------------

@store_router.get("/admin/login", response_class=HTMLResponse)
async def admin_login_page(request: Request, error: str = ""):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        admin = get_current_admin(request, boutique.id)
        if admin:
            return RedirectResponse(url=f"{base_path}/admin", status_code=303)
        ctx = _base_context(request, boutique, base_path)
        ctx.update({"error": error})
        return templates.TemplateResponse(request, "admin_login.html", ctx)


@store_router.post("/admin/login")
async def admin_login_submit(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        user = db.query(User).filter(func.lower(User.email) == email.strip().lower()).first()
        if not user or not verify_password(password, user.password):
            ctx = _base_context(request, boutique, base_path)
            ctx.update({"error": "Invalid admin email or password."})
            return templates.TemplateResponse(request, "admin_login.html", ctx, status_code=401)

        if user.role not in ("admin", "owner", "superadmin"):
            ctx = _base_context(request, boutique, base_path)
            ctx.update({"error": "This account does not have admin privileges."})
            return templates.TemplateResponse(request, "admin_login.html", ctx, status_code=403)

        if user.role != "superadmin" and user.boutique_id != boutique.id:
            ctx = _base_context(request, boutique, base_path)
            ctx.update({"error": "This admin account belongs to a different boutique."})
            return templates.TemplateResponse(request, "admin_login.html", ctx, status_code=403)

        token = create_session_token(user.id, user.role, user.boutique_id)
        resp = RedirectResponse(url=f"{base_path}/admin", status_code=303)
        resp.set_cookie(
            key=ADMIN_COOKIE,
            value=token,
            httponly=True,
            samesite="lax",
            max_age=SESSION_MAX_AGE,
        )
        return resp


@store_router.get("/admin/logout")
async def admin_logout(request: Request):
    with SessionLocal() as db:
        _, base_path = _resolve_boutique(request, db)
    resp = RedirectResponse(url=f"{base_path}/admin/login", status_code=303)
    resp.delete_cookie(ADMIN_COOKIE)
    return resp


@store_router.get("/admin", response_class=HTMLResponse)
async def admin_panel(request: Request):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        admin = get_current_admin(request, boutique.id)
        if not admin:
            return RedirectResponse(url=f"{base_path}/admin/login", status_code=303)

        orders = (
            db.query(Order)
            .filter(Order.boutique_id == boutique.id)
            .order_by(Order.id.desc())
            .all()
        )
        products = (
            db.query(Product)
            .filter(Product.boutique_id == boutique.id)
            .order_by(Product.id.desc())
            .all()
        )
        categories = (
            db.query(Category)
            .filter(Category.boutique_id == boutique.id)
            .order_by(Category.display_order.asc(), Category.id.asc())
            .all()
        )
        coupons = (
            db.query(Coupon)
            .filter(Coupon.boutique_id == boutique.id)
            .order_by(Coupon.id.desc())
            .all()
        )

        # Normalize orders & compute analytics
        total_revenue = 0.0
        pending_count = 0
        shipped_count = 0
        completed_count = 0
        cancelled_count = 0

        customer_stats = {}
        for o in orders:
            o.normalized_status = (o.status or "Pending").strip().capitalize()
            o.items_list = _parse_json_list(o.items_json)
            if o.normalized_status != "Cancelled":
                total_revenue += float(o.total_price or 0)
            if o.normalized_status == "Pending":
                pending_count += 1
            elif o.normalized_status == "Shipped":
                shipped_count += 1
            elif o.normalized_status == "Completed":
                completed_count += 1
            elif o.normalized_status == "Cancelled":
                cancelled_count += 1

            key = (o.customer_email or o.phone or o.customer_name).lower()
            entry = customer_stats.setdefault(
                key,
                {
                    "name": o.customer_name,
                    "email": o.customer_email or "Guest",
                    "phone": o.phone,
                    "orders_count": 0,
                    "total_spent": 0.0,
                    "registered": False,
                },
            )
            entry["orders_count"] += 1
            entry["total_spent"] += float(o.total_price or 0)

        registered_customers = (
            db.query(User)
            .filter(User.boutique_id == boutique.id, User.role == "customer")
            .all()
        )
        for u in registered_customers:
            key = u.email.lower()
            if key in customer_stats:
                customer_stats[key]["registered"] = True
                customer_stats[key]["name"] = u.name
            else:
                customer_stats[key] = {
                    "name": u.name,
                    "email": u.email,
                    "phone": u.phone or "—",
                    "orders_count": 0,
                    "total_spent": 0.0,
                    "registered": True,
                }

        low_stock_products = []
        for p in products:
            p.sizes_dict = _parse_sizes(p.sizes_json)
            p.alterations_list = _parse_json_list(p.alterations_json)
            if (p.in_stock or 0) <= 5:
                low_stock_products.append(p)

        all_boutiques = (
            db.query(Boutique).order_by(Boutique.id.asc()).all()
            if admin.role == "superadmin"
            else [boutique]
        )

        ctx = _base_context(request, boutique, base_path)
        ctx.update({
            "admin": admin,
            "orders": orders,
            "products": products,
            "categories": categories,
            "coupons": coupons,
            "customers": list(customer_stats.values()),
            "all_boutiques": all_boutiques,
            "default_theme": DEFAULT_THEME,
            "alteration_map": ALTERATION_MAP,
            "analytics": {
                "total_revenue": round(total_revenue, 2),
                "total_orders": len(orders),
                "pending_count": pending_count,
                "shipped_count": shipped_count,
                "completed_count": completed_count,
                "cancelled_count": cancelled_count,
                "low_stock_count": len(low_stock_products),
            },
            "low_stock_products": low_stock_products,
            "flash": request.query_params.get("msg", ""),
        })
        return templates.TemplateResponse(request, "admin.html", ctx)


@store_router.post("/admin/add-category")
async def add_category(
    request: Request,
    name: str = Form(...),
    description: str = Form(""),
    image: UploadFile = File(...),
):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        if not get_current_admin(request, boutique.id):
            return RedirectResponse(url=f"{base_path}/admin/login", status_code=303)

        clean_name = name.strip()
        existing = (
            db.query(Category)
            .filter(
                Category.boutique_id == boutique.id,
                func.lower(Category.name) == clean_name.lower(),
            )
            .first()
        )
        if existing:
            return RedirectResponse(
                url=f"{base_path}/admin?msg=Category+already+exists", status_code=303
            )

        image_url = _save_upload(image, boutique.slug) or "/static/images/demo/ethnic-plum-kurta.jpg"
        new_category = Category(
            boutique_id=boutique.id,
            name=clean_name,
            description=description.strip(),
            image_url=image_url,
        )
        db.add(new_category)
        db.commit()
        return RedirectResponse(url=f"{base_path}/admin?msg=Category+added", status_code=303)


@store_router.post("/admin/edit-category/{category_id}")
async def edit_category(
    request: Request,
    category_id: int,
    name: str = Form(...),
    description: str = Form(""),
    image: Optional[UploadFile] = File(None),
):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        if not get_current_admin(request, boutique.id):
            return RedirectResponse(url=f"{base_path}/admin/login", status_code=303)

        cat = (
            db.query(Category)
            .filter(Category.id == category_id, Category.boutique_id == boutique.id)
            .first()
        )
        if cat:
            old_name = cat.name
            new_name = name.strip()
            cat.name = new_name
            cat.description = description.strip()
            uploaded = _save_upload(image, boutique.slug)
            if uploaded:
                cat.image_url = uploaded
            if old_name != new_name:
                db.query(Product).filter(
                    Product.boutique_id == boutique.id, Product.category == old_name
                ).update({Product.category: new_name})
            db.commit()
        return RedirectResponse(url=f"{base_path}/admin?msg=Category+updated", status_code=303)


@store_router.post("/admin/delete-category/{category_id}")
async def delete_category(request: Request, category_id: int):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        if not get_current_admin(request, boutique.id):
            return RedirectResponse(url=f"{base_path}/admin/login", status_code=303)

        cat = (
            db.query(Category)
            .filter(Category.id == category_id, Category.boutique_id == boutique.id)
            .first()
        )
        if cat:
            # Preserve products safely as Uncategorized (matches UI warning)
            db.query(Product).filter(
                Product.boutique_id == boutique.id, Product.category == cat.name
            ).update({Product.category: "Uncategorized"})
            db.delete(cat)
            db.commit()
        return RedirectResponse(url=f"{base_path}/admin?msg=Category+deleted", status_code=303)


@store_router.post("/admin/add-product")
async def add_product(
    request: Request,
    name: str = Form(...),
    category: str = Form(...),
    price: float = Form(...),
    description: str = Form(""),
    size_xs: int = Form(0),
    size_s: int = Form(0),
    size_m: int = Form(0),
    size_l: int = Form(0),
    size_xl: int = Form(0),
    size_xxl: int = Form(0),
    images: List[UploadFile] = File(...),
):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        if not get_current_admin(request, boutique.id):
            return RedirectResponse(url=f"{base_path}/admin/login", status_code=303)

        saved_image_urls = []
        for image in images:
            url = _save_upload(image, boutique.slug)
            if url:
                saved_image_urls.append(url)

        main_image_url = saved_image_urls[0] if saved_image_urls else "/static/images/demo/ethnic-plum-kurta.jpg"
        extra_images = saved_image_urls[1:] if len(saved_image_urls) > 1 else []

        form_data = await request.form()
        enabled_alterations = [k for k in ALTERATION_MAP if form_data.get(k) == "on"]
        is_featured = form_data.get("is_featured") == "on"
        is_new_arrival = form_data.get("is_new_arrival") == "on"

        sizes_dict = {
            "XS": max(0, size_xs),
            "S": max(0, size_s),
            "M": max(0, size_m),
            "L": max(0, size_l),
            "XL": max(0, size_xl),
            "XXL": max(0, size_xxl),
        }
        total_stock = sum(sizes_dict.values())

        new_product = Product(
            boutique_id=boutique.id,
            name=name.strip(),
            category=category.strip(),
            price=float(price),
            description=description.strip(),
            in_stock=total_stock,
            image_url=main_image_url,
            extra_images_json=json.dumps(extra_images),
            sizes_json=json.dumps(sizes_dict),
            alterations_json=json.dumps(enabled_alterations),
            is_featured=is_featured,
            is_new_arrival=is_new_arrival,
        )
        db.add(new_product)
        db.commit()
        return RedirectResponse(url=f"{base_path}/admin?msg=Product+added", status_code=303)


@store_router.post("/admin/edit-product/{product_id}")
async def edit_product(
    request: Request,
    product_id: int,
    name: str = Form(...),
    category: str = Form(...),
    price: float = Form(...),
    description: str = Form(""),
):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        if not get_current_admin(request, boutique.id):
            return RedirectResponse(url=f"{base_path}/admin/login", status_code=303)

        product = (
            db.query(Product)
            .filter(Product.id == product_id, Product.boutique_id == boutique.id)
            .first()
        )
        if product:
            form_data = await request.form()
            product.name = name.strip()
            product.category = category.strip()
            product.price = float(price)
            product.description = description.strip()
            product.is_featured = form_data.get("is_featured") == "on"
            product.is_new_arrival = form_data.get("is_new_arrival") == "on"
            product.alterations_json = json.dumps(
                [k for k in ALTERATION_MAP if form_data.get(k) == "on"]
            )
            db.commit()
        return RedirectResponse(url=f"{base_path}/admin?msg=Product+updated", status_code=303)


@store_router.post("/admin/delete-product/{product_id}")
async def delete_product(request: Request, product_id: int):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        if not get_current_admin(request, boutique.id):
            return RedirectResponse(url=f"{base_path}/admin/login", status_code=303)

        product = (
            db.query(Product)
            .filter(Product.id == product_id, Product.boutique_id == boutique.id)
            .first()
        )
        if product:
            db.delete(product)
            db.commit()
        return RedirectResponse(url=f"{base_path}/admin?msg=Product+deleted", status_code=303)


@store_router.post("/admin/update-stock/{product_id}")
async def update_stock(
    request: Request,
    product_id: int,
    size_xs: int = Form(0),
    size_s: int = Form(0),
    size_m: int = Form(0),
    size_l: int = Form(0),
    size_xl: int = Form(0),
    size_xxl: int = Form(0),
):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        if not get_current_admin(request, boutique.id):
            return RedirectResponse(url=f"{base_path}/admin/login", status_code=303)

        product = (
            db.query(Product)
            .filter(Product.id == product_id, Product.boutique_id == boutique.id)
            .first()
        )
        if product:
            sizes_dict = {
                "XS": max(0, size_xs),
                "S": max(0, size_s),
                "M": max(0, size_m),
                "L": max(0, size_l),
                "XL": max(0, size_xl),
                "XXL": max(0, size_xxl),
            }
            product.sizes_json = json.dumps(sizes_dict)
            product.in_stock = sum(sizes_dict.values())
            db.commit()
        return RedirectResponse(url=f"{base_path}/admin?msg=Stock+updated", status_code=303)


@store_router.post("/admin/update-status/{order_id}")
async def update_order_status(
    request: Request, order_id: int, new_status: str = Form(...)
):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        if not get_current_admin(request, boutique.id):
            return RedirectResponse(url=f"{base_path}/admin/login", status_code=303)

        order = (
            db.query(Order)
            .filter(Order.id == order_id, Order.boutique_id == boutique.id)
            .first()
        )
        if order:
            order.status = new_status.strip()
            db.commit()
        return RedirectResponse(url=f"{base_path}/admin?msg=Order+status+updated", status_code=303)


@store_router.post("/admin/coupons/add")
async def add_coupon(
    request: Request,
    code: str = Form(...),
    discount_type: str = Form("percent"),
    discount_value: float = Form(...),
    min_order_amount: float = Form(0),
    max_uses: int = Form(0),
    expires_at: str = Form(""),
):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        if not get_current_admin(request, boutique.id):
            return RedirectResponse(url=f"{base_path}/admin/login", status_code=303)

        exp_dt = None
        if expires_at.strip():
            try:
                exp_dt = datetime.fromisoformat(expires_at.strip())
            except ValueError:
                exp_dt = None

        coupon = Coupon(
            boutique_id=boutique.id,
            code=code.strip().upper(),
            discount_type=discount_type if discount_type in ("percent", "flat") else "percent",
            discount_value=max(0.0, float(discount_value)),
            min_order_amount=max(0.0, float(min_order_amount)),
            max_uses=max(0, int(max_uses)),
            expires_at=exp_dt,
            is_active=True,
        )
        db.add(coupon)
        db.commit()
        return RedirectResponse(url=f"{base_path}/admin?msg=Coupon+created", status_code=303)


@store_router.post("/admin/coupons/toggle/{coupon_id}")
async def toggle_coupon(request: Request, coupon_id: int):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        if not get_current_admin(request, boutique.id):
            return RedirectResponse(url=f"{base_path}/admin/login", status_code=303)

        coupon = (
            db.query(Coupon)
            .filter(Coupon.id == coupon_id, Coupon.boutique_id == boutique.id)
            .first()
        )
        if coupon:
            coupon.is_active = not bool(coupon.is_active)
            db.commit()
        return RedirectResponse(url=f"{base_path}/admin?msg=Coupon+updated", status_code=303)


@store_router.post("/admin/coupons/delete/{coupon_id}")
async def delete_coupon(request: Request, coupon_id: int):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        if not get_current_admin(request, boutique.id):
            return RedirectResponse(url=f"{base_path}/admin/login", status_code=303)

        coupon = (
            db.query(Coupon)
            .filter(Coupon.id == coupon_id, Coupon.boutique_id == boutique.id)
            .first()
        )
        if coupon:
            db.delete(coupon)
            db.commit()
        return RedirectResponse(url=f"{base_path}/admin?msg=Coupon+deleted", status_code=303)


@store_router.post("/admin/settings/save")
async def save_boutique_settings(
    request: Request,
    name: str = Form(...),
    tagline: str = Form(""),
    primary_color: str = Form("#6C3B5D"),
    secondary_color: str = Form("#C69C6D"),
    accent_color: str = Form("#D9A5B3"),
    bg_color: str = Form("#FFF9F6"),
    surface_color: str = Form("#FFFFFF"),
    text_color: str = Form("#30242C"),
    muted_color: str = Form("#887984"),
    announcement_text: str = Form(""),
    promo_banner_text: str = Form(""),
    hero_badge: str = Form(""),
    hero_title: str = Form(""),
    hero_subtitle: str = Form(""),
    hero_cta_text: str = Form("Explore Collections"),
    bespoke_title: str = Form("Bespoke Tailoring"),
    bespoke_description: str = Form(""),
    about_title: str = Form("Our Atelier Story"),
    about_text: str = Form(""),
    contact_email: str = Form(""),
    contact_phone: str = Form(""),
    whatsapp_number: str = Form(""),
    working_hours: str = Form(""),
    store_address: str = Form(""),
    instagram_url: str = Form(""),
    facebook_url: str = Form(""),
    pinterest_url: str = Form(""),
    currency_symbol: str = Form("₹"),
    shipping_fee: float = Form(60.0),
    free_shipping_threshold: float = Form(0.0),
    shipping_policy: str = Form(""),
    return_policy: str = Form(""),
    size_guide_faq: str = Form(""),
    logo_file: Optional[UploadFile] = File(None),
    favicon_file: Optional[UploadFile] = File(None),
    hero_image_file: Optional[UploadFile] = File(None),
    size_chart_file: Optional[UploadFile] = File(None),
):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        if not get_current_admin(request, boutique.id):
            return RedirectResponse(url=f"{base_path}/admin/login", status_code=303)

        boutique.name = name.strip()
        boutique.tagline = tagline.strip()
        boutique.primary_color = primary_color.strip()
        boutique.secondary_color = secondary_color.strip()
        boutique.accent_color = accent_color.strip()
        boutique.bg_color = bg_color.strip()
        boutique.surface_color = surface_color.strip()
        boutique.text_color = text_color.strip()
        boutique.muted_color = muted_color.strip()
        boutique.announcement_text = announcement_text.strip()
        boutique.promo_banner_text = promo_banner_text.strip()
        boutique.hero_badge = hero_badge.strip()
        boutique.hero_title = hero_title.strip()
        boutique.hero_subtitle = hero_subtitle.strip()
        boutique.hero_cta_text = hero_cta_text.strip() or "Explore Collections"
        boutique.bespoke_title = bespoke_title.strip() or "Bespoke Tailoring"
        boutique.bespoke_description = bespoke_description.strip()
        boutique.about_title = about_title.strip() or "Our Atelier Story"
        boutique.about_text = about_text.strip()
        boutique.contact_email = contact_email.strip()
        boutique.contact_phone = contact_phone.strip()
        boutique.whatsapp_number = re.sub(r"[^\d]", "", whatsapp_number or "")
        boutique.working_hours = working_hours.strip()
        boutique.store_address = store_address.strip()
        boutique.instagram_url = instagram_url.strip()
        boutique.facebook_url = facebook_url.strip()
        boutique.pinterest_url = pinterest_url.strip()
        boutique.currency_symbol = currency_symbol.strip() or "₹"
        boutique.shipping_fee = max(0.0, float(shipping_fee))
        boutique.free_shipping_threshold = max(0.0, float(free_shipping_threshold))
        boutique.shipping_policy = shipping_policy.strip()
        boutique.return_policy = return_policy.strip()
        boutique.size_guide_faq = size_guide_faq.strip()

        logo_up = _save_upload(logo_file, boutique.slug)
        if logo_up:
            boutique.logo_url = logo_up
        fav_up = _save_upload(favicon_file, boutique.slug)
        if fav_up:
            boutique.favicon_url = fav_up
        hero_up = _save_upload(hero_image_file, boutique.slug)
        if hero_up:
            boutique.hero_image_url = hero_up
        chart_up = _save_upload(size_chart_file, boutique.slug)
        if chart_up:
            boutique.size_chart_url = chart_up

        db.commit()
        return RedirectResponse(url=f"{base_path}/admin?msg=Store+settings+saved", status_code=303)


@store_router.post("/admin/profile/update")
async def update_admin_profile(
    request: Request,
    name: str = Form(...),
    email: str = Form(...),
    current_password: str = Form(""),
    new_password: str = Form(""),
):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        admin = get_current_admin(request, boutique.id)
        if not admin:
            return RedirectResponse(url=f"{base_path}/admin/login", status_code=303)

        db_user = db.query(User).filter(User.id == admin.id).first()
        if db_user:
            db_user.name = name.strip()
            db_user.email = email.strip().lower()
            if new_password.strip():
                if not verify_password(current_password, db_user.password):
                    return RedirectResponse(
                        url=f"{base_path}/admin?msg=Current+password+incorrect", status_code=303
                    )
                if len(new_password.strip()) < 6:
                    return RedirectResponse(
                        url=f"{base_path}/admin?msg=New+password+must+be+at+least+6+characters",
                        status_code=303,
                    )
                db_user.password = hash_password(new_password.strip())
            db.commit()
        return RedirectResponse(url=f"{base_path}/admin?msg=Profile+updated", status_code=303)


@store_router.post("/admin/boutiques/create")
async def create_new_boutique(
    request: Request,
    name: str = Form(...),
    slug: str = Form(""),
    tagline: str = Form("Curated Fashion & Bespoke Tailoring"),
    primary_color: str = Form("#6C3B5D"),
    secondary_color: str = Form("#C69C6D"),
    accent_color: str = Form("#D9A5B3"),
    admin_email: str = Form(...),
    admin_password: str = Form(...),
):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        admin = get_current_admin(request, boutique.id)
        if not admin or admin.role != "superadmin":
            return RedirectResponse(url=f"{base_path}/admin?msg=Superadmin+required", status_code=303)

        clean_slug = _slugify(slug or name)
        if db.query(Boutique).filter(Boutique.slug == clean_slug).first():
            return RedirectResponse(
                url=f"{base_path}/admin?msg=Boutique+slug+already+exists", status_code=303
            )

        clean_email = admin_email.strip().lower()
        if db.query(User).filter(func.lower(User.email) == clean_email).first():
            return RedirectResponse(
                url=f"{base_path}/admin?msg=Admin+email+already+in+use", status_code=303
            )

        new_b = Boutique(
            slug=clean_slug,
            name=name.strip(),
            tagline=tagline.strip(),
            primary_color=primary_color.strip(),
            secondary_color=secondary_color.strip(),
            accent_color=accent_color.strip(),
            bg_color=DEFAULT_THEME["bg_color"],
            surface_color=DEFAULT_THEME["surface_color"],
            text_color=DEFAULT_THEME["text_color"],
            muted_color=DEFAULT_THEME["muted_color"],
            contact_email=clean_email,
            is_default=False,
            is_active=True,
        )
        db.add(new_b)
        db.commit()
        db.refresh(new_b)

        # Starter category & admin user for instant onboarding
        db.add(
            Category(
                boutique_id=new_b.id,
                name="Signature Collection",
                image_url="/static/images/demo/designer-organza-gown.jpg",
                description="Curated flagship pieces.",
                display_order=1,
            )
        )
        db.add(
            User(
                id=str(uuid.uuid4()),
                boutique_id=new_b.id,
                name=f"{new_b.name} Admin",
                email=clean_email,
                phone=None,
                password=hash_password(admin_password),
                role="admin",
            )
        )
        db.commit()
        return RedirectResponse(
            url=f"{base_path}/admin?msg=Created+boutique+/b/{new_b.slug}", status_code=303
        )


@store_router.post("/admin/boutiques/set-default/{target_boutique_id}")
async def set_default_boutique(request: Request, target_boutique_id: int):
    with SessionLocal() as db:
        boutique, base_path = _resolve_boutique(request, db)
        admin = get_current_admin(request, boutique.id)
        if not admin or admin.role != "superadmin":
            return RedirectResponse(url=f"{base_path}/admin?msg=Superadmin+required", status_code=303)

        target = db.query(Boutique).filter(Boutique.id == target_boutique_id).first()
        if target:
            db.query(Boutique).update({Boutique.is_default: False})
            target.is_default = True
            db.commit()
        return RedirectResponse(url=f"{base_path}/admin?msg=Default+storefront+updated", status_code=303)


# Mount router for both default storefront ("/") and multi-boutique ("/b/{boutique_slug}")
app.include_router(store_router)
app.add_api_route("/b/{boutique_slug}", read_home, methods=["GET"], response_class=HTMLResponse, include_in_schema=False)
app.include_router(store_router, prefix="/b/{boutique_slug}")


if __name__ == "__main__":
    import os
    import time
    import uvicorn
    import socket
    import subprocess
    import platform

    def _free_port(port: int):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.5)
            in_use = s.connect_ex(("127.0.0.1", port)) == 0
        if not in_use:
            return
        print(f"[Startup] Port {port} is busy — freeing it …")
        try:
            if platform.system() == "Windows":
                result = subprocess.check_output(
                    ["netstat", "-ano"], text=True, stderr=subprocess.DEVNULL
                )
                pids = {
                    line.split()[-1]
                    for line in result.splitlines()
                    if f":{port}" in line and "LISTENING" in line
                }
                for pid in pids:
                    subprocess.call(
                        ["taskkill", "/PID", pid, "/F"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                if pids:
                    time.sleep(1.0)
            else:
                result = subprocess.check_output(
                    ["lsof", "-ti", f"tcp:{port}"], text=True, stderr=subprocess.DEVNULL
                )
                for pid in result.split():
                    subprocess.call(
                        ["kill", "-9", pid],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
        except Exception as exc:
            print(f"[Startup] Warning: could not free port {port}: {exc}")

    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    _free_port(port)
    print(f"Storefront: http://127.0.0.1:{port}/")
    print(f"Admin:      http://127.0.0.1:{port}/admin")
    uvicorn.run(app, host=host, port=port)

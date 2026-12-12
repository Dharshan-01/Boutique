# Atelier Multi-Boutique E-Commerce Platform

A customizable, multi-boutique fashion e-commerce platform built with FastAPI, SQLAlchemy, Jinja2, and responsive CSS/JS.

## Features
- **Dynamic Storefront**: Configurable boutique branding, theme colors (default Elegant Plum, Dusty Rose, Champagne Gold, Warm Ivory), hero banner, announcement & promo strips, collections, featured/new-arrival showcases, bespoke tailoring notes & alteration add-ons, elastic cart sidebar, and size guide.
- **Customer Portal**: Registration, login, order history, and saved measurement profiles for 1-click bespoke tailoring.
- **Checkout & Offers**: Coupon code validation, configurable shipping fee & free-shipping threshold, server-side price & stock validation, and automatic size-matrix inventory decrement.
- **Admin Control Center (`/admin`)**: Overview analytics, order management, category & product CRUD (with featured/new flags), XS–XXL inventory matrix, customer directory, coupon management, live-preview Store Customization, and multi-boutique tenant onboarding.
- **Multi-Boutique Support**: Each boutique runs in isolation under `/b/<slug>` (while the default boutique serves at `/`).

## Running Locally
```bash
python main.py
```
Then open `http://127.0.0.1:8000` (storefront) or `http://127.0.0.1:8000/admin` (admin dashboard).

## Seeded Demo Accounts
- **Demo Boutique Admin**: `admin@lumiereatelier.com` / `Admin@123`
- **Platform Superadmin (Multi-Boutique Onboarding)**: `owner@atelierplatform.com` / `Platform@123`
- **Demo Customer**: `claire@example.com` / `Customer@123`
- **Sample Coupon Codes**: `WELCOME10` (10% off above ₹999), `ATELIER500` (₹500 off above ₹2,500)

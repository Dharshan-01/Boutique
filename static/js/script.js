const BOUTIQUE_SLUG = (window.BOUTIQUE_CONFIG && window.BOUTIQUE_CONFIG.slug) || 'default';
const BASE_PATH = (window.BOUTIQUE_CONFIG && window.BOUTIQUE_CONFIG.basePath) || '';
const CURRENCY = (window.BOUTIQUE_CONFIG && window.BOUTIQUE_CONFIG.currency) || '₹';
const SHIPPING_FEE = Number((window.BOUTIQUE_CONFIG && window.BOUTIQUE_CONFIG.shippingFee) ?? 60);
const FREE_SHIPPING_THRESHOLD = Number((window.BOUTIQUE_CONFIG && window.BOUTIQUE_CONFIG.freeShippingThreshold) ?? 0);

const CART_KEY = `boutique_cart_${BOUTIQUE_SLUG}`;
let cart = [];
try {
    cart = JSON.parse(localStorage.getItem(CART_KEY)) || [];
} catch (e) {
    cart = [];
}
let appliedCoupon = null;

function escapeHtml(value) {
    return String(value ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

function saveCart() {
    localStorage.setItem(CART_KEY, JSON.stringify(cart));
}

function formatPrice(value) {
    const num = Number(value) || 0;
    return `${CURRENCY}${num.toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;
}

function toggleMobileMenu(show) {
    const drawer = document.getElementById('mobile-drawer');
    if (drawer) {
        drawer.classList.toggle('open', Boolean(show));
    }
}

function toggleSizeChart(show) {
    const modal = document.getElementById('size-chart-modal');
    if (modal) {
        modal.classList.toggle('active', Boolean(show));
    }
}

function openInfoModal(title, bodyText) {
    const modal = document.getElementById('info-policy-modal');
    const titleEl = document.getElementById('info-modal-title');
    const bodyEl = document.getElementById('info-modal-body');
    if (modal && titleEl && bodyEl) {
        titleEl.innerText = title;
        bodyEl.innerText = bodyText;
        modal.classList.add('active');
    }
}

function closeInfoModal() {
    const modal = document.getElementById('info-policy-modal');
    if (modal) modal.classList.remove('active');
}

function toggleCart(forceOpen) {
    const sidebar = document.getElementById('cart-sidebar');
    const overlay = document.getElementById('cart-overlay');
    if (!sidebar || !overlay) return;

    const shouldOpen = typeof forceOpen === 'boolean' ? forceOpen : !sidebar.classList.contains('open');
    sidebar.classList.toggle('open', shouldOpen);
    overlay.classList.toggle('active', shouldOpen);
}

function addToCart(name, price, size, notesOverride, productId = null, alterationKeys = []) {
    if (!size) size = 'Standard';
    const notes = notesOverride !== undefined
        ? (notesOverride || 'Standard Fit')
        : (document.getElementById('custom-notes')?.value || 'Standard Fit');

    cart.push({
        product_id: productId,
        name,
        price: Number(price) || 0,
        notes,
        size,
        alteration_keys: Array.isArray(alterationKeys) ? alterationKeys : [],
    });
    saveCart();
    updateCartUI();
    toggleCart(true);
}

function updateCartUI() {
    const cartBtn = document.getElementById('cart-btn');
    const cartItemsList = document.getElementById('cart-items-list');
    const cartTotal = document.getElementById('cart-total');

    if (cartBtn) {
        cartBtn.innerText = `Bag (${cart.length})`;
    }
    if (!cartItemsList || !cartTotal) return;

    if (cart.length === 0) {
        cartItemsList.innerHTML = '<p class="empty-cart" style="color:var(--text-muted); text-align:center; padding: 30px 0;">Your bag is currently empty.</p>';
        cartTotal.innerText = formatPrice(0);
        return;
    }

    let total = 0;
    cartItemsList.innerHTML = cart.map((item, index) => {
        total += Number(item.price) || 0;
        return `
            <div class="cart-item">
                <div>
                    <div class="cart-item-name">${escapeHtml(item.name)} <span style="font-size:12px; color:var(--secondary);">(${escapeHtml(item.size)})</span></div>
                    <div class="cart-item-notes">Notes: ${escapeHtml(item.notes)}</div>
                    <div class="cart-item-price">${formatPrice(item.price)}</div>
                </div>
                <button type="button" class="remove-item-btn" onclick="removeItem(${index})">Remove</button>
            </div>
        `;
    }).join('');

    cartTotal.innerText = formatPrice(total);
}

function removeItem(index) {
    cart.splice(index, 1);
    saveCart();
    updateCartUI();
    if (document.body.classList.contains('checkout-page')) {
        initCheckout();
    }
}

function goToCheckout() {
    if (cart.length === 0) {
        alert('Your bag is empty.');
        return;
    }
    window.location.href = `${BASE_PATH}/checkout`;
}

function computeShipping(subtotal) {
    if (subtotal <= 0) return 0;
    if (FREE_SHIPPING_THRESHOLD > 0 && subtotal >= FREE_SHIPPING_THRESHOLD) {
        return 0;
    }
    return SHIPPING_FEE;
}

function renderCheckoutTotals(subtotal) {
    const subtotalEl = document.getElementById('subtotal');
    const deliveryEl = document.getElementById('delivery');
    const discountRow = document.getElementById('discount-row');
    const discountEl = document.getElementById('discount-amount');
    const finalTotalEl = document.getElementById('final-total');

    const discount = appliedCoupon ? Math.min(Number(appliedCoupon.discount_amount) || 0, subtotal) : 0;
    const delivery = computeShipping(subtotal);
    const total = Math.max(0, subtotal - discount + delivery);

    if (subtotalEl) subtotalEl.innerText = formatPrice(subtotal);
    if (deliveryEl) deliveryEl.innerText = delivery === 0 && subtotal > 0 ? 'Complimentary' : formatPrice(delivery);
    if (discountRow && discountEl) {
        if (discount > 0) {
            discountRow.style.display = 'flex';
            discountEl.innerText = `-${formatPrice(discount)}`;
        } else {
            discountRow.style.display = 'none';
        }
    }
    if (finalTotalEl) finalTotalEl.innerText = formatPrice(total);
    return { subtotal, discount, delivery, total };
}

async function applyCouponCode() {
    const codeInput = document.getElementById('coupon-code');
    const msgEl = document.getElementById('coupon-message');
    if (!codeInput || !msgEl) return;

    const code = codeInput.value.trim();
    if (!code) {
        appliedCoupon = null;
        msgEl.innerText = 'Enter a coupon code.';
        msgEl.style.color = 'var(--text-muted)';
        initCheckout();
        return;
    }

    const subtotal = cart.reduce((acc, item) => acc + (Number(item.price) || 0), 0);
    try {
        const resp = await fetch(`${BASE_PATH}/api/validate-coupon`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ code, subtotal }),
        });
        const data = await resp.json();
        if (data.valid) {
            appliedCoupon = data;
            msgEl.innerText = data.message;
            msgEl.style.color = '#1F7A4C';
        } else {
            appliedCoupon = null;
            msgEl.innerText = data.message || 'Invalid coupon code.';
            msgEl.style.color = '#9B1C1C';
        }
        renderCheckoutTotals(subtotal);
    } catch (err) {
        msgEl.innerText = 'Unable to validate coupon right now.';
        msgEl.style.color = '#9B1C1C';
    }
}

function initCheckout() {
    updateCartUI();

    const checkoutItemsContainer = document.getElementById('checkout-items');
    const paymentForm = document.getElementById('payment-form');
    if (!checkoutItemsContainer || !paymentForm) return;

    if (cart.length === 0) {
        checkoutItemsContainer.innerHTML = '<p style="color:var(--text-muted);">Your bag is empty.</p>';
        renderCheckoutTotals(0);
        return;
    }

    let subtotal = 0;
    checkoutItemsContainer.innerHTML = cart.map((item, idx) => {
        subtotal += Number(item.price) || 0;
        return `
            <div class="checkout-item-row">
                <div class="item-details">
                    <strong>${escapeHtml(item.name)} <span style="color:var(--secondary); font-size:13px;">(${escapeHtml(item.size)})</span></strong>
                    <span class="small-note">${escapeHtml(item.notes)}</span>
                </div>
                <div style="text-align:right;">
                    <div class="item-price">${formatPrice(item.price)}</div>
                    <button type="button" class="remove-item-btn" onclick="removeItem(${idx})">Remove</button>
                </div>
            </div>
        `;
    }).join('');

    const totals = renderCheckoutTotals(subtotal);

    paymentForm.onsubmit = async (e) => {
        e.preventDefault();
        if (cart.length === 0) {
            alert('Your bag is empty!');
            return;
        }

        const submitBtn = paymentForm.querySelector('button[type="submit"]');
        const originalLabel = submitBtn.innerText;
        submitBtn.innerText = 'Processing...';
        submitBtn.disabled = true;

        const orderData = {
            name: document.getElementById('cust-name').value.trim(),
            email: document.getElementById('cust-email')?.value.trim() || '',
            phone: document.getElementById('cust-phone').value.trim(),
            address: document.getElementById('cust-address').value.trim(),
            payment_method: document.getElementById('payment-method')?.value || 'Online Payment',
            coupon_code: appliedCoupon ? appliedCoupon.code : '',
            items: cart,
            total: totals.total,
        };

        try {
            const response = await fetch(`${BASE_PATH}/create-order`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(orderData),
            });
            const result = await response.json();

            if (result.status === 'success') {
                cart = [];
                appliedCoupon = null;
                saveCart();
                updateCartUI();
                document.getElementById('order-success-msg').innerText = result.message;
                document.getElementById('order-success-modal').classList.add('active');
            } else {
                alert('Error placing order: ' + (result.message || 'Please check your order details.'));
                submitBtn.innerText = originalLabel;
                submitBtn.disabled = false;
            }
        } catch (error) {
            alert('Something went wrong. Please try again later.');
            submitBtn.innerText = originalLabel;
            submitBtn.disabled = false;
        }
    };
}

document.addEventListener('DOMContentLoaded', () => {
    updateCartUI();

    const navbar = document.getElementById('navbar');
    if (navbar) {
        window.addEventListener('scroll', () => {
            navbar.classList.toggle('scrolled', window.scrollY > 40);
        });
    }

    const observer = new IntersectionObserver((entries, obs) => {
        entries.forEach(entry => {
            if (entry.isIntersecting) {
                entry.target.classList.add('visible');
                obs.unobserve(entry.target);
            }
        });
    }, { threshold: 0.08 });

    document.querySelectorAll('.animate-up').forEach((el) => observer.observe(el));
});

// Point of Sale Client Controller (pos.js)

let cart = [];
let discount = 0.0;
let customerId = '';
let paidAmount = 0.0;
let paymentMethod = 'cash';
let paymentDetails = '';

// Load cached products and customers from templates
const productsList = window.productsData || [];
const customersList = window.customersData || [];

document.addEventListener('DOMContentLoaded', () => {
    // Event listeners
    initEventListeners();
    
    // Setup barcode listener
    setupBarcodeScanner();
    
    // Setup hotkeys
    setupHotkeys();
    
    // Focus search on start
    focusSearch();
});

function initEventListeners() {
    // Product category tab clicks
    document.querySelectorAll('.category-tab').forEach(tab => {
        tab.addEventListener('click', (e) => {
            document.querySelectorAll('.category-tab').forEach(t => t.classList.remove('active'));
            tab.classList.add('active');
            filterProducts();
        });
    });
    
    // Search input changes
    const searchInput = document.getElementById('search-input');
    if (searchInput) {
        searchInput.addEventListener('input', filterProducts);
    }
    
    // Discount field changes
    const discountInput = document.getElementById('discount-input');
    if (discountInput) {
        discountInput.addEventListener('input', (e) => {
            discount = parseFloat(e.target.value) || 0.0;
            calculateTotals();
        });
    }
    
    // Customer selection change
    const customerSelect = document.getElementById('customer-select');
    if (customerSelect) {
        customerSelect.addEventListener('change', (e) => {
            customerId = e.target.value;
            // Update credit limit warning details on checkout modal
            updateCustomerDetails();
        });
    }
    
    // Open Pay Modal
    const btnPay = document.getElementById('btn-checkout-pay');
    if (btnPay) {
        btnPay.addEventListener('click', openCheckoutModal);
    }
    
    // Confirm Payment
    const btnConfirmPay = document.getElementById('btn-confirm-checkout');
    if (btnConfirmPay) {
        btnConfirmPay.addEventListener('click', processCheckout);
    }
    
    // Suspend Cart
    const btnSuspend = document.getElementById('btn-suspend-cart');
    if (btnSuspend) {
        btnSuspend.addEventListener('click', suspendCart);
    }
    
    // Retrieve Suspended Modal
    const btnResume = document.getElementById('btn-resume-list');
    if (btnResume) {
        btnResume.addEventListener('click', openSuspendedCartsModal);
    }
    
    // Clear Cart
    const btnClear = document.getElementById('btn-clear-cart');
    if (btnClear) {
        btnClear.addEventListener('click', clearCart);
    }
    
    // Checkout payment fields
    const checkPaid = document.getElementById('checkout-paid-amount');
    if (checkPaid) {
        checkPaid.addEventListener('input', (e) => {
            paidAmount = parseFloat(e.target.value) || 0.0;
            calculateModalChange();
        });
    }
    
    const payMethod = document.getElementById('checkout-payment-method');
    if (payMethod) {
        payMethod.addEventListener('change', (e) => {
            paymentMethod = e.target.value;
            // If credit, lock paid amount to 0 or allow partial, but default paid to 0
            if (paymentMethod === 'credit') {
                document.getElementById('checkout-paid-amount').value = 0;
                paidAmount = 0.0;
            } else {
                // Default full cash pay
                const payable = parseFloat(document.getElementById('modal-payable').innerText) || 0.0;
                document.getElementById('checkout-paid-amount').value = payable;
                paidAmount = payable;
            }
            calculateModalChange();
        });
    }
}

function focusSearch() {
    const input = document.getElementById('search-input');
    if (input) input.focus();
}

function filterProducts() {
    const activeTab = document.querySelector('.category-tab.active');
    const category = activeTab ? activeTab.getAttribute('data-category') : 'all';
    const query = document.getElementById('search-input').value.toLowerCase().trim();
    
    const grid = document.getElementById('product-grid');
    grid.innerHTML = '';
    
    productsList.forEach(prod => {
        // Category check
        if (category !== 'all' && prod.category !== category) return;
        
        // Search query check (name or barcode)
        if (query && !prod.name.toLowerCase().includes(query) && !prod.barcode.toLowerCase().includes(query)) return;
        
        const currency = (window.storeSettings && window.storeSettings.currency) || 'ر.س';
        const card = document.createElement('div');
        card.className = 'product-item-card';
        card.innerHTML = `
            <div class="product-name" title="${prod.name}">${prod.name}</div>
            <div class="product-price">${prod.selling_price.toFixed(2)} ${currency}</div>
            <div class="product-stock">${prod.unit === 'weight' ? 'وزن' : 'قطعة'}: المتاح ${prod.stock}</div>
        `;
        card.addEventListener('click', () => addToCart(prod));
        grid.appendChild(card);
    });
}

function addToCart(product) {
    // Check if cashier has open shift
    if (!window.hasOpenShift) {
        showToast('يجب فتح الوردية أولاً من صفحة الخزنة للبدء بالبيع!', 'warning');
        return;
    }
    
    // Check if already in cart
    const existing = cart.find(item => item.product_id === product.id);
    if (existing) {
        if (product.unit === 'weight') {
            // Prompt for decimal weight
            promptWeight(existing, product);
        } else {
            // Check stock limits
            if (existing.qty + 1 > product.stock) {
                showToast(`الكمية المتاحة في المخزن غير كافية لهذه السلعة: ${product.stock}`, 'danger');
                return;
            }
            existing.qty += 1;
            existing.total = existing.qty * existing.price;
            renderCart();
            showToast(`تم زيادة كمية [${product.name}]`);
        }
    } else {
        // Check initial stock limits
        if (product.stock <= 0) {
            showToast('هذا المنتج نفذ من المخزون!', 'danger');
            return;
        }
        
        if (product.unit === 'weight') {
            // Prompt for weight
            promptWeight(null, product);
        } else {
            cart.push({
                product_id: product.id,
                name: product.name,
                unit: product.unit,
                qty: 1,
                price: product.selling_price,
                purchase_price: product.purchase_price,
                total: product.selling_price
            });
            renderCart();
            showToast(`تم إضافة [${product.name}] للسلة`);
        }
    }
}

function promptWeight(existingItem, product) {
    const defaultVal = existingItem ? existingItem.qty : 1.0;
    const input = prompt(`أدخل الوزن للمنتج [${product.name}] بالكيلوجرام (مثال: 1.25):`, defaultVal);
    if (input === null) return; // Cancelled
    
    const weight = parseFloat(input);
    if (isNaN(weight) || weight <= 0) {
        showToast('الوزن المدخل غير صحيح.', 'danger');
        return;
    }
    
    if (weight > product.stock) {
        showToast(`الوزن المطلوب غير متوفر. المتاح: ${product.stock} كجم`, 'danger');
        return;
    }
    
    if (existingItem) {
        existingItem.qty = weight;
        existingItem.total = weight * existingItem.price;
    } else {
        cart.push({
            product_id: product.id,
            name: product.name,
            unit: product.unit,
            qty: weight,
            price: product.selling_price,
            purchase_price: product.purchase_price,
            total: weight * product.selling_price
        });
    }
    renderCart();
    showToast(`تم تحديث وزن [${product.name}]`);
}

function updateCartQty(productId, qtyVal) {
    const item = cart.find(i => i.product_id === productId);
    if (!item) return;
    
    const prod = productsList.find(p => p.id === productId);
    const qty = parseFloat(qtyVal) || 0;
    
    if (qty <= 0) {
        removeFromCart(productId);
        return;
    }
    
    if (prod && qty > prod.stock) {
        showToast(`الكمية المطلوبة غير متوفرة. المتاح: ${prod.stock}`, 'danger');
        renderCart();
        return;
    }
    
    item.qty = qty;
    item.total = qty * item.price;
    renderCart();
}

function removeFromCart(productId) {
    const idx = cart.findIndex(i => i.product_id === productId);
    if (idx !== -1) {
        const name = cart[idx].name;
        cart.splice(idx, 1);
        renderCart();
        showToast(`تم إزالة [${name}] من السلة`, 'warning');
    }
}

function renderCart() {
    const tbody = document.getElementById('cart-table-body');
    tbody.innerHTML = '';
    
    if (cart.length === 0) {
        tbody.innerHTML = `<tr><td colspan="5" class="text-center py-4 text-muted">السلة فارغة. ابدأ بمسح الباركود أو اختيار المنتجات.</td></tr>`;
        calculateTotals();
        return;
    }
    
    cart.forEach(item => {
        const step = item.unit === 'weight' ? '0.001' : '1';
        const tr = document.createElement('tr');
        tr.innerHTML = `
            <td>${item.name}</td>
            <td>${item.price.toFixed(2)}</td>
            <td style="width: 120px;">
                <input type="number" class="form-control form-control-sm text-center" 
                    value="${item.qty}" step="${step}" min="0.1" 
                    onchange="updateCartQty('${item.product_id}', this.value)">
            </td>
            <td>${item.total.toFixed(2)}</td>
            <td class="text-center">
                <button class="btn btn-sm btn-outline-danger" onclick="removeFromCart('${item.product_id}')">
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="3 6 5 6 21 6"></polyline><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path></svg>
                </button>
            </td>
        `;
        tbody.appendChild(tr);
    });
    
    calculateTotals();
}

function calculateTotals() {
    let subtotal = 0;
    cart.forEach(item => subtotal += item.total);
    
    const payable = Math.max(0, subtotal - discount);
    
    document.getElementById('cart-subtotal').innerText = subtotal.toFixed(2);
    document.getElementById('cart-payable').innerText = payable.toFixed(2);
    
    // Update checkout button accessibility
    const btnPay = document.getElementById('btn-checkout-pay');
    if (btnPay) {
        btnPay.disabled = cart.length === 0;
    }
}

function clearCart() {
    if (cart.length === 0) return;
    if (confirm('هل أنت متأكد من رغبتك في تفريغ السلة؟')) {
        cart = [];
        discount = 0.0;
        document.getElementById('discount-input').value = '0';
        renderCart();
        showToast('تم تفريغ السلة بنجاح.');
    }
}

function openCheckoutModal() {
    if (cart.length === 0) return;
    
    let subtotal = 0;
    cart.forEach(item => subtotal += item.total);
    const payable = Math.max(0, subtotal - discount);
    
    document.getElementById('modal-total').innerText = subtotal.toFixed(2);
    document.getElementById('modal-discount').innerText = discount.toFixed(2);
    document.getElementById('modal-payable').innerText = payable.toFixed(2);
    
    // Set paid amount default
    const paymentMethodSelect = document.getElementById('checkout-payment-method');
    paymentMethodSelect.value = 'cash';
    paymentMethod = 'cash';
    
    const checkPaid = document.getElementById('checkout-paid-amount');
    checkPaid.value = payable.toFixed(2);
    paidAmount = payable;
    
    document.getElementById('checkout-payment-details').value = '';
    paymentDetails = '';
    
    updateCustomerDetails();
    calculateModalChange();
    
    const checkoutModal = new bootstrap.Modal(document.getElementById('checkoutModal'));
    checkoutModal.show();
}

function updateCustomerDetails() {
    const custDiv = document.getElementById('customer-credit-alert');
    custDiv.innerHTML = '';
    
    if (!customerId || customerId === '') {
        return;
    }
    
    const customer = customersList.find(c => c.id === customerId);
    if (customer) {
        const creditLimit = parseFloat(customer.credit_limit) || 0.0;
        const currentBalance = parseFloat(customer.balance) || 0.0;
        const currency = (window.storeSettings && window.storeSettings.currency) || 'ر.س';
        
        let info = `<div class="alert alert-info py-2 px-3 mb-0 mt-2" style="font-size:13px;">
            <strong>العميل:</strong> ${customer.name}<br>
            <strong>الرصيد الحالي المستحق:</strong> ${currentBalance.toFixed(2)} ${currency}<br>`;
            
        if (creditLimit > 0) {
            info += `<strong>الحد الائتماني الأقصى:</strong> ${creditLimit.toFixed(2)} ${currency}`;
        } else {
            info += `لا يوجد حد ائتماني أقصى.`;
        }
        info += `</div>`;
        custDiv.innerHTML = info;
    }
}

function calculateModalChange() {
    const payable = parseFloat(document.getElementById('modal-payable').innerText) || 0.0;
    const change = Math.max(0, paidAmount - payable);
    const remaining = Math.max(0, payable - paidAmount);
    
    document.getElementById('modal-change').innerText = change.toFixed(2);
    document.getElementById('modal-remaining').innerText = remaining.toFixed(2);
    
    // Display alert warnings if payment method is not credit but there is remaining amount
    const warningDiv = document.getElementById('remaining-warning');
    if (remaining > 0 && paymentMethod !== 'credit') {
        warningDiv.innerHTML = `<div class="alert alert-warning py-1 px-2 mt-2 mb-0" style="font-size:12px;">ملاحظة: سيتم احتساب المبلغ المتبقي (${remaining.toFixed(2)}) كآجل على العميل. يجب اختيار العميل والتحويل للدفع الآجل.</div>`;
    } else {
        warningDiv.innerHTML = '';
    }
}

function processCheckout() {
    if (cart.length === 0) return;
    
    // Validation: if there is a debt (remaining balance), we must select a customer
    const payable = parseFloat(document.getElementById('modal-payable').innerText) || 0.0;
    const dueAmount = payable - paidAmount;
    
    if (dueAmount > 0 || paymentMethod === 'credit') {
        if (!customerId || customerId === '') {
            showToast('يجب تحديد عميل مسجل لإجراء عمليات دفع آجل أو جزئي.', 'danger');
            return;
        }
    }
    
    paymentDetails = document.getElementById('checkout-payment-details').value.trim();
    
    const checkoutData = {
        customer_id: customerId,
        items: cart,
        discount: discount,
        paid_amount: paidAmount,
        payment_method: paymentMethod,
        payment_details: paymentDetails
    };
    
    // Disable confirm button to prevent double-checkout
    const btnConfirm = document.getElementById('btn-confirm-checkout');
    btnConfirm.disabled = true;
    
    fetch('/sales/pos/checkout', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json'
        },
        body: JSON.stringify(checkoutData)
    })
    .then(res => res.json())
    .then(data => {
        btnConfirm.disabled = false;
        
        if (data.error) {
            showToast(data.error, 'danger');
            return;
        }
        
        showToast(`تم بيع الفاتورة [${data.invoice_number}] بنجاح!`);
        
        // Hide Checkout Modal
        bootstrap.Modal.getInstance(document.getElementById('checkoutModal')).hide();
        
        // Populate Thermal Receipt print view
        showPrintPreview(data);
        
        // Clear terminal state
        cart = [];
        discount = 0.0;
        customerId = '';
        paidAmount = 0.0;
        document.getElementById('discount-input').value = '0';
        document.getElementById('customer-select').value = '';
        renderCart();
        
        // Refresh product stock local mapping with remaining stocks
        // In local, we can just trigger window reload or manually adjust product stock list:
        data.items_deducted = checkoutData.items;
        data.items_deducted.forEach(d => {
            const itemMatch = productsList.find(p => p.id === d.product_id);
            if (itemMatch) {
                itemMatch.stock -= d.qty;
            }
        });
        filterProducts();
    })
    .catch(err => {
        btnConfirm.disabled = false;
        showToast('حدث خطأ أثناء الاتصال بالخادم وحفظ الفاتورة.', 'danger');
        console.error(err);
    });
}

function showPrintPreview(invoice) {
    const printSection = document.getElementById('print-receipt-section');
    if (!printSection) return;
    
    const items = cart.length > 0 ? cart : (invoice.items || []);
    let itemsRows = '';
    items.forEach(item => {
        const qty = parseFloat(item.qty || 0);
        const price = parseFloat(item.price || item.selling_price || 0);
        const total = parseFloat(item.total || (qty * price) || 0);
        itemsRows += `
            <tr style="font-size: 13px;">
                <td style="text-align: right; padding: 5px 0; font-weight: normal; color: #000;">${item.name}</td>
                <td style="text-align: center; padding: 5px 0; font-weight: normal; color: #000;">${qty}</td>
                <td style="text-align: left; padding: 5px 0; font-weight: normal; color: #000;">${total.toFixed(2)}</td>
            </tr>
        `;
    });
    
    const cust = customersList.find(c => c.id === customerId);
    const customerName = cust ? cust.name : 'عميل نقدي / عام';
    
    const settings = window.storeSettings || {
        storeName: 'فاتورتي',
        logoPath: '',
        phone: '',
        address: '',
        currency: 'ر.س',
        footerText: 'شكراً لزيارتكم!'
    };
    
    let formattedDate = invoice.created_at || new Date().toLocaleString('ar-EG');
    
    // Format payment method text
    const payMethodText = invoice.payment_method === 'cash' ? 'نقدي' : invoice.payment_method === 'card' ? 'مدى' : invoice.payment_method === 'credit' ? 'آجل' : 'تحويل';
    
    printSection.innerHTML = `
        <div class="thermal-receipt" style="direction: rtl; text-align: center; font-family: 'Courier New', Courier, monospace, sans-serif; color: #000; width: 100%; max-width: 80mm; margin: 0 auto; padding: 4mm; box-sizing: border-box; background-color: #fff; line-height: 1.4; font-size: 13px;">
            
            ${settings.logoPath ? `<img src="${settings.logoPath}" alt="Logo" style="max-height: 60px; width: auto; object-fit: contain; margin-bottom: 8px; filter: grayscale(100%);"><br>` : ''}
            
            <h1 style="margin: 0; font-size: 24px; font-weight: bold; font-family: 'Tajawal', 'Outfit', sans-serif; letter-spacing: 0.5px; color: #000;">${settings.storeName}</h1>
            <p style="margin: 4px 0 2px 0; font-size: 14px; font-weight: normal; font-family: 'Tajawal', sans-serif; color: #000;">فاتورة مبيعات مبسطة</p>
            <p style="margin: 2px 0; font-size: 13px; color: #000;">تاريخ: ${formattedDate}</p>
            <h2 style="margin: 4px 0; font-size: 15px; font-weight: bold; color: #000;">رقم الفاتورة: ${invoice.invoice_number}</h2>
            
            <div style="border-top: 1px dashed #000; margin: 8px 0;"></div>
            
            <div style="text-align: right; font-size: 13px; line-height: 1.6; margin-bottom: 8px; color: #000;">
                <div style="display: flex; justify-content: space-between;">
                    <span><strong>العميل:</strong> ${customerName}</span>
                </div>
                <div style="display: flex; justify-content: space-between;">
                    <span><strong>الكاشير:</strong> ${window.currentUsername || 'admin'}</span>
                </div>
            </div>
            
            <table style="width: 100%; border-collapse: collapse; margin-top: 5px;">
                <thead>
                    <tr style="font-weight: bold; font-size: 13px; color: #000;">
                        <th style="text-align: right; padding-bottom: 5px; width: 50%; border-bottom: 1.5px dotted #000; font-weight: bold;">الصنف</th>
                        <th style="text-align: center; padding-bottom: 5px; width: 20%; border-bottom: 1.5px dotted #000; font-weight: bold;">الكمية</th>
                        <th style="text-align: left; padding-bottom: 5px; width: 30%; border-bottom: 1.5px dotted #000; font-weight: bold;">المجموع</th>
                    </tr>
                </thead>
                <tbody>
                    ${itemsRows}
                </tbody>
            </table>
            
            <div style="border-top: 1px dotted #000; margin: 8px 0 4px 0;"></div>
            
            <div style="font-size: 13px; line-height: 1.7; text-align: right; color: #000;">
                <div style="display: flex; justify-content: space-between; margin-bottom: 2px;">
                    <span>المجموع الفرعي:</span>
                    <span>${parseFloat(invoice.total_amount || 0).toFixed(2)} ${settings.currency}</span>
                </div>
                <div style="display: flex; justify-content: space-between; margin-bottom: 2px;">
                    <span>الخصم:</span>
                    <span>${parseFloat(invoice.discount || 0).toFixed(2)} ${settings.currency}</span>
                </div>
                <div style="display: flex; justify-content: space-between; font-weight: bold; font-size: 14px; margin-bottom: 2px; border-bottom: 1px dotted #000; padding-bottom: 2px;">
                    <span>المبلغ المطلوب:</span>
                    <span>${parseFloat(invoice.payable_amount || 0).toFixed(2)} ${settings.currency}</span>
                </div>
                <div style="display: flex; justify-content: space-between; margin-bottom: 2px;">
                    <span>المدفوع:</span>
                    <span>${parseFloat(invoice.paid_amount || 0).toFixed(2)} ${settings.currency}</span>
                </div>
                <div style="display: flex; justify-content: space-between; margin-bottom: 2px;">
                    <span>المتبقي (الآجل):</span>
                    <span>${parseFloat(invoice.due_amount || 0).toFixed(2)} ${settings.currency}</span>
                </div>
                <div style="display: flex; justify-content: space-between; margin-bottom: 2px;">
                    <span>طريقة الدفع:</span>
                    <span>${payMethodText}</span>
                </div>
            </div>
            
            <div style="border-top: 1px dashed #000; margin: 10px 0 6px 0;"></div>
            
            <div style="text-align: center; font-size: 13px; font-weight: bold; line-height: 1.5; color: #000;">
                <div>شكراً لزيارتكم!</div>
                <div style="font-size: 11px; font-weight: normal; margin-top: 2px; color: #333;">
                    نظام مبيعات محلي ${settings.storeName}
                </div>
            </div>
        </div>
    `;
    
    window.print();
}

// Suspend and Resume functions
function suspendCart() {
    if (cart.length === 0) return;
    
    const checkoutData = {
        items: cart,
        customer_id: customerId,
        discount: discount
    };
    
    fetch('/sales/pos/suspend', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json'
        },
        body: JSON.stringify(checkoutData)
    })
    .then(res => res.json())
    .then(data => {
        if (data.success) {
            showToast('تم تعليق السلة الحالية بنجاح.');
            cart = [];
            discount = 0.0;
            customerId = '';
            document.getElementById('discount-input').value = '0';
            document.getElementById('customer-select').value = '';
            renderCart();
        }
    });
}

function openSuspendedCartsModal() {
    fetch('/sales/pos/suspended')
    .then(res => res.json())
    .then(carts => {
        const listDiv = document.getElementById('suspended-carts-list');
        listDiv.innerHTML = '';
        
        if (carts.length === 0) {
            listDiv.innerHTML = '<p class="text-muted text-center py-3 mb-0">لا توجد سلات معلقة حالياً.</p>';
        } else {
            carts.forEach(c => {
                const itemNames = c.items.map(i => `${i.name} (x${i.qty})`).join(', ');
                const itemDiv = document.createElement('div');
                itemDiv.className = 'glass-card mb-2 p-3 d-flex justify-content-between align-items-center';
                itemDiv.style.transform = 'none'; // Disable hover scale
                itemDiv.innerHTML = `
                    <div>
                        <div class="fw-bold">سلة معلقة #${c.id} - ${c.time}</div>
                        <div class="text-muted small">${itemNames}</div>
                    </div>
                    <div class="d-flex gap-2">
                        <button class="btn btn-sm btn-primary" onclick="resumeCart('${c.id}')">استعادة</button>
                        <button class="btn btn-sm btn-outline-danger" onclick="deleteSuspendedCart('${c.id}')">حذف</button>
                    </div>
                `;
                listDiv.appendChild(itemDiv);
            });
        }
        
        const modal = new bootstrap.Modal(document.getElementById('suspendedCartsModal'));
        modal.show();
    });
}

function resumeCart(cartId) {
    fetch('/sales/pos/suspended')
    .then(res => res.json())
    .then(carts => {
        const found = carts.find(c => c.id === cartId);
        if (found) {
            cart = found.items;
            customerId = found.customer_id;
            discount = found.discount;
            
            document.getElementById('customer-select').value = customerId;
            document.getElementById('discount-input').value = discount;
            renderCart();
            
            // Delete suspended cart from server
            deleteSuspendedCartSilent(cartId);
            
            // Hide Suspended Modal
            bootstrap.Modal.getInstance(document.getElementById('suspendedCartsModal')).hide();
            showToast('تم استعادة السلة المعلقة.');
        }
    });
}

function deleteSuspendedCart(cartId) {
    if (confirm('هل أنت متأكد من حذف هذه السلة المعلقة؟')) {
        deleteSuspendedCartSilent(cartId).then(() => {
            openSuspendedCartsModal(); // reload modal list
            showToast('تم حذف السلة المعلقة بنجاح.', 'warning');
        });
    }
}

function deleteSuspendedCartSilent(cartId) {
    return fetch(`/sales/pos/suspended/${cartId}`, {
        method: 'DELETE'
    });
}

// Hotkey shortcuts F1 / F2 / F3 / F4 / Esc
function setupHotkeys() {
    document.addEventListener('keydown', (e) => {
        if (e.key === 'F1') {
            e.preventDefault();
            focusSearch();
            showToast('تم تركيز شريط البحث (F1)');
        } else if (e.key === 'F2') {
            e.preventDefault();
            if (cart.length > 0) {
                openCheckoutModal();
            } else {
                showToast('السلة فارغة، لا يمكن الدفع.', 'warning');
            }
        } else if (e.key === 'F3') {
            e.preventDefault();
            suspendCart();
        } else if (e.key === 'F4') {
            e.preventDefault();
            openSuspendedCartsModal();
        } else if (e.key === 'Escape') {
            // Close active modals if any
            const modals = document.querySelectorAll('.modal.show');
            modals.forEach(m => {
                const inst = bootstrap.Modal.getInstance(m);
                if (inst) inst.hide();
            });
            // Clear search input
            const input = document.getElementById('search-input');
            if (input && document.activeElement === input) {
                input.value = '';
                filterProducts();
            }
        }
    });
}

// Barcode scanner logic (keyboard emulation)
function setupBarcodeScanner() {
    let barcodeString = '';
    let lastKeyTime = Date.now();
    
    document.addEventListener('keypress', (e) => {
        // Barcode scanners enter text very rapidly. 
        // If keys are hit within < 30ms of each other, it's highly likely from a scanner.
        const currentTime = Date.now();
        const diff = currentTime - lastKeyTime;
        lastKeyTime = currentTime;
        
        // Enter key signals end of barcode scan
        if (e.key === 'Enter') {
            if (barcodeString.length >= 4 && diff < 50) {
                e.preventDefault();
                processScannedBarcode(barcodeString);
                barcodeString = '';
            } else {
                // Ignore small barcodes or slow keys
                barcodeString = '';
            }
            return;
        }
        
        if (diff < 50) {
            barcodeString += e.key;
        } else {
            // Slow type: reset.
            barcodeString = e.key;
        }
    });
}

function processScannedBarcode(barcode) {
    barcode = barcode.trim();
    // Search products for matching barcode
    const prod = productsList.find(p => p.barcode === barcode);
    if (prod) {
        addToCart(prod);
    } else {
        showToast(`لم يتم العثور على منتج بالباركود: ${barcode}`, 'danger');
    }
}

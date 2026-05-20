from flask import Blueprint, render_template, request, redirect, url_for, session, flash, jsonify
import uuid
import json
from datetime import datetime
from utils.db import load_table, save_table, insert_row, update_row
from modules.users.users import login_required, permission_required
from modules.products.products import log_product_movement
from modules.customers.customers import log_customer_transaction

sales_bp = Blueprint('sales', __name__)

# Temporary in-memory storage for suspended carts (resets on server restart, which is fine for local POS)
# It can also be managed in localStorage (handled in pos.js) but this API helps backup and view.
SUSPENDED_CARTS = {}

def generate_invoice_number():
    df = load_table('sales')
    if df.empty:
        return "INV-10001"
    last_inv = df.iloc[-1]['invoice_number']
    try:
        if last_inv.startswith("INV-"):
            num = int(last_inv.split("-")[1])
            return f"INV-{num + 1}"
    except:
        pass
    import time
    return "INV-" + str(int(time.time()))[-5:]

@sales_bp.route('/pos')
@login_required
@permission_required('sales')
def pos_interface():
    products_df = load_table('products')
    products = products_df.to_dict(orient='records')
    
    customers_df = load_table('customers')
    customers = customers_df.to_dict(orient='records')
    
    # Get categories of active products
    categories = sorted(list(set(products_df['category'].dropna().unique())))
    categories = [c for c in categories if c]
    
    return render_template('pos.html', products=products, customers=customers, categories=categories)

@sales_bp.route('/sales/pos/checkout', methods=['POST'])
@login_required
@permission_required('sales')
def pos_checkout():
    data = request.get_json()
    if not data:
        return jsonify({'error': 'بيانات غير صالحة'}), 400
        
    customer_id = data.get('customer_id', '')  # empty means cash customer
    items = data.get('items', [])
    discount = float(data.get('discount', 0) or 0)
    paid_amount = float(data.get('paid_amount', 0) or 0)
    payment_method = data.get('payment_method', 'cash')  # 'cash', 'card', 'transfer', 'wallet', 'credit'
    payment_details = data.get('payment_details', '').strip()
    
    if not items:
        return jsonify({'error': 'السلة فارغة'}), 400
        
    shift_id = session.get('shift_id')
    if not shift_id:
        return jsonify({'error': 'يجب فتح الوردية أولاً لإتمام عمليات البيع'}), 400
        
    products_df = load_table('products')
    customers_df = load_table('customers')
    
    total_amount = 0.0
    processed_items = []
    
    # Validate items and stock
    for item in items:
        prod_id = item.get('product_id')
        qty = float(item.get('qty', 0))
        
        prod_rows = products_df[products_df['id'] == prod_id]
        if prod_rows.empty:
            return jsonify({'error': f'المنتج غير موجود في قاعدة البيانات'}), 400
            
        prod = prod_rows.iloc[0]
        selling_price = float(prod['selling_price'])
        
        # Check stock limits (except if weighable or negative stocks allowed, but let's prevent selling unavailable quantities)
        current_stock = float(prod['stock'])
        if current_stock < qty:
            return jsonify({'error': f'الكمية المطلوبة من [{prod["name"]}] غير متوفرة. المتاح: {current_stock}'}), 400
            
        line_total = qty * selling_price
        total_amount += line_total
        
        processed_items.append({
            'product_id': prod_id,
            'name': prod['name'],
            'unit': prod['unit'],
            'qty': qty,
            'price': selling_price,
            'purchase_price': float(prod['purchase_price']),
            'total': line_total
        })
        
    payable_amount = max(0.0, total_amount - discount)
    due_amount = max(0.0, payable_amount - paid_amount)
    
    # Check Customer Credit Limit if payment_method is credit or there is remaining debt
    if (payment_method == 'credit' or due_amount > 0) and customer_id:
        cust_rows = customers_df[customers_df['id'] == customer_id]
        if cust_rows.empty:
            return jsonify({'error': 'العميل المختار للبيع الآجل غير موجود'}), 400
            
        cust = cust_rows.iloc[0]
        credit_limit = float(cust['credit_limit'])
        current_balance = float(cust['balance'])
        projected_balance = current_balance + due_amount
        
        if credit_limit > 0 and projected_balance > credit_limit:
            return jsonify({'error': f'عذرًا، العميل تجاوز الحد الائتماني المسموح به. المتبقي المسموح: {max(0.0, credit_limit - current_balance)}'}), 400
            
    # Deduct products stock
    for item in processed_items:
        prod_id = item['product_id']
        qty = item['qty']
        
        prod_idx = products_df[products_df['id'] == prod_id].index[0]
        old_stock = float(products_df.at[prod_idx, 'stock'])
        new_stock = old_stock - qty
        
        products_df.at[prod_idx, 'stock'] = new_stock
        log_product_movement(prod_id, 'sale', -qty, old_stock, new_stock, f'فاتورة بيع رقم: {generate_invoice_number()}')
        
    save_table('products', products_df)
    
    # Update Customer balance if there is a debt
    if due_amount > 0 and customer_id:
        cust_idx = customers_df[customers_df['id'] == customer_id].index[0]
        old_bal = float(customers_df.at[cust_idx, 'balance'])
        new_bal = old_bal + due_amount
        
        customers_df.at[cust_idx, 'balance'] = new_bal
        save_table('customers', customers_df)
        log_customer_transaction(customer_id, 'sale_credit', due_amount, old_bal, new_bal, f'فاتورة بيع آجل رقم {generate_invoice_number()}')
        
    # Record paid amount to Treasury if paid_amount > 0
    treasury_tx_id = ''
    if paid_amount > 0:
        treasury_df = load_table('treasury')
        current_treasury_balance = 0.0
        if not treasury_df.empty:
            current_treasury_balance = float(treasury_df.iloc[-1]['balance_after'])
            
        new_treasury_balance = current_treasury_balance + paid_amount
        treasury_tx_id = str(uuid.uuid4())
        
        invoice_num = generate_invoice_number()
        treasury_row = {
            'id': treasury_tx_id,
            'type': 'sale_revenue',
            'amount': paid_amount,
            'balance_after': new_treasury_balance,
            'description': f"مبيعات فاتورة رقم: {invoice_num}",
            'user_id': session.get('user_id', ''),
            'shift_id': shift_id,
            'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        }
        insert_row('treasury', treasury_row)
        
    # Save Sale Invoice
    sale_id = str(uuid.uuid4())
    invoice_num = generate_invoice_number()
    
    sale_row = {
        'id': sale_id,
        'invoice_number': invoice_num,
        'customer_id': customer_id or 'cash',
        'items': json.dumps(processed_items),
        'total_amount': total_amount,
        'discount': discount,
        'payable_amount': payable_amount,
        'paid_amount': paid_amount,
        'payment_method': payment_method,
        'payment_details': payment_details,
        'treasury_transaction_id': treasury_tx_id,
        'user_id': session.get('user_id', ''),
        'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    }
    insert_row('sales', sale_row)
    
    # Run backup to protect data
    from utils.backup import run_backup
    run_backup()
    
    return jsonify({
        'success': True,
        'invoice_number': invoice_num,
        'sale_id': sale_id,
        'total_amount': total_amount,
        'discount': discount,
        'payable_amount': payable_amount,
        'paid_amount': paid_amount,
        'due_amount': due_amount,
        'payment_method': payment_method,
        'created_at': sale_row['created_at']
    })

@sales_bp.route('/sales/pos/suspend', methods=['POST'])
@login_required
@permission_required('sales')
def suspend_cart():
    data = request.get_json()
    if not data or 'items' not in data:
        return jsonify({'error': 'بيانات السلة غير صالحة'}), 400
        
    cart_id = str(uuid.uuid4())[:8]
    SUSPENDED_CARTS[cart_id] = {
        'id': cart_id,
        'items': data['items'],
        'customer_id': data.get('customer_id', ''),
        'discount': float(data.get('discount', 0) or 0),
        'time': datetime.now().strftime('%H:%M:%S')
    }
    return jsonify({'success': True, 'cart_id': cart_id})

@sales_bp.route('/sales/pos/suspended', methods=['GET'])
@login_required
@permission_required('sales')
def list_suspended_carts():
    return jsonify(list(SUSPENDED_CARTS.values()))

@sales_bp.route('/sales/pos/suspended/<cart_id>', methods=['DELETE'])
@login_required
@permission_required('sales')
def delete_suspended_cart(cart_id):
    if cart_id in SUSPENDED_CARTS:
        del SUSPENDED_CARTS[cart_id]
        return jsonify({'success': True})
    return jsonify({'error': 'السلة المعلقة غير موجودة'}), 404

@sales_bp.route('/sales/history')
@login_required
@permission_required('sales')
def sales_history():
    sales_df = load_table('sales')
    sales = sales_df.to_dict(orient='records')
    
    customers_df = load_table('customers')
    customer_map = dict(zip(customers_df['id'], customers_df['name']))
    customer_map['cash'] = 'عميل نقدي / عام'
    
    users_df = load_table('users')
    user_map = dict(zip(users_df['id'], users_df['username']))
    
    enriched = []
    for s in sales:
        s_items = []
        try:
            s_items = json.loads(s['items'])
        except:
            s_items = []
            
        enriched.append({
            'id': s['id'],
            'invoice_number': s['invoice_number'],
            'customer_name': customer_map.get(s['customer_id'], 'عميل نقدي / عام'),
            'total_amount': s['total_amount'],
            'discount': s['discount'],
            'payable_amount': s['payable_amount'],
            'paid_amount': s['paid_amount'],
            'due_amount': float(s['payable_amount']) - float(s['paid_amount']),
            'payment_method': s['payment_method'],
            'username': user_map.get(s['user_id'], 'غير معروف'),
            'created_at': s['created_at'],
            'items_count': len(s_items)
        })
        
    enriched.sort(key=lambda x: x['created_at'], reverse=True)
    return render_template('sales/list.html', sales=enriched)

@sales_bp.route('/sales/view/<sale_id>')
@login_required
@permission_required('sales')
def view_invoice(sale_id):
    sales_df = load_table('sales')
    s_rows = sales_df[sales_df['id'] == sale_id]
    if s_rows.empty:
        return "الفاتورة غير موجودة", 404
        
    sale = s_rows.iloc[0].to_dict()
    sale['items'] = json.loads(sale['items'])
    sale['due_amount'] = float(sale['payable_amount']) - float(sale['paid_amount'])
    
    customers_df = load_table('customers')
    cust_rows = customers_df[customers_df['id'] == sale['customer_id']]
    sale['customer_name'] = cust_rows.iloc[0]['name'] if not cust_rows.empty else 'عميل نقدي / عام'
    sale['customer_phone'] = cust_rows.iloc[0]['phone'] if not cust_rows.empty else ''
    
    users_df = load_table('users')
    u_rows = users_df[users_df['id'] == sale['user_id']]
    sale['username'] = u_rows.iloc[0]['username'] if not u_rows.empty else 'غير معروف'
    
    return render_template('sales/view.html', sale=sale)

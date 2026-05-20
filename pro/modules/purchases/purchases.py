from flask import Blueprint, render_template, request, redirect, url_for, session, flash, jsonify
import uuid
import json
from datetime import datetime
from utils.db import load_table, save_table, insert_row, update_row
from modules.users.users import login_required, permission_required
from modules.products.products import log_product_movement
from modules.suppliers.suppliers import log_supplier_transaction

purchases_bp = Blueprint('purchases', __name__)

@purchases_bp.route('/purchases')
@login_required
@permission_required('purchases')
def list_purchases():
    purchases_df = load_table('purchases')
    purchases = purchases_df.to_dict(orient='records')
    
    # Enrich purchases with supplier name
    suppliers_df = load_table('suppliers')
    supplier_map = dict(zip(suppliers_df['id'], suppliers_df['name']))
    
    users_df = load_table('users')
    user_map = dict(zip(users_df['id'], users_df['username']))
    
    enriched = []
    for p in purchases:
        p_items = []
        try:
            p_items = json.loads(p['items'])
        except:
            p_items = []
            
        enriched.append({
            'id': p['id'],
            'invoice_number': p['invoice_number'],
            'supplier_name': supplier_map.get(p['supplier_id'], 'مورد عام / نقدي'),
            'total_amount': p['total_amount'],
            'paid_amount': p['paid_amount'],
            'payment_method': p['payment_method'],
            'username': user_map.get(p['user_id'], 'غير معروف'),
            'created_at': p['created_at'],
            'items_count': len(p_items)
        })
        
    # Sort by created_at descending
    enriched.sort(key=lambda x: x['created_at'], reverse=True)
    return render_template('purchases/list.html', purchases=enriched)

@purchases_bp.route('/purchases/new', methods=['GET'])
@login_required
@permission_required('purchases')
def new_purchase_form():
    suppliers_df = load_table('suppliers')
    suppliers = suppliers_df.to_dict(orient='records')
    
    products_df = load_table('products')
    products = products_df.to_dict(orient='records')
    
    return render_template('purchases/new.html', suppliers=suppliers, products=products)

@purchases_bp.route('/purchases/new', methods=['POST'])
@login_required
@permission_required('purchases')
def create_purchase():
    data = request.get_json()
    if not data:
        return jsonify({'error': 'بيانات الطلب غير صالحة'}), 400
        
    supplier_id = data.get('supplier_id', '')
    invoice_number = data.get('invoice_number', '').strip()
    items = data.get('items', [])
    paid_amount = float(data.get('paid_amount', 0) or 0)
    payment_method = data.get('payment_method', 'cash')  # 'cash', 'credit', 'bank'
    
    if not items:
        return jsonify({'error': 'لا يمكن حفظ فاتورة شراء بدون منتجات'}), 400
        
    # Check if cashier has an open shift
    shift_id = session.get('shift_id')
    if not shift_id:
        return jsonify({'error': 'يجب فتح الوردية أولاً لإتمام عمليات الشراء'}), 400
        
    products_df = load_table('products')
    suppliers_df = load_table('suppliers')
    
    # Check if invoice number is provided, otherwise generate one
    if not invoice_number:
        import time
        invoice_number = "PUR-" + str(int(time.time()))[-8:]
        
    total_amount = 0.0
    processed_items = []
    
    # Process items and calculate totals
    for item in items:
        prod_id = item.get('product_id')
        qty = float(item.get('qty', 0))
        price = float(item.get('price', 0))
        
        prod_rows = products_df[products_df['id'] == prod_id]
        if prod_rows.empty:
            return jsonify({'error': f'المنتج المعرف بـ {prod_id} غير موجود'}), 400
            
        prod = prod_rows.iloc[0]
        line_total = qty * price
        total_amount += line_total
        
        processed_items.append({
            'product_id': prod_id,
            'name': prod['name'],
            'qty': qty,
            'price': price,
            'total': line_total
        })
        
    due_amount = total_amount - paid_amount
    
    # Update products stock
    for item in processed_items:
        prod_id = item['product_id']
        qty = item['qty']
        price = item['price']
        
        prod_idx = products_df[products_df['id'] == prod_id].index[0]
        old_stock = float(products_df.at[prod_idx, 'stock'])
        new_stock = old_stock + qty
        
        # Update cost price to the new purchase price and increment stock
        products_df.at[prod_idx, 'stock'] = new_stock
        products_df.at[prod_idx, 'purchase_price'] = price
        
        # Log stock movement
        log_product_movement(prod_id, 'purchase', qty, old_stock, new_stock, f'فاتورة شراء رقم: {invoice_number}')
        
    save_table('products', products_df)
    
    # Update Supplier balance if credit purchase
    if due_amount > 0 and supplier_id:
        sup_rows = suppliers_df[suppliers_df['id'] == supplier_id]
        if not sup_rows.empty:
            sup = sup_rows.iloc[0]
            old_bal = float(sup['balance'])
            new_bal = old_bal + due_amount  # Positive balance means we owe the supplier
            
            update_row('suppliers', 'id', supplier_id, {'balance': new_bal})
            log_supplier_transaction(supplier_id, 'purchase_credit', due_amount, old_bal, new_bal, f'فاتورة شراء آجل رقم {invoice_number}')
            
    # Record paid amount in Treasury if > 0
    if paid_amount > 0:
        treasury_df = load_table('treasury')
        current_treasury_balance = 0.0
        if not treasury_df.empty:
            current_treasury_balance = float(treasury_df.iloc[-1]['balance_after'])
            
        if current_treasury_balance < paid_amount:
            # We fail the process because there is not enough cash in treasury to pay
            # Rollback: actually we should validate this BEFORE making changes. 
            # In a local app, we can just warn or proceed (allowing negative treasury balances for purchases, 
            # but let's prevent it or allow it. In retail, buying stock can go beyond drawer cash if paid from owner pocket, 
            # but let's allow it and warn or log). We'll allow it and make treasury balance lower.
            pass
            
        new_treasury_balance = current_treasury_balance - paid_amount
        treasury_tx_id = str(uuid.uuid4())
        
        treasury_row = {
            'id': treasury_tx_id,
            'type': 'purchase_expense',
            'amount': paid_amount,
            'balance_after': new_treasury_balance,
            'description': f"شراء بضاعة فاتورة رقم: {invoice_number}",
            'user_id': session.get('user_id', ''),
            'shift_id': shift_id,
            'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        }
        insert_row('treasury', treasury_row)
        
    # Save Purchase Invoice
    purchase_id = str(uuid.uuid4())
    purchase_row = {
        'id': purchase_id,
        'invoice_number': invoice_number,
        'supplier_id': supplier_id,
        'items': json.dumps(processed_items),
        'total_amount': total_amount,
        'paid_amount': paid_amount,
        'payment_method': payment_method,
        'user_id': session.get('user_id', ''),
        'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    }
    insert_row('purchases', purchase_row)
    
    # Run backup to protect data
    from utils.backup import run_backup
    run_backup()
    
    return jsonify({'success': True, 'invoice_number': invoice_number, 'purchase_id': purchase_id})

@purchases_bp.route('/purchases/view/<purchase_id>')
@login_required
@permission_required('purchases')
def view_purchase(purchase_id):
    purchases_df = load_table('purchases')
    p_rows = purchases_df[purchases_df['id'] == purchase_id]
    if p_rows.empty:
        return "الفاتورة غير موجودة", 404
        
    purchase = p_rows.iloc[0].to_dict()
    purchase['items'] = json.loads(purchase['items'])
    
    suppliers_df = load_table('suppliers')
    sup_rows = suppliers_df[suppliers_df['id'] == purchase['supplier_id']]
    purchase['supplier_name'] = sup_rows.iloc[0]['name'] if not sup_rows.empty else 'مورد عام / نقدي'
    
    users_df = load_table('users')
    u_rows = users_df[users_df['id'] == purchase['user_id']]
    purchase['username'] = u_rows.iloc[0]['username'] if not u_rows.empty else 'غير معروف'
    
    return render_template('purchases/view.html', purchase=purchase)

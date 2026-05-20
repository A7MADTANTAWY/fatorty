from flask import Blueprint, render_template, request, redirect, url_for, session, flash, jsonify
import uuid
from datetime import datetime
from utils.db import load_table, save_table, insert_row, update_row, delete_row
from modules.users.users import login_required, permission_required

customers_bp = Blueprint('customers', __name__)

def log_customer_transaction(customer_id, tx_type, amount, old_balance, new_balance, notes):
    log_row = {
        'id': str(uuid.uuid4()),
        'customer_id': str(customer_id),
        'type': str(tx_type),  # 'sale_credit', 'payment', 'refund', 'init'
        'amount': float(amount),
        'old_balance': float(old_balance),
        'new_balance': float(new_balance),
        'notes': str(notes),
        'user_id': str(session.get('user_id', '')),
        'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    }
    insert_row('customer_history', log_row)

@customers_bp.route('/customers')
@login_required
@permission_required('customers')
def list_customers():
    customers_df = load_table('customers')
    customers = customers_df.to_dict(orient='records')
    return render_template('customers/list.html', customers=customers)

@customers_bp.route('/customers/add', methods=['POST'])
@login_required
@permission_required('customers')
def add_customer():
    name = request.form.get('name', '').strip()
    phone = request.form.get('phone', '').strip()
    email = request.form.get('email', '').strip()
    credit_limit = float(request.form.get('credit_limit', 0) or 0)
    balance = float(request.form.get('balance', 0) or 0)  # Starting debt
    
    if not name:
        flash('اسم العميل مطلوب.', 'danger')
        return redirect(url_for('customers.list_customers'))
        
    customer_id = str(uuid.uuid4())
    new_customer = {
        'id': customer_id,
        'name': name,
        'phone': phone,
        'email': email,
        'credit_limit': credit_limit,
        'balance': balance,
        'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    }
    insert_row('customers', new_customer)
    
    if balance != 0:
        log_customer_transaction(customer_id, 'init', balance, 0.0, balance, 'رصيد افتتاحي عند إنشاء العميل')
        
    flash('تم إضافة العميل بنجاح.', 'success')
    return redirect(url_for('customers.list_customers'))

@customers_bp.route('/customers/edit/<customer_id>', methods=['POST'])
@login_required
@permission_required('customers')
def edit_customer(customer_id):
    name = request.form.get('name', '').strip()
    phone = request.form.get('phone', '').strip()
    email = request.form.get('email', '').strip()
    credit_limit = float(request.form.get('credit_limit', 0) or 0)
    
    if not name:
        flash('اسم العميل مطلوب.', 'danger')
        return redirect(url_for('customers.list_customers'))
        
    update_data = {
        'name': name,
        'phone': phone,
        'email': email,
        'credit_limit': credit_limit
    }
    update_row('customers', 'id', customer_id, update_data)
    flash('تم تعديل بيانات العميل بنجاح.', 'success')
    return redirect(url_for('customers.list_customers'))

@customers_bp.route('/customers/delete/<customer_id>', methods=['POST'])
@login_required
@permission_required('customers')
def delete_customer(customer_id):
    customers_df = load_table('customers')
    cust_row = customers_df[customers_df['id'] == customer_id]
    if not cust_row.empty:
        cust = cust_row.iloc[0]
        if float(cust['balance']) != 0:
            flash('لا يمكن حذف عميل لديه رصيد غير صفري في الحساب.', 'danger')
            return redirect(url_for('customers.list_customers'))
            
        delete_row('customers', 'id', customer_id)
        flash('تم حذف العميل بنجاح.', 'success')
    else:
        flash('العميل غير موجود.', 'danger')
    return redirect(url_for('customers.list_customers'))

@customers_bp.route('/customers/statement/<customer_id>')
@login_required
@permission_required('customers')
def customer_statement(customer_id):
    customers_df = load_table('customers')
    cust_row = customers_df[customers_df['id'] == customer_id]
    if cust_row.empty:
        return jsonify({'error': 'العميل غير موجود'}), 404
        
    customer = cust_row.iloc[0].to_dict()
    
    history_df = load_table('customer_history')
    cust_history = history_df[history_df['customer_id'] == customer_id].sort_values(by='created_at', ascending=False)
    
    users_df = load_table('users')
    user_map = dict(zip(users_df['id'], users_df['username']))
    
    logs = []
    for _, row in cust_history.iterrows():
        logs.append({
            'type': row['type'],
            'amount': row['amount'],
            'old_balance': row['old_balance'],
            'new_balance': row['new_balance'],
            'notes': row['notes'],
            'username': user_map.get(row['user_id'], 'غير معروف'),
            'created_at': row['created_at']
        })
        
    return jsonify({'customer': customer, 'logs': logs})

@customers_bp.route('/customers/pay/<customer_id>', methods=['POST'])
@login_required
@permission_required('customers')
def pay_customer_debt(customer_id):
    amount = float(request.form.get('amount', 0) or 0)
    notes = request.form.get('notes', '').strip() or 'دفع جزء من الحساب آجل'
    
    if amount <= 0:
        flash('مبلغ الدفعة يجب أن يكون أكبر من الصفر.', 'danger')
        return redirect(url_for('customers.list_customers'))
        
    customers_df = load_table('customers')
    cust_row = customers_df[customers_df['id'] == customer_id]
    if cust_row.empty:
        flash('العميل غير موجود.', 'danger')
        return redirect(url_for('customers.list_customers'))
        
    # Check if cashier has an open shift
    shift_id = session.get('shift_id')
    if not shift_id:
        flash('يجب فتح الوردية أولاً لإجراء المعاملات المالية.', 'danger')
        return redirect(url_for('treasury.list_treasury'))
        
    cust = cust_row.iloc[0]
    old_balance = float(cust['balance'])
    new_balance = old_balance - amount
    
    # Update customer balance
    update_row('customers', 'id', customer_id, {'balance': new_balance})
    
    # Log customer ledger transaction
    log_customer_transaction(customer_id, 'payment', amount, old_balance, new_balance, notes)
    
    # Load and update treasury
    treasury_df = load_table('treasury')
    current_treasury_balance = 0.0
    if not treasury_df.empty:
        current_treasury_balance = float(treasury_df.iloc[-1]['balance_after'])
        
    new_treasury_balance = current_treasury_balance + amount
    treasury_tx_id = str(uuid.uuid4())
    
    treasury_row = {
        'id': treasury_tx_id,
        'type': 'customer_payment',
        'amount': amount,
        'balance_after': new_treasury_balance,
        'description': f"دفعة من حساب العميل: {cust['name']} - {notes}",
        'user_id': session.get('user_id', ''),
        'shift_id': shift_id,
        'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    }
    insert_row('treasury', treasury_row)
    
    flash(f"تم تسجيل دفعة العميل بمبلغ {amount} بنجاح وإضافتها للخزنة.", 'success')
    return redirect(url_for('customers.list_customers'))

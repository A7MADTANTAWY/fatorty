from flask import Blueprint, render_template, request, redirect, url_for, session, flash, jsonify
import uuid
from datetime import datetime
from utils.db import load_table, save_table, insert_row, update_row, delete_row
from modules.users.users import login_required, permission_required

suppliers_bp = Blueprint('suppliers', __name__)

def log_supplier_transaction(supplier_id, tx_type, amount, old_balance, new_balance, notes):
    log_row = {
        'id': str(uuid.uuid4()),
        'supplier_id': str(supplier_id),
        'type': str(tx_type),  # 'purchase_credit', 'payment', 'refund', 'init'
        'amount': float(amount),
        'old_balance': float(old_balance),
        'new_balance': float(new_balance),
        'notes': str(notes),
        'user_id': str(session.get('user_id', '')),
        'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    }
    insert_row('supplier_history', log_row)

@suppliers_bp.route('/suppliers')
@login_required
@permission_required('suppliers')
def list_suppliers():
    suppliers_df = load_table('suppliers')
    suppliers = suppliers_df.to_dict(orient='records')
    return render_template('suppliers/list.html', suppliers=suppliers)

@suppliers_bp.route('/suppliers/add', methods=['POST'])
@login_required
@permission_required('suppliers')
def add_supplier():
    name = request.form.get('name', '').strip()
    phone = request.form.get('phone', '').strip()
    email = request.form.get('email', '').strip()
    balance = float(request.form.get('balance', 0) or 0)  # Starting due to supplier
    
    if not name:
        flash('اسم المورد مطلوب.', 'danger')
        return redirect(url_for('suppliers.list_suppliers'))
        
    supplier_id = str(uuid.uuid4())
    new_supplier = {
        'id': supplier_id,
        'name': name,
        'phone': phone,
        'email': email,
        'balance': balance,
        'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    }
    insert_row('suppliers', new_supplier)
    
    if balance != 0:
        log_supplier_transaction(supplier_id, 'init', balance, 0.0, balance, 'رصيد افتتاحي عند إنشاء المورد')
        
    flash('تم إضافة المورد بنجاح.', 'success')
    return redirect(url_for('suppliers.list_suppliers'))

@suppliers_bp.route('/suppliers/edit/<supplier_id>', methods=['POST'])
@login_required
@permission_required('suppliers')
def edit_supplier(supplier_id):
    name = request.form.get('name', '').strip()
    phone = request.form.get('phone', '').strip()
    email = request.form.get('email', '').strip()
    
    if not name:
        flash('اسم المورد مطلوب.', 'danger')
        return redirect(url_for('suppliers.list_suppliers'))
        
    update_data = {
        'name': name,
        'phone': phone,
        'email': email
    }
    update_row('suppliers', 'id', supplier_id, update_data)
    flash('تم تعديل بيانات المورد بنجاح.', 'success')
    return redirect(url_for('suppliers.list_suppliers'))

@suppliers_bp.route('/suppliers/delete/<supplier_id>', methods=['POST'])
@login_required
@permission_required('suppliers')
def delete_supplier(supplier_id):
    suppliers_df = load_table('suppliers')
    sup_row = suppliers_df[suppliers_df['id'] == supplier_id]
    if not sup_row.empty:
        sup = sup_row.iloc[0]
        if float(sup['balance']) != 0:
            flash('لا يمكن حذف مورد لديه رصيد غير صفري في الحساب.', 'danger')
            return redirect(url_for('suppliers.list_suppliers'))
            
        delete_row('suppliers', 'id', supplier_id)
        flash('تم حذف المورد بنجاح.', 'success')
    else:
        flash('المورد غير موجود.', 'danger')
    return redirect(url_for('suppliers.list_suppliers'))

@suppliers_bp.route('/suppliers/statement/<supplier_id>')
@login_required
@permission_required('suppliers')
def supplier_statement(supplier_id):
    suppliers_df = load_table('suppliers')
    sup_row = suppliers_df[suppliers_df['id'] == supplier_id]
    if sup_row.empty:
        return jsonify({'error': 'المورد غير موجود'}), 404
        
    supplier = sup_row.iloc[0].to_dict()
    
    history_df = load_table('supplier_history')
    sup_history = history_df[history_df['supplier_id'] == supplier_id].sort_values(by='created_at', ascending=False)
    
    users_df = load_table('users')
    user_map = dict(zip(users_df['id'], users_df['username']))
    
    logs = []
    for _, row in sup_history.iterrows():
        logs.append({
            'type': row['type'],
            'amount': row['amount'],
            'old_balance': row['old_balance'],
            'new_balance': row['new_balance'],
            'notes': row['notes'],
            'username': user_map.get(row['user_id'], 'غير معروف'),
            'created_at': row['created_at']
        })
        
    return jsonify({'supplier': supplier, 'logs': logs})

@suppliers_bp.route('/suppliers/pay/<supplier_id>', methods=['POST'])
@login_required
@permission_required('suppliers')
def pay_supplier_debt(supplier_id):
    amount = float(request.form.get('amount', 0) or 0)
    notes = request.form.get('notes', '').strip() or 'دفع جزء من الحساب المورد'
    
    if amount <= 0:
        flash('مبلغ الدفعة يجب أن يكون أكبر من الصفر.', 'danger')
        return redirect(url_for('suppliers.list_suppliers'))
        
    suppliers_df = load_table('suppliers')
    sup_row = suppliers_df[suppliers_df['id'] == supplier_id]
    if sup_row.empty:
        flash('المورد غير موجود.', 'danger')
        return redirect(url_for('suppliers.list_suppliers'))
        
    # Check if cashier has an open shift
    shift_id = session.get('shift_id')
    if not shift_id:
        flash('يجب فتح الوردية أولاً لإجراء المعاملات المالية.', 'danger')
        return redirect(url_for('treasury.list_treasury'))
        
    # Check if there is enough cash in treasury
    treasury_df = load_table('treasury')
    current_treasury_balance = 0.0
    if not treasury_df.empty:
        current_treasury_balance = float(treasury_df.iloc[-1]['balance_after'])
        
    if current_treasury_balance < amount:
        flash(f'لا يوجد سيولة كافية بالخزنة. الرصيد الحالي: {current_treasury_balance}', 'danger')
        return redirect(url_for('suppliers.list_suppliers'))
        
    sup = sup_row.iloc[0]
    old_balance = float(sup['balance'])
    new_balance = old_balance - amount
    
    # Update supplier balance
    update_row('suppliers', 'id', supplier_id, {'balance': new_balance})
    
    # Log supplier ledger transaction
    log_supplier_transaction(supplier_id, 'payment', amount, old_balance, new_balance, notes)
    
    # Update treasury
    new_treasury_balance = current_treasury_balance - amount
    treasury_tx_id = str(uuid.uuid4())
    
    treasury_row = {
        'id': treasury_tx_id,
        'type': 'supplier_payment',
        'amount': amount,
        'balance_after': new_treasury_balance,
        'description': f"دفعة حساب إلى المورد: {sup['name']} - {notes}",
        'user_id': session.get('user_id', ''),
        'shift_id': shift_id,
        'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    }
    insert_row('treasury', treasury_row)
    
    flash(f"تم تسجيل الدفعة بمبلغ {amount} بنجاح وخصمها من الخزنة.", 'success')
    return redirect(url_for('suppliers.list_suppliers'))

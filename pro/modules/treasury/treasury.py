from flask import Blueprint, render_template, request, redirect, url_for, session, flash, jsonify
import uuid
from datetime import datetime
from utils.db import load_table, save_table, insert_row, update_row
from modules.users.users import login_required, permission_required

treasury_bp = Blueprint('treasury', __name__)

@treasury_bp.route('/treasury')
@login_required
@permission_required('treasury')
def list_treasury():
    # Load treasury transaction logs
    treasury_df = load_table('treasury')
    transactions = treasury_df.to_dict(orient='records')
    
    # Calculate current balance in treasury
    current_balance = 0.0
    if not treasury_df.empty:
        current_balance = float(treasury_df.iloc[-1]['balance_after'])
        
    # Get active shift
    shift_id = session.get('shift_id')
    active_shift = None
    if shift_id:
        shifts_df = load_table('shifts')
        s_rows = shifts_df[shifts_df['id'] == shift_id]
        if not s_rows.empty:
            active_shift = s_rows.iloc[0].to_dict()
            
            # Calculate current expected balance for active shift
            # sum shift opening + sum(sales cash/customer payments/deposits) - sum(purchases cash/supplier payments/withdrawals/expenses)
            txs_shift = treasury_df[treasury_df['shift_id'] == shift_id]
            expected = active_shift['opening_balance']
            
            for _, tx in txs_shift.iterrows():
                tx_type = tx['type']
                amount = float(tx['amount'])
                if tx_type in ['sale_revenue', 'deposit', 'customer_payment']:
                    expected += amount
                elif tx_type in ['purchase_expense', 'withdraw', 'supplier_payment', 'expense']:
                    expected -= amount
            active_shift['expected_balance'] = expected
            
    users_df = load_table('users')
    user_map = dict(zip(users_df['id'], users_df['username']))
    
    # Enrich transactions
    for tx in transactions:
        tx['username'] = user_map.get(tx['user_id'], 'غير معروف')
        
    transactions.sort(key=lambda x: x['created_at'], reverse=True)
    
    # Load expenses categories for dropdown
    expenses_df = load_table('expenses')
    expenses = expenses_df.to_dict(orient='records')
    for exp in expenses:
        exp['username'] = user_map.get(exp['user_id'], 'غير معروف')
    expenses.sort(key=lambda x: x['date'], reverse=True)
    
    return render_template('treasury/list.html', 
                           transactions=transactions, 
                           current_balance=current_balance, 
                           active_shift=active_shift,
                           expenses=expenses)

@treasury_bp.route('/treasury/shift/open', methods=['POST'])
@login_required
@permission_required('treasury')
def open_shift():
    opening_balance = float(request.form.get('opening_balance', 0) or 0)
    
    shifts_df = load_table('shifts')
    user_id = session.get('user_id')
    
    # Check if this user already has an open shift
    active = shifts_df[(shifts_df['user_id'] == user_id) & (shifts_df['status'] == 'open')]
    if not active.empty:
        session['shift_id'] = active.iloc[0]['id']
        flash('لديك وردية مفتوحة بالفعل.', 'warning')
        return redirect(url_for('treasury.list_treasury'))
        
    # Generate new shift
    shift_id = str(uuid.uuid4())
    new_shift = {
        'id': shift_id,
        'user_id': user_id,
        'opened_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'closed_at': '',
        'opening_balance': opening_balance,
        'expected_balance': opening_balance,
        'actual_balance': 0.0,
        'discrepancy': 0.0,
        'status': 'open'
    }
    insert_row('shifts', new_shift)
    session['shift_id'] = shift_id
    
    # Record opening transaction in treasury
    treasury_df = load_table('treasury')
    curr_balance = 0.0
    if not treasury_df.empty:
        curr_balance = float(treasury_df.iloc[-1]['balance_after'])
        
    new_balance = curr_balance + opening_balance
    treasury_tx_id = str(uuid.uuid4())
    
    treasury_row = {
        'id': treasury_tx_id,
        'type': 'deposit',
        'amount': opening_balance,
        'balance_after': new_balance,
        'description': 'افتتاح وردية جديدة - رصيد البداية',
        'user_id': user_id,
        'shift_id': shift_id,
        'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    }
    insert_row('treasury', treasury_row)
    
    flash('تم فتح الوردية بنجاح.', 'success')
    return redirect(url_for('treasury.list_treasury'))

@treasury_bp.route('/treasury/shift/close', methods=['POST'])
@login_required
@permission_required('treasury')
def close_shift():
    shift_id = session.get('shift_id')
    if not shift_id:
        flash('لا توجد وردية مفتوحة لإغلاقها.', 'danger')
        return redirect(url_for('treasury.list_treasury'))
        
    actual_balance = float(request.form.get('actual_balance', 0) or 0)
    
    shifts_df = load_table('shifts')
    shift_rows = shifts_df[shifts_df['id'] == shift_id]
    if shift_rows.empty:
        session.pop('shift_id', None)
        flash('خطأ في تحديد الوردية المفتوحة.', 'danger')
        return redirect(url_for('treasury.list_treasury'))
        
    shift = shift_rows.iloc[0]
    
    # Calculate expected balance based on treasury transactions for this shift
    treasury_df = load_table('treasury')
    txs_shift = treasury_df[treasury_df['shift_id'] == shift_id]
    
    expected = float(shift['opening_balance'])
    for _, tx in txs_shift.iterrows():
        tx_type = tx['type']
        amount = float(tx['amount'])
        if tx_type in ['sale_revenue', 'deposit', 'customer_payment']:
            expected += amount
        elif tx_type in ['purchase_expense', 'withdraw', 'supplier_payment', 'expense']:
            expected -= amount
            
    discrepancy = actual_balance - expected
    
    # Update shift data
    update_data = {
        'closed_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'expected_balance': expected,
        'actual_balance': actual_balance,
        'discrepancy': discrepancy,
        'status': 'closed'
    }
    update_row('shifts', 'id', shift_id, update_data)
    
    # Log close transaction in treasury (if discrepancy is not zero, record adjustment)
    if discrepancy != 0:
        treasury_df = load_table('treasury')
        curr_balance = 0.0
        if not treasury_df.empty:
            curr_balance = float(treasury_df.iloc[-1]['balance_after'])
            
        new_balance = curr_balance + discrepancy
        treasury_tx_id = str(uuid.uuid4())
        
        treasury_row = {
            'id': treasury_tx_id,
            'type': 'deposit' if discrepancy > 0 else 'withdraw',
            'amount': abs(discrepancy),
            'balance_after': new_balance,
            'description': f"تسوية فروقات إغلاق الوردية: {'عجز' if discrepancy < 0 else 'زيادة'}",
            'user_id': session.get('user_id'),
            'shift_id': shift_id,
            'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        }
        insert_row('treasury', treasury_row)
        
    session.pop('shift_id', None)
    flash(f"تم إغلاق الوردية بنجاح. الفروقات: {discrepancy}", 'success')
    return redirect(url_for('treasury.list_treasury'))

@treasury_bp.route('/treasury/deposit', methods=['POST'])
@login_required
@permission_required('treasury')
def deposit_cash():
    amount = float(request.form.get('amount', 0) or 0)
    description = request.form.get('description', '').strip() or 'إيداع نقدي يدوي'
    
    if amount <= 0:
        flash('المبلغ يجب أن يكون أكبر من الصفر.', 'danger')
        return redirect(url_for('treasury.list_treasury'))
        
    shift_id = session.get('shift_id')
    if not shift_id:
        flash('يجب فتح وردية أولاً قبل إجراء معاملات مالية.', 'danger')
        return redirect(url_for('treasury.list_treasury'))
        
    treasury_df = load_table('treasury')
    curr_balance = 0.0
    if not treasury_df.empty:
        curr_balance = float(treasury_df.iloc[-1]['balance_after'])
        
    new_balance = curr_balance + amount
    tx_id = str(uuid.uuid4())
    
    treasury_row = {
        'id': tx_id,
        'type': 'deposit',
        'amount': amount,
        'balance_after': new_balance,
        'description': description,
        'user_id': session.get('user_id'),
        'shift_id': shift_id,
        'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    }
    insert_row('treasury', treasury_row)
    flash(f"تم إيداع مبلغ {amount} بنجاح.", 'success')
    return redirect(url_for('treasury.list_treasury'))

@treasury_bp.route('/treasury/withdraw', methods=['POST'])
@login_required
@permission_required('treasury')
def withdraw_cash():
    amount = float(request.form.get('amount', 0) or 0)
    description = request.form.get('description', '').strip() or 'سحب نقدي يدوي'
    
    if amount <= 0:
        flash('المبلغ يجب أن يكون أكبر من الصفر.', 'danger')
        return redirect(url_for('treasury.list_treasury'))
        
    shift_id = session.get('shift_id')
    if not shift_id:
        flash('يجب فتح وردية أولاً قبل إجراء معاملات مالية.', 'danger')
        return redirect(url_for('treasury.list_treasury'))
        
    treasury_df = load_table('treasury')
    curr_balance = 0.0
    if not treasury_df.empty:
        curr_balance = float(treasury_df.iloc[-1]['balance_after'])
        
    if curr_balance < amount:
        flash(f"لا توجد سيولة كافية بالخزنة. الرصيد الحالي: {curr_balance}", 'danger')
        return redirect(url_for('treasury.list_treasury'))
        
    new_balance = curr_balance - amount
    tx_id = str(uuid.uuid4())
    
    treasury_row = {
        'id': tx_id,
        'type': 'withdraw',
        'amount': amount,
        'balance_after': new_balance,
        'description': description,
        'user_id': session.get('user_id'),
        'shift_id': shift_id,
        'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    }
    insert_row('treasury', treasury_row)
    flash(f"تم سحب مبلغ {amount} بنجاح.", 'success')
    return redirect(url_for('treasury.list_treasury'))

@treasury_bp.route('/treasury/expense', methods=['POST'])
@login_required
@permission_required('treasury')
def add_expense():
    title = request.form.get('title', '').strip()
    category = request.form.get('category', '').strip() or 'عام'
    amount = float(request.form.get('amount', 0) or 0)
    notes = request.form.get('notes', '').strip()
    
    if not title or amount <= 0:
        flash('عنوان المصروف والمبلغ مطلوبان.', 'danger')
        return redirect(url_for('treasury.list_treasury'))
        
    shift_id = session.get('shift_id')
    if not shift_id:
        flash('يجب فتح وردية أولاً قبل تسجيل مصروفات.', 'danger')
        return redirect(url_for('treasury.list_treasury'))
        
    treasury_df = load_table('treasury')
    curr_balance = 0.0
    if not treasury_df.empty:
        curr_balance = float(treasury_df.iloc[-1]['balance_after'])
        
    if curr_balance < amount:
        flash(f"لا توجد سيولة كافية بالخزنة لدفع المصروف. الرصيد الحالي: {curr_balance}", 'danger')
        return redirect(url_for('treasury.list_treasury'))
        
    # Save to expenses
    exp_id = str(uuid.uuid4())
    expense_row = {
        'id': exp_id,
        'title': title,
        'category': category,
        'amount': amount,
        'date': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'notes': notes,
        'user_id': session.get('user_id')
    }
    insert_row('expenses', expense_row)
    
    # Save to treasury as expense
    new_balance = curr_balance - amount
    tx_id = str(uuid.uuid4())
    treasury_row = {
        'id': tx_id,
        'type': 'expense',
        'amount': amount,
        'balance_after': new_balance,
        'description': f"مصروفات: {title} ({category})",
        'user_id': session.get('user_id'),
        'shift_id': shift_id,
        'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    }
    insert_row('treasury', treasury_row)
    
    flash(f"تم تسجيل المصروف بقيمة {amount} وخصمه من الخزنة.", 'success')
    return redirect(url_for('treasury.list_treasury'))

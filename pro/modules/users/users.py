from flask import Blueprint, render_template, request, redirect, url_for, session, flash, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
import uuid
from datetime import datetime
from utils.db import load_table, save_table, insert_row, delete_row
from functools import wraps

users_bp = Blueprint('users', __name__, template_folder='templates')

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('users.login'))
        return f(*args, **kwargs)
    return decorated_function

def permission_required(permission):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'user_id' not in session:
                return redirect(url_for('users.login'))
            user_permissions = session.get('permissions', '')
            # Admin has bypass for all permissions
            if session.get('role') == 'admin':
                return f(*args, **kwargs)
            if permission not in user_permissions.split(','):
                flash('عذرًا، ليس لديك صلاحية للوصول إلى هذا القسم.', 'danger')
                return redirect(url_for('dashboard'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator

@users_bp.route('/login', methods=['GET', 'POST'])
def login():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
        
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        
        users_df = load_table('users')
        user_rows = users_df[users_df['username'] == username]
        
        if not user_rows.empty:
            user = user_rows.iloc[0]
            if check_password_hash(user['password_hash'], password):
                session['user_id'] = user['id']
                session['username'] = user['username']
                session['role'] = user['role']
                session['permissions'] = user['permissions']
                
                # Check active shifts or set a flag
                shifts_df = load_table('shifts')
                active_shift = shifts_df[(shifts_df['user_id'] == user['id']) & (shifts_df['status'] == 'open')]
                if not active_shift.empty:
                    session['shift_id'] = active_shift.iloc[0]['id']
                else:
                    session.pop('shift_id', None)
                    
                flash('تم تسجيل الدخول بنجاح!', 'success')
                return redirect(url_for('dashboard'))
                
        flash('اسم المستخدم أو كلمة المرور غير صحيحة.', 'danger')
        
    return render_template('login.html')

@users_bp.route('/logout')
def logout():
    session.clear()
    flash('تم تسجيل الخروج بنجاح.', 'success')
    return redirect(url_for('users.login'))

@users_bp.route('/users', methods=['GET'])
@login_required
@permission_required('users')
def list_users():
    users_df = load_table('users')
    users = users_df.to_dict(orient='records')
    return render_template('users/list.html', users=users)

@users_bp.route('/users/add', methods=['POST'])
@login_required
@permission_required('users')
def add_user():
    username = request.form.get('username', '').strip()
    password = request.form.get('password', '')
    role = request.form.get('role', 'cashier')
    
    # Permissions checkbox list
    perms_list = request.form.getlist('permissions')
    permissions = ','.join(perms_list)
    
    if not username or not password:
        flash('اسم المستخدم وكلمة المرور مطلوبة.', 'danger')
        return redirect(url_for('users.list_users'))
        
    users_df = load_table('users')
    if not users_df[users_df['username'] == username].empty:
        flash('اسم المستخدم موجود بالفعل.', 'danger')
        return redirect(url_for('users.list_users'))
        
    user_id = str(uuid.uuid4())
    new_user = {
        'id': user_id,
        'username': username,
        'password_hash': generate_password_hash(password),
        'role': role,
        'permissions': permissions,
        'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    }
    insert_row('users', new_user)
    flash('تم إضافة المستخدم بنجاح.', 'success')
    return redirect(url_for('users.list_users'))

@users_bp.route('/users/edit/<user_id>', methods=['POST'])
@login_required
@permission_required('users')
def edit_user(user_id):
    users_df = load_table('users')
    if users_df[users_df['id'] == user_id].empty:
        flash('المستخدم غير موجود.', 'danger')
        return redirect(url_for('users.list_users'))
        
    role = request.form.get('role', 'cashier')
    perms_list = request.form.getlist('permissions')
    permissions = ','.join(perms_list)
    
    update_data = {
        'role': role,
        'permissions': permissions
    }
    
    password = request.form.get('password', '')
    if password:
        update_data['password_hash'] = generate_password_hash(password)
        
    save_table('users', users_df.map(lambda x: x)) # Dummy copy
    from utils.db import update_row
    update_row('users', 'id', user_id, update_data)
    
    # Update active session if edited self
    if session.get('user_id') == user_id:
        session['role'] = role
        session['permissions'] = permissions
        
    flash('تم تحديث بيانات المستخدم بنجاح.', 'success')
    return redirect(url_for('users.list_users'))

@users_bp.route('/users/delete/<user_id>', methods=['POST'])
@login_required
@permission_required('users')
def delete_user_route(user_id):
    if session.get('user_id') == user_id:
        flash('لا يمكنك حذف حسابك الحالي.', 'danger')
        return redirect(url_for('users.list_users'))
        
    delete_row('users', 'id', user_id)
    flash('تم حذف المستخدم بنجاح.', 'success')
    return redirect(url_for('users.list_users'))

@users_bp.route('/users/reset-password', methods=['POST'])
@login_required
def reset_password():
    user_id = session.get('user_id')
    old_password = request.form.get('old_password')
    new_password = request.form.get('new_password')
    
    users_df = load_table('users')
    user_row = users_df[users_df['id'] == user_id]
    
    if not user_row.empty:
        user = user_row.iloc[0]
        if check_password_hash(user['password_hash'], old_password):
            from utils.db import update_row
            update_row('users', 'id', user_id, {'password_hash': generate_password_hash(new_password)})
            flash('تم تغيير كلمة المرور بنجاح.', 'success')
            return redirect(url_for('dashboard'))
            
    flash('كلمة المرور القديمة غير صحيحة.', 'danger')
    return redirect(url_for('dashboard'))

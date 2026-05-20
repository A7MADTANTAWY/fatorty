from flask import Blueprint, render_template, request, redirect, url_for, session, flash, jsonify, send_file
import uuid
import os
import pandas as pd
from datetime import datetime
from utils.db import load_table, save_table, insert_row, update_row, delete_row, DB_DIR
from modules.users.users import login_required, permission_required

products_bp = Blueprint('products', __name__)

def log_product_movement(product_id, movement_type, qty, old_stock, new_stock, notes):
    log_row = {
        'id': str(uuid.uuid4()),
        'product_id': str(product_id),
        'type': str(movement_type),  # 'manual', 'purchase', 'sale', 'return', 'init'
        'qty': float(qty),
        'old_stock': float(old_stock),
        'new_stock': float(new_stock),
        'notes': str(notes),
        'user_id': str(session.get('user_id', '')),
        'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    }
    insert_row('product_history', log_row)

@products_bp.route('/products')
@login_required
@permission_required('products')
def list_products():
    products_df = load_table('products')
    products = products_df.to_dict(orient='records')
    
    # Calculate alerts count for notifications
    alerts = products_df[products_df['stock'] <= products_df['min_stock']]
    
    # Get categories for filtering or modals
    categories = sorted(list(set(products_df['category'].dropna().unique())))
    categories = [c for c in categories if c]
    
    return render_template('products/list.html', products=products, alerts=alerts.to_dict(orient='records'), categories=categories)

@products_bp.route('/products/add', methods=['POST'])
@login_required
@permission_required('products')
def add_product():
    name = request.form.get('name', '').strip()
    barcode = request.form.get('barcode', '').strip()
    category = request.form.get('category', '').strip() or 'عام'
    unit = request.form.get('unit', 'piece')  # 'piece' or 'weight'
    purchase_price = float(request.form.get('purchase_price', 0))
    selling_price = float(request.form.get('selling_price', 0))
    stock = float(request.form.get('stock', 0))
    min_stock = float(request.form.get('min_stock', 5))
    
    if not name:
        flash('اسم المنتج مطلوب.', 'danger')
        return redirect(url_for('products.list_products'))
        
    products_df = load_table('products')
    
    # Check if barcode already exists
    if barcode and not products_df[products_df['barcode'] == barcode].empty:
        flash('هذا الباركود مسجل لمنتج آخر.', 'danger')
        return redirect(url_for('products.list_products'))
        
    # Generate barcode if empty
    if not barcode:
        # Generate 12 digit numeric barcode based on timestamp and sequence
        import time
        barcode = "99" + str(int(time.time()))[-10:]
        while not products_df[products_df['barcode'] == barcode].empty:
            barcode = "99" + str(int(time.time() + 1))[-10:]
            
    product_id = str(uuid.uuid4())
    new_product = {
        'id': product_id,
        'name': name,
        'barcode': barcode,
        'category': category,
        'unit': unit,
        'purchase_price': purchase_price,
        'selling_price': selling_price,
        'stock': stock,
        'min_stock': min_stock,
        'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    }
    insert_row('products', new_product)
    
    # Log initial stock movement
    log_product_movement(product_id, 'init', stock, 0.0, stock, 'افتتاح رصيد أول المدة للمنتج')
    
    flash('تم إضافة المنتج بنجاح.', 'success')
    return redirect(url_for('products.list_products'))

@products_bp.route('/products/edit/<product_id>', methods=['POST'])
@login_required
@permission_required('products')
def edit_product(product_id):
    name = request.form.get('name', '').strip()
    barcode = request.form.get('barcode', '').strip()
    category = request.form.get('category', '').strip() or 'عام'
    unit = request.form.get('unit', 'piece')
    purchase_price = float(request.form.get('purchase_price', 0))
    selling_price = float(request.form.get('selling_price', 0))
    min_stock = float(request.form.get('min_stock', 5))
    
    # Optional manual stock adjustment
    stock_adjust = request.form.get('stock_adjust', '').strip()
    
    products_df = load_table('products')
    prod_row = products_df[products_df['id'] == product_id]
    
    if prod_row.empty:
        flash('المنتج غير موجود.', 'danger')
        return redirect(url_for('products.list_products'))
        
    # Check if new barcode exists on other products
    if barcode:
        existing_other = products_df[(products_df['barcode'] == barcode) & (products_df['id'] != product_id)]
        if not existing_other.empty:
            flash('الباركود مسجل لمنتج آخر.', 'danger')
            return redirect(url_for('products.list_products'))
            
    old_prod = prod_row.iloc[0]
    old_stock = float(old_prod['stock'])
    new_stock = old_stock
    
    update_data = {
        'name': name,
        'barcode': barcode,
        'category': category,
        'unit': unit,
        'purchase_price': purchase_price,
        'selling_price': selling_price,
        'min_stock': min_stock
    }
    
    if stock_adjust:
        try:
            adj_val = float(stock_adjust)
            new_stock = old_stock + adj_val
            update_data['stock'] = new_stock
            log_product_movement(product_id, 'manual', adj_val, old_stock, new_stock, f'تعديل يدوي للمخزون: {adj_val}')
        except ValueError:
            flash('قيمة تعديل المخزون غير صالحة.', 'danger')
            
    update_row('products', 'id', product_id, update_data)
    flash('تم تعديل المنتج بنجاح.', 'success')
    return redirect(url_for('products.list_products'))

@products_bp.route('/products/delete/<product_id>', methods=['POST'])
@login_required
@permission_required('products')
def delete_product(product_id):
    products_df = load_table('products')
    prod_row = products_df[products_df['id'] == product_id]
    if not prod_row.empty:
        old_prod = prod_row.iloc[0]
        # Log stock deletion/zeroing
        log_product_movement(product_id, 'manual', -float(old_prod['stock']), float(old_prod['stock']), 0.0, 'حذف المنتج من النظام')
        delete_row('products', 'id', product_id)
        flash('تم حذف المنتج بنجاح.', 'success')
    else:
        flash('المنتج غير موجود.', 'danger')
    return redirect(url_for('products.list_products'))

@products_bp.route('/products/history/<product_id>')
@login_required
@permission_required('products')
def product_history(product_id):
    history_df = load_table('product_history')
    product_history = history_df[history_df['product_id'] == product_id].sort_values(by='created_at', ascending=False)
    
    products_df = load_table('products')
    prod_row = products_df[products_df['id'] == product_id]
    product_name = prod_row.iloc[0]['name'] if not prod_row.empty else 'غير معروف'
    
    users_df = load_table('users')
    user_map = dict(zip(users_df['id'], users_df['username']))
    
    logs = []
    for _, row in product_history.iterrows():
        logs.append({
            'type': row['type'],
            'qty': row['qty'],
            'old_stock': row['old_stock'],
            'new_stock': row['new_stock'],
            'notes': row['notes'],
            'username': user_map.get(row['user_id'], 'غير معروف'),
            'created_at': row['created_at']
        })
        
    return jsonify({'product_name': product_name, 'logs': logs})

@products_bp.route('/products/export', methods=['GET'])
@login_required
@permission_required('products')
def export_products():
    products_df = load_table('products')
    export_path = os.path.join(DB_DIR, 'products_export.xlsx')
    products_df.to_excel(export_path, index=False)
    return send_file(export_path, as_attachment=True, download_name='all_products.xlsx')

@products_bp.route('/products/import', methods=['POST'])
@login_required
@permission_required('products')
def import_products():
    if 'file' not in request.files:
        flash('لم يتم اختيار ملف.', 'danger')
        return redirect(url_for('products.list_products'))
        
    file = request.files['file']
    if file.filename == '':
        flash('اسم الملف فارغ.', 'danger')
        return redirect(url_for('products.list_products'))
        
    if file and file.filename.endswith('.xlsx'):
        try:
            # Read imported Excel sheet
            imported_df = pd.read_excel(file)
            products_df = load_table('products')
            
            required_cols = ['name', 'barcode', 'category', 'unit', 'purchase_price', 'selling_price', 'stock', 'min_stock']
            # Basic validation
            for col in ['name', 'selling_price']:
                if col not in imported_df.columns:
                    flash(f"الملف المرفوع يفتقر إلى العمود المطلوب: {col}", 'danger')
                    return redirect(url_for('products.list_products'))
            
            imported_count = 0
            for _, row in imported_df.iterrows():
                name = str(row['name']).strip()
                if not name or name == 'nan':
                    continue
                    
                barcode = str(row.get('barcode', '')).strip()
                if barcode == 'nan':
                    barcode = ''
                    
                category = str(row.get('category', 'عام')).strip()
                if category == 'nan':
                    category = 'عام'
                    
                unit = str(row.get('unit', 'piece')).strip()
                if unit not in ['piece', 'weight']:
                    unit = 'piece'
                    
                try:
                    purchase_price = float(row.get('purchase_price', 0))
                except:
                    purchase_price = 0.0
                    
                try:
                    selling_price = float(row.get('selling_price', 0))
                except:
                    selling_price = 0.0
                    
                try:
                    stock = float(row.get('stock', 0))
                except:
                    stock = 0.0
                    
                try:
                    min_stock = float(row.get('min_stock', 5))
                except:
                    min_stock = 5.0
                
                # Check if barcode already exists in DB
                if barcode and not products_df[products_df['barcode'] == barcode].empty:
                    # Skip or update. We will update the details but not duplicate barcodes.
                    existing_idx = products_df[products_df['barcode'] == barcode].index[0]
                    old_stock = float(products_df.at[existing_idx, 'stock'])
                    products_df.at[existing_idx, 'name'] = name
                    products_df.at[existing_idx, 'category'] = category
                    products_df.at[existing_idx, 'unit'] = unit
                    products_df.at[existing_idx, 'purchase_price'] = purchase_price
                    products_df.at[existing_idx, 'selling_price'] = selling_price
                    products_df.at[existing_idx, 'min_stock'] = min_stock
                    
                    if stock > 0:
                        new_stock = old_stock + stock
                        products_df.at[existing_idx, 'stock'] = new_stock
                        log_product_movement(products_df.at[existing_idx, 'id'], 'purchase', stock, old_stock, new_stock, 'زيادة مخزون عبر استيراد إكسل')
                else:
                    # Create new barcode if missing
                    if not barcode:
                        import time
                        barcode = "99" + str(int(time.time() + imported_count))[-10:]
                        
                    product_id = str(uuid.uuid4())
                    new_prod = {
                        'id': product_id,
                        'name': name,
                        'barcode': barcode,
                        'category': category,
                        'unit': unit,
                        'purchase_price': purchase_price,
                        'selling_price': selling_price,
                        'stock': stock,
                        'min_stock': min_stock,
                        'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                    }
                    products_df = pd.concat([products_df, pd.DataFrame([new_prod])], ignore_index=True)
                    log_product_movement(product_id, 'init', stock, 0.0, stock, 'إنشاء منتج عبر استيراد إكسل')
                    
                imported_count += 1
                
            save_table('products', products_df)
            flash(f"تم استيراد/تحديث {imported_count} منتج بنجاح.", 'success')
        except Exception as e:
            flash(f"حدث خطأ أثناء معالجة الملف: {e}", 'danger')
            
    else:
        flash("تنسيق الملف غير مدعوم، يرجى رفع ملف Excel (.xlsx)", 'danger')
        
    return redirect(url_for('products.list_products'))

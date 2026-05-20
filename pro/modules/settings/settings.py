from flask import Blueprint, render_template, request, redirect, url_for, session, flash, jsonify
import os
from werkzeug.utils import secure_filename
from utils.db import get_store_settings, save_store_settings, reset_database_cleanly
from modules.users.users import login_required, permission_required

settings_bp = Blueprint('settings', __name__)

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'svg'}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@settings_bp.route('/settings', methods=['GET'])
@login_required
@permission_required('users')  # settings access requires admin/users privilege
def store_settings_page():
    settings = get_store_settings()
    return render_template('settings.html', settings=settings)

@settings_bp.route('/settings/update', methods=['POST'])
@login_required
@permission_required('users')
def update_store_settings():
    settings = get_store_settings()
    
    # Get form data
    settings['store_name'] = request.form.get('store_name', '').strip() or 'فاتورتي'
    settings['phone'] = request.form.get('phone', '').strip()
    settings['email'] = request.form.get('email', '').strip()
    settings['address'] = request.form.get('address', '').strip()
    settings['footer_text'] = request.form.get('footer_text', '').strip() or 'شكراً لتعاملكم معنا'
    settings['currency'] = request.form.get('currency', '').strip() or 'ر.س'
    settings['tax_type'] = request.form.get('tax_type', '').strip() or 'VAT'
    
    try:
        tax_rate = float(request.form.get('tax_rate', 0) or 0)
        settings['tax_rate'] = str(tax_rate)
    except ValueError:
        settings['tax_rate'] = '0'
        
    # Handle logo upload
    if 'logo' in request.files:
        file = request.files['logo']
        if file and file.filename != '':
            if allowed_file(file.filename):
                # Ensure uploads dir exists
                uploads_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'static', 'uploads')
                os.makedirs(uploads_dir, exist_ok=True)
                
                ext = file.filename.rsplit('.', 1)[1].lower()
                filename = f"logo_store.{ext}"
                file_path = os.path.join(uploads_dir, filename)
                
                # If there's an old logo of different format, remove it
                for old_ext in ALLOWED_EXTENSIONS:
                    if old_ext != ext:
                        old_file = os.path.join(uploads_dir, f"logo_store.{old_ext}")
                        if os.path.exists(old_file):
                            try:
                                os.remove(old_file)
                            except Exception as e:
                                print(f"Error removing old logo: {e}")
                                
                file.save(file_path)
                import time
                # Append a timestamp query parameter to bypass browser caching when updated
                settings['logo_path'] = f"/static/uploads/{filename}?v={int(time.time())}"
            else:
                flash('تنسيق الصورة غير مدعوم. التنسيقات المدعومة: PNG, JPG, JPEG, SVG', 'danger')
                return redirect(url_for('settings.store_settings_page'))
                
    save_store_settings(settings)
    flash('تم تحديث إعدادات المتجر بنجاح.', 'success')
    return redirect(url_for('settings.store_settings_page'))


@settings_bp.route('/settings/reset', methods=['POST'])
@login_required
@permission_required('users')
def reset_system():
    # Only the primary admin (username == 'admin') should be allowed to run this
    if session.get('username') != 'admin':
        return jsonify({'success': False, 'message': 'عذراً، هذا الإجراء متاح فقط للأدمن الأساسي للنظام.'}), 403
        
    try:
        data = request.get_json() or {}
    except Exception:
        data = {}
        
    confirm_text = data.get('confirm_text', '').strip()
    
    if confirm_text != 'RESET':
        return jsonify({'success': False, 'message': 'كلمة التأكيد غير صحيحة. يرجى كتابة RESET.'}), 400
        
    try:
        # Perform the reset cleanly
        reset_database_cleanly()
        
        # Clear current user session (logs out the user)
        session.clear()
        
        # Trigger background process restart
        import sys
        import time
        import threading
        
        def delayed_restart():
            time.sleep(1.0)
            os.execv(sys.executable, [sys.executable] + sys.argv)
            
        threading.Thread(target=delayed_restart).start()
        
        return jsonify({'success': True, 'message': 'تم إعادة ضبط النظام بنجاح وجاري إعادة تشغيل الخلايا بالكامل...'})
        
    except Exception as e:
        print(f"Error during system reset: {e}")
        return jsonify({'success': False, 'message': f'حدث خطأ غير متوقع أثناء إعادة الضبط: {str(e)}'}), 500


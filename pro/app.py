from flask import Flask, render_template, redirect, url_for, session, request
import os
import requests
import json
from utils.db import init_db, load_table, get_store_settings, parse_datetime
from utils.backup import run_backup
from datetime import datetime, timedelta

# Import Blueprints
from modules.users.users import users_bp, login_required
from modules.products.products import products_bp
from modules.customers.customers import customers_bp
from modules.suppliers.suppliers import suppliers_bp
from modules.purchases.purchases import purchases_bp
from modules.sales.sales import sales_bp
from modules.treasury.treasury import treasury_bp
from modules.reports.reports import reports_bp
from modules.settings.settings import settings_bp

app = Flask(__name__)
app.secret_key = 'fatwroorty_secret_key_offline_local'

# Register blueprints with no prefixes for simple clean routes
app.register_blueprint(users_bp)
app.register_blueprint(products_bp)
app.register_blueprint(customers_bp)
app.register_blueprint(suppliers_bp)
app.register_blueprint(purchases_bp)
app.register_blueprint(sales_bp)
app.register_blueprint(treasury_bp)
app.register_blueprint(reports_bp)
app.register_blueprint(settings_bp)

def download_static_assets():
    """Downloads Bootstrap and Chart.js local copies for complete offline usage."""
    static_dir = os.path.join(app.root_path, 'static')
    css_dir = os.path.join(static_dir, 'css')
    js_dir = os.path.join(static_dir, 'js')
    
    os.makedirs(css_dir, exist_ok=True)
    os.makedirs(js_dir, exist_ok=True)
    
    assets = {
        os.path.join(css_dir, 'bootstrap.min.css'): 'https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css',
        os.path.join(js_dir, 'bootstrap.bundle.min.js'): 'https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/js/bootstrap.bundle.min.js',
        os.path.join(js_dir, 'chart.umd.js'): 'https://cdn.jsdelivr.net/npm/chart.js@4.4.2/dist/chart.umd.js'
    }
    
    for path, url in assets.items():
        if not os.path.exists(path):
            print(f"Downloading static asset from {url}...")
            try:
                # Use a timeout so it doesn't block startup indefinitely if offline
                r = requests.get(url, timeout=5)
                if r.status_code == 200:
                    with open(path, 'wb') as f:
                        f.write(r.content)
                    print(f"Successfully cached {os.path.basename(path)} locally.")
                else:
                    print(f"Failed to download asset {url}. Status code: {r.status_code}")
            except Exception as e:
                print(f"Failed to download asset {url}. Error: {e}")

@app.before_request
def run_init():
    # Only run once at first request (Flask starts up and runs db checks)
    app.before_request_funcs[None].remove(run_init)
    # Initialize databases and seed admin
    init_db()
    # Perform daily backup checks
    run_backup()
    # Attempt to pull and cache libraries locally
    download_static_assets()

@app.context_processor
def inject_global_vars():
    """Injects shift status and active user details into all templates."""
    shift_status = False
    shift_balance = 0.0
    
    if 'shift_id' in session:
        shift_status = True
        # Calculate current shift expected drawer balance
        try:
            treasury_df = load_table('treasury')
            shifts_df = load_table('shifts')
            active_shift = shifts_df[shifts_df['id'] == session['shift_id']]
            if not active_shift.empty:
                op_bal = float(active_shift.iloc[0]['opening_balance'])
                txs_shift = treasury_df[treasury_df['shift_id'] == session['shift_id']]
                expected = op_bal
                for _, tx in txs_shift.iterrows():
                    tx_type = tx['type']
                    amount = float(tx['amount'])
                    if tx_type in ['sale_revenue', 'deposit', 'customer_payment']:
                        expected += amount
                    elif tx_type in ['purchase_expense', 'withdraw', 'supplier_payment', 'expense']:
                        expected -= amount
                shift_balance = expected
        except Exception as e:
            print(f"Error in shift injection: {e}")
            
    return {
        'has_open_shift': shift_status,
        'shift_drawer_balance': shift_balance,
        'current_time': datetime.now().strftime('%Y-%m-%d %H:%M'),
        'current_user': {
            'username': session.get('username', ''),
            'role': session.get('role', ''),
            'permissions': session.get('permissions', '')
        },
        'settings': get_store_settings()
    }

@app.route('/')
@login_required
def dashboard():
    # Load dashboard summaries
    # 1. Total Sales Today
    sales_df = load_table('sales')
    expenses_df = load_table('expenses')
    products_df = load_table('products')
    
    today_str = datetime.now().strftime('%Y-%m-%d')
    today_start = datetime.strptime(today_str + " 00:00:00", "%Y-%m-%d %H:%M:%S")
    
    total_sales_today = 0.0
    net_profit_today = 0.0
    invoices_count_today = 0
    
    for _, row in sales_df.iterrows():
        created_at = parse_datetime(row['created_at'])
        if not created_at:
            continue
        if created_at >= today_start:
            invoices_count_today += 1
            payable = float(row['payable_amount'])
            total_sales_today += payable
            
            # Calculate cost
            cost = 0.0
            try:
                items = json.loads(row['items'])
                for item in items:
                    cost += float(item.get('qty', 0)) * float(item.get('purchase_price', 0))
            except:
                pass
            net_profit_today += (payable - cost)
            
    # Deduct expenses from profit
    expenses_today = 0.0
    for _, row in expenses_df.iterrows():
        date_obj = parse_datetime(row['date'])
        if not date_obj:
            continue
        if date_obj >= today_start:
            expenses_today += float(row['amount'])
            
    net_profit_today -= expenses_today
    
    # Treasury balance
    treasury_df = load_table('treasury')
    treasury_balance = 0.0
    if not treasury_df.empty:
        treasury_balance = float(treasury_df.iloc[-1]['balance_after'])
        
    # Low stock warnings
    products = products_df.to_dict(orient='records')
    low_stock_products = [p for p in products if float(p['stock']) <= float(p['min_stock'])]
    
    # Last 5 sales
    last_sales = []
    customers_df = load_table('customers')
    cust_map = dict(zip(customers_df['id'], customers_df['name']))
    cust_map['cash'] = 'عميل نقدي / عام'
    
    sorted_sales = sales_df.sort_values(by='created_at', ascending=False).head(5)
    for _, row in sorted_sales.iterrows():
        last_sales.append({
            'invoice_number': row['invoice_number'],
            'customer_name': cust_map.get(row['customer_id'], 'عميل نقدي / عام'),
            'payable_amount': row['payable_amount'],
            'payment_method': row['payment_method'],
            'created_at': row['created_at']
        })
        
    # Calculate weekly sales chart data
    weekly_labels = []
    weekly_values = []
    for i in range(6, -1, -1):
        day = datetime.now() - timedelta(days=i)
        day_str = day.strftime('%Y-%m-%d')
        weekly_labels.append(day.strftime('%a'))  # Short day name
        
        # Calculate sales for this day
        day_sales = 0.0
        day_start = datetime.strptime(day_str + " 00:00:00", "%Y-%m-%d %H:%M:%S")
        day_end = datetime.strptime(day_str + " 23:59:59", "%Y-%m-%d %H:%M:%S")
        
        for _, row in sales_df.iterrows():
            created_at = parse_datetime(row['created_at'])
            if not created_at:
                continue
            if day_start <= created_at <= day_end:
                day_sales += float(row['payable_amount'])
        weekly_values.append(day_sales)
        
    return render_template('dashboard.html',
                           sales_today=total_sales_today,
                           profit_today=net_profit_today,
                           invoices_today=invoices_count_today,
                           treasury_balance=treasury_balance,
                           low_stock=low_stock_products[:10],  # Show top 10 low stock
                           last_sales=last_sales,
                           weekly_labels=weekly_labels,
                           weekly_values=weekly_values)

if __name__ == '__main__':
    # Local host execution
    app.run(host='127.0.0.1', port=5000, debug=True)

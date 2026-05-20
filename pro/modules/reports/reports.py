from flask import Blueprint, render_template, request, jsonify, send_file
import json
import pandas as pd
from datetime import datetime, timedelta
from utils.db import load_table, DB_DIR, parse_datetime
import os
from modules.users.users import login_required, permission_required

reports_bp = Blueprint('reports', __name__)

@reports_bp.route('/reports')
@login_required
@permission_required('reports')
def index():
    # Gather default reports data for today
    today_str = datetime.now().strftime('%Y-%m-%d')
    return render_template('reports/list.html', today=today_str)

@reports_bp.route('/reports/data')
@login_required
@permission_required('reports')
def reports_data():
    start_date_str = request.args.get('start_date', '')
    end_date_str = request.args.get('end_date', '')
    
    if not start_date_str:
        start_date_str = (datetime.now() - timedelta(days=30)).strftime('%Y-%m-%d')
    if not end_date_str:
        end_date_str = datetime.now().strftime('%Y-%m-%d')
        
    start_date = datetime.strptime(start_date_str, '%Y-%m-%d')
    # Make end_date include the whole day
    end_date = datetime.strptime(end_date_str, '%Y-%m-%d') + timedelta(days=1)
    
    # Load data
    sales_df = load_table('sales')
    expenses_df = load_table('expenses')
    products_df = load_table('products')
    customers_df = load_table('customers')
    suppliers_df = load_table('suppliers')
    
    # Filter sales
    filtered_sales = []
    total_sales_revenue = 0.0
    total_discounts = 0.0
    total_cost_of_sales = 0.0
    sales_count = 0
    
    for _, row in sales_df.iterrows():
        created_at = parse_datetime(row['created_at'])
        if not created_at:
            continue
        if start_date <= created_at < end_date:
            sales_count += 1
            payable = float(row['payable_amount'])
            disc = float(row['discount'])
            total_sales_revenue += payable
            total_discounts += disc
            
            # Calculate cost of sales from items
            items_cost = 0.0
            try:
                items = json.loads(row['items'])
                for item in items:
                    qty = float(item.get('qty', 0))
                    cost = float(item.get('purchase_price', 0))
                    items_cost += qty * cost
            except:
                pass
            total_cost_of_sales += items_cost
            
            sale_dict = row.to_dict()
            # Force standard python types for JSON safety
            sale_dict['payable_amount'] = float(payable)
            sale_dict['discount'] = float(disc)
            sale_dict['total_amount'] = float(row['total_amount'])
            sale_dict['paid_amount'] = float(row['paid_amount'])
            filtered_sales.append(sale_dict)
            
    # Filter expenses
    filtered_expenses = []
    total_expenses = 0.0
    for _, row in expenses_df.iterrows():
        date_obj = parse_datetime(row['date'])
        if not date_obj:
            continue
        if start_date <= date_obj < end_date:
            amount = float(row['amount'])
            total_expenses += amount
            exp_dict = row.to_dict()
            exp_dict['amount'] = float(amount)
            filtered_expenses.append(exp_dict)
            
    # Calculations
    gross_profit = total_sales_revenue - total_cost_of_sales
    net_profit = gross_profit - total_expenses
    
    # Inventory Valuation
    total_products_count = len(products_df)
    inventory_cost_value = 0.0
    inventory_selling_value = 0.0
    low_stock_count = 0
    
    for _, row in products_df.iterrows():
        stock = float(row['stock'])
        purchase_price = float(row['purchase_price'])
        selling_price = float(row['selling_price'])
        min_stock = float(row['min_stock'])
        
        inventory_cost_value += stock * purchase_price
        inventory_selling_value += stock * selling_price
        if stock <= min_stock:
            low_stock_count += 1
            
    # Customers credit report
    total_customer_credits = float(customers_df['balance'].sum())
    # Suppliers debt report
    total_supplier_debts = float(suppliers_df['balance'].sum())
    
    return jsonify({
        'summary': {
            'sales_revenue': total_sales_revenue,
            'discounts': total_discounts,
            'cost_of_sales': total_cost_of_sales,
            'gross_profit': gross_profit,
            'expenses': total_expenses,
            'net_profit': net_profit,
            'sales_count': sales_count,
            'inventory_cost_value': inventory_cost_value,
            'inventory_selling_value': inventory_selling_value,
            'total_products_count': total_products_count,
            'low_stock_count': low_stock_count,
            'customer_credits': total_customer_credits,
            'supplier_debts': total_supplier_debts
        },
        'sales': filtered_sales,
        'expenses': filtered_expenses
    })

@reports_bp.route('/reports/export', methods=['GET'])
@login_required
@permission_required('reports')
def export_report_excel():
    start_date_str = request.args.get('start_date', '')
    end_date_str = request.args.get('end_date', '')
    
    # Force default dates if not provided
    if not start_date_str:
        start_date_str = (datetime.now() - timedelta(days=30)).strftime('%Y-%m-%d')
    if not end_date_str:
        end_date_str = datetime.now().strftime('%Y-%m-%d')
        
    start_date = datetime.strptime(start_date_str, '%Y-%m-%d')
    end_date = datetime.strptime(end_date_str, '%Y-%m-%d') + timedelta(days=1)
    
    # Load tables
    sales_df = load_table('sales')
    expenses_df = load_table('expenses')
    
    # Filter sales
    sales_rows = []
    for _, row in sales_df.iterrows():
        created_at = parse_datetime(row['created_at'])
        if not created_at:
            continue
        if start_date <= created_at < end_date:
            sales_rows.append(row)
            
    filtered_sales = pd.DataFrame(sales_rows) if sales_rows else pd.DataFrame(columns=sales_df.columns)
    
    # Filter expenses
    expenses_rows = []
    for _, row in expenses_df.iterrows():
        date_obj = parse_datetime(row['date'])
        if not date_obj:
            continue
        if start_date <= date_obj < end_date:
            expenses_rows.append(row)
            
    filtered_expenses = pd.DataFrame(expenses_rows) if expenses_rows else pd.DataFrame(columns=expenses_df.columns)
    
    # Create final Excel file with multiple sheets
    export_path = os.path.join(DB_DIR, 'report_export.xlsx')
    with pd.ExcelWriter(export_path, engine='openpyxl') as writer:
        filtered_sales.to_excel(writer, sheet_name='Sales', index=False)
        filtered_expenses.to_excel(writer, sheet_name='Expenses', index=False)
        
    return send_file(export_path, as_attachment=True, download_name=f'report_{start_date_str}_to_{end_date_str}.xlsx')

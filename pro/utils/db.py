import os
import pandas as pd
import threading
from datetime import datetime

# Global lock for database operations
db_lock = threading.Lock()

DB_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'database')

def parse_datetime(val):
    if not val or pd.isna(val):
        return None
    val_str = str(val).strip()
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M:%S.%f', '%Y-%m-%d'):
        try:
            return datetime.strptime(val_str, fmt)
        except ValueError:
            pass
    # Try split by dot for millisecond stripping
    try:
        return datetime.strptime(val_str.split('.')[0], '%Y-%m-%d %H:%M:%S')
    except ValueError:
        pass
    # Fallback to date only split
    try:
        return datetime.strptime(val_str.split(' ')[0], '%Y-%m-%d')
    except ValueError:
        pass
    return None


# Ensure database directory exists
os.makedirs(DB_DIR, exist_ok=True)

# Table schemas with their column names and column types for casting
SCHEMAS = {
    'users': {
        'columns': ['id', 'username', 'password_hash', 'role', 'permissions', 'created_at'],
        'dtypes': {'id': str, 'username': str, 'password_hash': str, 'role': str, 'permissions': str, 'created_at': str}
    },
    'products': {
        'columns': ['id', 'name', 'barcode', 'category', 'unit', 'purchase_price', 'selling_price', 'stock', 'min_stock', 'created_at'],
        'dtypes': {'id': str, 'name': str, 'barcode': str, 'category': str, 'unit': str, 'purchase_price': float, 'selling_price': float, 'stock': float, 'min_stock': float, 'created_at': str}
    },
    'customers': {
        'columns': ['id', 'name', 'phone', 'email', 'credit_limit', 'balance', 'created_at'],
        'dtypes': {'id': str, 'name': str, 'phone': str, 'email': str, 'credit_limit': float, 'balance': float, 'created_at': str}
    },
    'suppliers': {
        'columns': ['id', 'name', 'phone', 'email', 'balance', 'created_at'],
        'dtypes': {'id': str, 'name': str, 'phone': str, 'email': str, 'balance': float, 'created_at': str}
    },
    'sales': {
        'columns': ['id', 'invoice_number', 'customer_id', 'items', 'total_amount', 'discount', 'payable_amount', 'paid_amount', 'payment_method', 'payment_details', 'treasury_transaction_id', 'user_id', 'created_at'],
        'dtypes': {'id': str, 'invoice_number': str, 'customer_id': str, 'items': str, 'total_amount': float, 'discount': float, 'payable_amount': float, 'paid_amount': float, 'payment_method': str, 'payment_details': str, 'treasury_transaction_id': str, 'user_id': str, 'created_at': str}
    },
    'purchases': {
        'columns': ['id', 'invoice_number', 'supplier_id', 'items', 'total_amount', 'paid_amount', 'payment_method', 'user_id', 'created_at'],
        'dtypes': {'id': str, 'invoice_number': str, 'supplier_id': str, 'items': str, 'total_amount': float, 'paid_amount': float, 'payment_method': str, 'user_id': str, 'created_at': str}
    },
    'expenses': {
        'columns': ['id', 'title', 'category', 'amount', 'date', 'notes', 'user_id'],
        'dtypes': {'id': str, 'title': str, 'category': str, 'amount': float, 'date': str, 'notes': str, 'user_id': str}
    },
    'treasury': {
        'columns': ['id', 'type', 'amount', 'balance_after', 'description', 'user_id', 'shift_id', 'created_at'],
        'dtypes': {'id': str, 'type': str, 'amount': float, 'balance_after': float, 'description': str, 'user_id': str, 'shift_id': str, 'created_at': str}
    },
    'product_history': {
        'columns': ['id', 'product_id', 'type', 'qty', 'old_stock', 'new_stock', 'notes', 'user_id', 'created_at'],
        'dtypes': {'id': str, 'product_id': str, 'type': str, 'qty': float, 'old_stock': float, 'new_stock': float, 'notes': str, 'user_id': str, 'created_at': str}
    },
    'customer_history': {
        'columns': ['id', 'customer_id', 'type', 'amount', 'old_balance', 'new_balance', 'notes', 'user_id', 'created_at'],
        'dtypes': {'id': str, 'customer_id': str, 'type': str, 'amount': float, 'old_balance': float, 'new_balance': float, 'notes': str, 'user_id': str, 'created_at': str}
    },
    'supplier_history': {
        'columns': ['id', 'supplier_id', 'type', 'amount', 'old_balance', 'new_balance', 'notes', 'user_id', 'created_at'],
        'dtypes': {'id': str, 'supplier_id': str, 'type': str, 'amount': float, 'old_balance': float, 'new_balance': float, 'notes': str, 'user_id': str, 'created_at': str}
    },
    'shifts': {
        'columns': ['id', 'user_id', 'opened_at', 'closed_at', 'opening_balance', 'expected_balance', 'actual_balance', 'discrepancy', 'status'],
        'dtypes': {'id': str, 'user_id': str, 'opened_at': str, 'closed_at': str, 'opening_balance': float, 'expected_balance': float, 'actual_balance': float, 'discrepancy': float, 'status': str}
    },
    'store_settings': {
        'columns': ['key', 'value'],
        'dtypes': {'key': str, 'value': str}
    }
}

def get_file_path(table_name):
    return os.path.join(DB_DIR, f"{table_name}.xlsx")

def init_db():
    """Initialize Excel files with correct schemas if they do not exist."""
    from werkzeug.security import generate_password_hash
    with db_lock:
        for table, schema in SCHEMAS.items():
            path = get_file_path(table)
            if not os.path.exists(path):
                # Create an empty DataFrame with the schema columns
                df = pd.DataFrame(columns=schema['columns'])
                
                # Seed default admin user
                if table == 'users':
                    import uuid
                    admin_id = str(uuid.uuid4())
                    admin_row = {
                        'id': admin_id,
                        'username': 'admin',
                        'password_hash': generate_password_hash('admin'),
                        'role': 'admin',
                        'permissions': 'products,sales,purchases,treasury,reports,customers,suppliers,users',
                        'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                    }
                    df = pd.concat([df, pd.DataFrame([admin_row])], ignore_index=True)
                elif table == 'store_settings':
                    default_settings = [
                        {'key': 'store_name', 'value': 'فاتورتي'},
                        {'key': 'logo_path', 'value': ''},
                        {'key': 'phone', 'value': ''},
                        {'key': 'email', 'value': ''},
                        {'key': 'address', 'value': ''},
                        {'key': 'footer_text', 'value': 'شكراً لتعاملكم معنا'},
                        {'key': 'currency', 'value': 'ر.س'},
                        {'key': 'tax_type', 'value': 'VAT'},
                        {'key': 'tax_rate', 'value': '15'}
                    ]
                    df = pd.concat([df, pd.DataFrame(default_settings)], ignore_index=True)
                
                # Write to Excel
                df.to_excel(path, index=False)
                print(f"Initialized table: {table} at {path}")

def load_table(table_name) -> pd.DataFrame:
    """Reads Excel file and returns a Pandas DataFrame with guaranteed types."""
    path = get_file_path(table_name)
    if not os.path.exists(path):
        init_db()
    
    with db_lock:
        try:
            # Read the Excel file, forcing string read for objects to avoid pandas typing errors (like dropping leading zeros on barcodes)
            df = pd.read_excel(path)
            
            # Ensure all columns from schema are present
            schema = SCHEMAS[table_name]
            for col in schema['columns']:
                if col not in df.columns:
                    df[col] = None
            
            # Fill NaNs according to schema types
            for col, dtype in schema['dtypes'].items():
                if dtype == str:
                    df[col] = df[col].fillna('').astype(str)
                    # Clean up pandas representation of null strings like "nan"
                    df[col] = df[col].replace({'nan': '', 'None': '', '<NA>': ''})
                elif dtype == float:
                    df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0.0).astype(float)
                elif dtype == int:
                    df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0).astype(int)
            
            # Select only columns specified in the schema
            df = df[schema['columns']]
            return df
        except Exception as e:
            print(f"Error loading table {table_name}: {e}")
            # Return empty DataFrame with columns on failure
            return pd.DataFrame(columns=SCHEMAS[table_name]['columns'])

def save_table(table_name, df: pd.DataFrame):
    """Writes Pandas DataFrame back to the Excel file safely."""
    path = get_file_path(table_name)
    schema = SCHEMAS[table_name]
    
    # Cast DataFrame columns before saving
    for col, dtype in schema['dtypes'].items():
        if col in df.columns:
            if dtype == str:
                df[col] = df[col].fillna('').astype(str).replace({'nan': '', 'None': '', '<NA>': ''})
            elif dtype == float:
                df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0.0).astype(float)
            elif dtype == int:
                df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0).astype(int)
                
    # Keep only schema columns
    df = df[schema['columns']]
    
    # Use temporary file to write to prevent corruption if the write is interrupted
    temp_path = path.replace('.xlsx', '_temp.xlsx')
    with db_lock:
        try:
            df.to_excel(temp_path, index=False)
            if os.path.exists(path):
                os.remove(path)
            os.rename(temp_path, path)
        except Exception as e:
            if os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except:
                    pass
            print(f"Error saving table {table_name}: {e}")
            raise e

def insert_row(table_name, row_dict):
    """Inserts a single row into the Excel sheet."""
    df = load_table(table_name)
    new_row = pd.DataFrame([row_dict])
    df = pd.concat([df, new_row], ignore_index=True)
    save_table(table_name, df)

def update_row(table_name, key_col, key_val, update_dict):
    """Updates rows where key_col matches key_val with update_dict values."""
    df = load_table(table_name)
    indices = df[df[key_col].astype(str) == str(key_val)].index
    if len(indices) > 0:
        for idx in indices:
            for k, v in update_dict.items():
                df.at[idx, k] = v
        save_table(table_name, df)
        return True
    return False

def delete_row(table_name, key_col, key_val):
    """Deletes rows where key_col matches key_val."""
    df = load_table(table_name)
    df = df[df[key_col].astype(str) != str(key_val)]
    save_table(table_name, df)

def get_store_settings():
    """Loads store settings from the Excel table, with defaults."""
    try:
        df = load_table('store_settings')
        settings = {}
        for _, row in df.iterrows():
            k = str(row['key']).strip()
            v = str(row['value']).strip()
            if k:
                settings[k] = v
        
        defaults = {
            'store_name': 'فاتورتي',
            'logo_path': '',
            'phone': '',
            'email': '',
            'address': '',
            'footer_text': 'شكراً لتعاملكم معنا',
            'currency': 'ر.س',
            'tax_type': 'VAT',
            'tax_rate': '15'
        }
        for k, v in defaults.items():
            if k not in settings:
                settings[k] = v
        return settings
    except Exception as e:
        print(f"Error loading store settings: {e}")
        return {
            'store_name': 'فاتورتي',
            'logo_path': '',
            'phone': '',
            'email': '',
            'address': '',
            'footer_text': 'شكراً لتعاملكم معنا',
            'currency': 'ر.س',
            'tax_type': 'VAT',
            'tax_rate': '15'
        }

def save_store_settings(settings_dict):
    """Saves store settings back to the Excel table."""
    rows = []
    for k, v in settings_dict.items():
        rows.append({'key': k, 'value': str(v)})
    df = pd.DataFrame(rows)
    save_table('store_settings', df)


def reset_database_cleanly():
    """Performs a full clean system reset:
    1. Creates a timestamped backup folder.
    2. Clears all operational Excel sheets.
    3. Keeps only 'admin' user in users table.
    4. Keeps store_settings completely unchanged.
    5. Clears exported sheets and cached uploads.
    """
    import shutil
    
    # 1. Create Timestamped Backup Folder
    backup_parent_dir = os.path.join(DB_DIR, 'backups')
    os.makedirs(backup_parent_dir, exist_ok=True)
    
    timestamp = datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
    backup_dir = os.path.join(backup_parent_dir, f"reset_backup_{timestamp}")
    os.makedirs(backup_dir, exist_ok=True)
    
    # Backup all current Excel files in DB_DIR
    for filename in os.listdir(DB_DIR):
        file_path = os.path.join(DB_DIR, filename)
        if os.path.isfile(file_path) and filename.endswith('.xlsx') and not filename.startswith('~$'):
            try:
                shutil.copy2(file_path, os.path.join(backup_dir, filename))
            except Exception as e:
                print(f"Error copying backup for {filename}: {e}")
            
    # 2. Reset Tables Cleanly
    # We must reset products, customers, suppliers, sales, purchases, expenses, treasury, product_history, customer_history, supplier_history, shifts
    tables_to_wipe = [
        'products', 'customers', 'suppliers', 'sales', 'purchases', 
        'expenses', 'treasury', 'product_history', 'customer_history', 
        'supplier_history', 'shifts'
    ]
    
    for table in tables_to_wipe:
        # Create an empty DataFrame with correct columns from SCHEMAS
        columns = SCHEMAS[table]['columns']
        df_empty = pd.DataFrame(columns=columns)
        save_table(table, df_empty)
        
    # 3. Maintain Primary Admin User in users table
    users_df = load_table('users')
    admin_rows = users_df[users_df['username'] == 'admin']
    if admin_rows.empty:
        # If admin is missing (should not happen), we generate it with default password
        from werkzeug.security import generate_password_hash
        import uuid
        admin_id = str(uuid.uuid4())
        admin_row = {
            'id': admin_id,
            'username': 'admin',
            'password_hash': generate_password_hash('admin'),
            'role': 'admin',
            'permissions': 'products,sales,purchases,treasury,reports,customers,suppliers,users',
            'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        }
        df_admin = pd.DataFrame([admin_row])
    else:
        df_admin = admin_rows
        
    save_table('users', df_admin)
    
    # 4. Clean up generated Excel exports or temporary files in DB_DIR
    for filename in os.listdir(DB_DIR):
        if filename.endswith('.xlsx') and not filename.startswith('~$'):
            table_name = filename.rsplit('.', 1)[0]
            # If it's not a core table schema, delete it
            if table_name not in SCHEMAS:
                try:
                    os.remove(os.path.join(DB_DIR, filename))
                except Exception as e:
                    print(f"Error removing temporary sheet {filename}: {e}")
                    
    # 5. Clean up uploaded files in static/uploads (keep only store logo)
    uploads_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'static', 'uploads')
    if os.path.exists(uploads_dir):
        for filename in os.listdir(uploads_dir):
            # If it doesn't represent store logo, remove it
            if not filename.startswith('logo_store.'):
                try:
                    os.remove(os.path.join(uploads_dir, filename))
                except Exception as e:
                    print(f"Error removing uploaded file {filename}: {e}")


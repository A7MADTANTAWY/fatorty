import os
import shutil
from datetime import datetime, timedelta

def run_backup():
    """Runs a daily backup of all excel files inside the database folder.
    Cleans up backups older than 30 days."""
    try:
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        db_dir = os.path.join(base_dir, 'database')
        backup_parent_dir = os.path.join(db_dir, 'backups')
        
        # Today's date string
        today_str = datetime.now().strftime('%Y-%m-%d')
        today_backup_dir = os.path.join(backup_parent_dir, today_str)
        
        # Create backups folder if it doesn't exist
        os.makedirs(backup_parent_dir, exist_ok=True)
        
        # If backup for today already exists, skip
        if os.path.exists(today_backup_dir):
            print(f"Daily backup for {today_str} already exists. Skipping.")
            return
        
        # Gather all Excel files in db_dir (excluding backups and temp files)
        excel_files = [f for f in os.listdir(db_dir) if f.endswith('.xlsx') and not f.startswith('~$')]
        
        if not excel_files:
            print("No database files found to backup.")
            return
            
        # Create today's backup directory
        os.makedirs(today_backup_dir, exist_ok=True)
        
        for file in excel_files:
            src = os.path.join(db_dir, file)
            dst = os.path.join(today_backup_dir, file)
            shutil.copy2(src, dst)
            
        print(f"Daily backup successfully completed at: {today_backup_dir}")
        
        # Cleanup old backups (older than 30 days)
        cleanup_old_backups(backup_parent_dir, days=30)
        
    except Exception as e:
        print(f"Error during backup process: {e}")

def cleanup_old_backups(backup_parent_dir, days=30):
    """Deletes backup folders older than the specified number of days."""
    try:
        limit_date = datetime.now() - timedelta(days=days)
        
        for folder_name in os.listdir(backup_parent_dir):
            folder_path = os.path.join(backup_parent_dir, folder_name)
            
            # Ensure it is a directory and fits the format YYYY-MM-DD
            if os.path.isdir(folder_path):
                try:
                    folder_date = datetime.strptime(folder_name, '%Y-%m-%d')
                    if folder_date < limit_date:
                        shutil.rmtree(folder_path)
                        print(f"Cleaned up old backup folder: {folder_name}")
                except ValueError:
                    # Ignore folders that don't match date formatting
                    pass
    except Exception as e:
        print(f"Error during backup cleanup: {e}")

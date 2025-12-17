import os
import tarfile

# Config
DB_FOLDER = 'hitran_database'
OUTPUT_FILE = 'hitran_database_backup.tar.gz'

def combine_db():
    print(f"Combining files from '{DB_FOLDER}' into '{OUTPUT_FILE}'...")
    
    if not os.path.exists(DB_FOLDER):
        print(f"Error: Folder {DB_FOLDER} not found.")
        return

    try:
        with tarfile.open(OUTPUT_FILE, "w:gz") as tar:
            # Walk through the directory
            file_count = 0
            for root, dirs, files in os.walk(DB_FOLDER):
                for file in files:
                    file_path = os.path.join(root, file)
                    # Add file to tar
                    # arcname ensures we store it with relative path inside the archive
                    # e.g., hitran_database/tbl_1_1.data
                    arcname = os.path.relpath(file_path, start=os.path.dirname(DB_FOLDER))
                    tar.add(file_path, arcname=arcname)
                    file_count += 1
            
            print(f"Successfully archived {file_count} files.")
            print(f"Created: {os.path.abspath(OUTPUT_FILE)}")
            
    except Exception as e:
        print(f"Error creating archive: {e}")

if __name__ == "__main__":
    combine_db()







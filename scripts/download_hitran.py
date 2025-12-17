from hapi import *
import os
import sys

# Configuration
DB_FOLDER = 'hitran_database'
OUTPUT_FOLDER = 'hitran_par_files'
WAVENUM_MIN = 0
WAVENUM_MAX = 30000  # Covers Far IR to UV
SKIP_EXISTING = True

def setup_directories():
    if not os.path.exists(DB_FOLDER):
        os.makedirs(DB_FOLDER)
    if not os.path.exists(OUTPUT_FOLDER):
        os.makedirs(OUTPUT_FOLDER)
    
    # Initialize HAPI database
    db_begin(DB_FOLDER)

def get_all_iso_keys():
    """Returns a sorted list of (M, I) tuples from HAPI's internal ISO dictionary."""
    return sorted(ISO.keys())

def get_molecule_name(m):
    try:
        # HAPI stores molecule names in ISO dict under isotopologue 1 usually
        return ISO[(m, 1)][ISO_INDEX['mol_name']]
    except:
        return f"M{m}"

def download_all():
    print(f"--- HITRAN Complete Database Downloader ---")
    print(f"Database Folder: {DB_FOLDER}")
    print(f"Output Folder:   {OUTPUT_FOLDER}")
    print(f"Range:           {WAVENUM_MIN} - {WAVENUM_MAX} cm-1")
    print(f"-------------------------------------------")

    valid_keys = get_all_iso_keys()
    print(f"Found {len(valid_keys)} isotopologues to download.")

    success_count = 0
    fail_count = 0
    skip_count = 0

    for m, i in valid_keys:
        mol_name = get_molecule_name(m)
        # Construct a filename: M_Name_Iso_Range.par
        # e.g., 01_H2O_1_0-30000.par
        # Using zfill for better sorting
        filename_base = f"{m:02d}_{mol_name}_iso{i}_{WAVENUM_MIN}-{WAVENUM_MAX}"
        par_filename = os.path.join(OUTPUT_FOLDER, f"{filename_base}.par")
        table_name = f"tbl_{m}_{i}" # Simple table name for HAPI

        if SKIP_EXISTING and os.path.exists(par_filename):
            print(f"[SKIP] {par_filename} already exists.")
            skip_count += 1
            continue

        print(f"\n[DOWNLOADING] {mol_name} (M={m}, I={i}) ...")
        
        try:
            # Fetch data into local HAPI database
            # Note: This might take time for heavy molecules like CO2, H2O, CH4
            fetch(table_name, m, i, WAVENUM_MIN, WAVENUM_MAX)
            
            # Export to .par file
            print(f"  Exporting to {par_filename}...")
            select(table_name, destination=par_filename)
            
            # Optional: Drop table to save space in the binary format if we only want .par files
            # drop(table_name) 
            
            print(f"  SUCCESS.")
            success_count += 1
            
        except Exception as e:
            print(f"  FAILED: {e}")
            fail_count += 1

    print("\n--- Download Complete ---")
    print(f"Success: {success_count}")
    print(f"Skipped: {skip_count}")
    print(f"Failed:  {fail_count}")

if __name__ == "__main__":
    setup_directories()
    download_all()

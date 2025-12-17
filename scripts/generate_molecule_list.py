from hapi import *
import os
import json
import re

DB_FOLDER = 'hitran_database'

def generate_gas_list():
    if not os.path.exists(DB_FOLDER):
        print(f"Error: Database folder '{DB_FOLDER}' does not exist.")
        return

    print(f"Connecting to database in {DB_FOLDER}...")
    db_begin(DB_FOLDER)

    # Get list of tables in the database
    # HAPI stores tables as files in the folder.
    # We can use getTableList() but it returns tables currently in memory if I recall correctly,
    # or we can list the files.
    # Let's try to get tables from storage.
    
    # HAPI doesn't have a direct "list all tables in storage" function easily exposed in all versions,
    # but we can scan the filenames in DB_FOLDER.
    # Pattern: tbl_M_I.header (and .data)
    
    files = os.listdir(DB_FOLDER)
    tables = []
    pattern = re.compile(r'tbl_(\d+)_(\d+)\.header')
    
    available_data = []

    print("Scanning database files...")
    for f in files:
        match = pattern.match(f)
        if match:
            m = int(match.group(1))
            i = int(match.group(2))
            
            # Get Molecule Name
            # Using HAPI's ISO dictionary
            try:
                # Try to get name from ISO dict
                # The key is (M, 1) usually for the main molecule info
                mol_name = ISO[(m, 1)][ISO_INDEX['mol_name']]
            except:
                # Fallback if specific lookup fails
                try:
                    mol_name = moleculeName(m)
                except:
                    mol_name = f"Molecule {m}"

            available_data.append({
                "molecule_id": m,
                "isotopologue_id": i,
                "molecule_name": mol_name,
                "table_name": f"tbl_{m}_{i}"
            })

    # Sort by Molecule ID then Isotopologue ID
    available_data.sort(key=lambda x: (x['molecule_id'], x['isotopologue_id']))

    # Group by Molecule
    molecules = {}
    for entry in available_data:
        m_id = entry['molecule_id']
        m_name = entry['molecule_name']
        if m_id not in molecules:
            molecules[m_id] = {
                "id": m_id,
                "name": m_name,
                "isotopologues": []
            }
        molecules[m_id]['isotopologues'].append(entry['isotopologue_id'])

    # Convert to list
    result_list = list(molecules.values())

    # Output to JSON
    output_file = 'available_gases.json'
    with open(output_file, 'w') as f:
        json.dump(result_list, f, indent=4)

    print(f"\n--- Available Gases in '{DB_FOLDER}' ---")
    print(f"{'ID':<5} {'Name':<20} {'Isotopologues'}")
    print("-" * 50)
    for mol in result_list:
        iso_str = ", ".join(map(str, mol['isotopologues']))
        print(f"{mol['id']:<5} {mol['name']:<20} {iso_str}")
    
    print(f"\nSuccessfully generated gas list in '{output_file}'")

if __name__ == "__main__":
    generate_gas_list()


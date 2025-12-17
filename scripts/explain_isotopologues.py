from hapi import *
import sys

# Redirect stdout to capture output if needed, or just print to terminal
# We want to print the mapping of (Molecule ID, Isotopologue ID) -> Chemical Formula

print("--- HITRAN Isotopologue Mapping ---")
print(f"{'Mol ID':<8} {'Name':<10} {'Iso ID':<8} {'Formula/Abundance'}")
print("-" * 50)

# Iterate through common molecules
# We'll check the first few isotopologues for common molecules to give examples
example_mols = [1, 2, 6] # H2O, CO2, CH4

for m in example_mols:
    try:
        mol_name = ISO[(m, 1)][ISO_INDEX['mol_name']]
    except:
        continue
        
    # Find all isotopologues for this molecule in ISO dict
    # ISO keys are (M, I)
    
    # Filter ISO keys for this molecule M
    current_isos = [k[1] for k in ISO.keys() if k[0] == m]
    current_isos.sort()
    
    for i in current_isos:
        try:
            # Get isotopologue name/formula
            # The ISO dictionary in HAPI contains metadata
            # Let's inspect what's available in ISO_INDEX or the ISO entry itself
            iso_entry = ISO[(m, i)]
            
            # According to HAPI documentation/source:
            # ISO_INDEX = {'id': 0, 'iso_name': 1, 'abundance': 2, 'mass': 3, 'mol_name': 4}
            # So iso_entry is a tuple/list?
            
            # Let's try to access by index using ISO_INDEX
            iso_name = iso_entry[ISO_INDEX['iso_name']]
            abundance = iso_entry[ISO_INDEX['abundance']]
            
            print(f"{m:<8} {mol_name:<10} {i:<8} {iso_name} (Abundance: {abundance:.4e})")
        except Exception as e:
            print(f"{m:<8} {mol_name:<10} {i:<8} Error: {e}")

print("-" * 50)
print("Note: Iso ID 1 is typically the most abundant isotopologue found in Earth's atmosphere.")








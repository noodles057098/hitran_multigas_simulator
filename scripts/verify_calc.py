from hapi import *
import numpy as np
import os

# Config
DB_FOLDER = 'hitran_database' # Use the repo folder to be sure
db_begin(DB_FOLDER)

M = 1 # H2O
I = 1 # H2(16O)
T = 300.0
P = 1.0
Conc = 0.01
L = 100.0
Wav_um = 1.9030
Nu_center = 10000.0 / Wav_um
Nu_range = [Nu_center - 5, Nu_center + 5]

print(f"Checking H2O at {Wav_um} um ({Nu_center:.2f} cm-1)")

# Ensure data exists
table_name = 'tbl_verify_h2o'
try:
    fetch(table_name, M, I, Nu_range[0], Nu_range[1])
except:
    print("Fetch failed or data exists")

# Calculate with HITRAN_units=False (Current Code)
nu1, coef1 = absorptionCoefficient_Voigt(
    SourceTables=table_name,
    WavenumberRange=Nu_range,
    WavenumberStep=0.01,
    Environment={'T': T, 'p': P},
    Diluent={'self': Conc, 'air': 1.0 - Conc},
    HITRAN_units=False 
)

# Find peak near target
idx = np.abs(nu1 - Nu_center).argmin()
peak_coef1 = coef1[idx]
abs1_raw = peak_coef1 * L / np.log(10)
abs1_scaled = peak_coef1 * Conc * L / np.log(10)

print(f"\n--- Case 1: HITRAN_units=False ---")
print(f"Coef (cm-1): {peak_coef1:.4e}")
print(f"Absorbance (Raw * L): {abs1_raw:.4f}")
print(f"Absorbance (Scaled * Conc * L): {abs1_scaled:.4f}")

# Calculate with HITRAN_units=True (Default)
nu2, coef2 = absorptionCoefficient_Voigt(
    SourceTables=table_name,
    WavenumberRange=Nu_range,
    WavenumberStep=0.01,
    Environment={'T': T, 'p': P},
    Diluent={'self': Conc, 'air': 1.0 - Conc},
    HITRAN_units=True 
)

idx2 = np.abs(nu2 - Nu_center).argmin()
peak_coef2 = coef2[idx2]
abs2_raw = peak_coef2 * L / np.log(10)
abs2_scaled = peak_coef2 * Conc * L / np.log(10)

print(f"\n--- Case 2: HITRAN_units=True ---")
print(f"Coef (cm-1): {peak_coef2:.4e}")
print(f"Absorbance (Raw * L): {abs2_raw:.4f}")
print(f"Absorbance (Scaled * Conc * L): {abs2_scaled:.4f}")

print(f"\nTarget Absorbance: ~1.4")


from hapi import *
import numpy as np

# Config
DB_FOLDER = 'hitran_database'
db_begin(DB_FOLDER)

M = 1
I = 1
T = 300.0
P = 1.0
L = 100.0
Wav_um = 1.9030
Nu_center = 10000.0 / Wav_um
Nu_range = [Nu_center - 1, Nu_center + 1]

table_name = 'tbl_verify_h2o'

print(f"\n--- Testing Concentration Scaling Behavior ---")

# Run 1: Conc = 0.01
C1 = 0.01
nu1, coef1 = absorptionCoefficient_Voigt(
    SourceTables=table_name,
    WavenumberRange=Nu_range,
    WavenumberStep=0.01,
    Environment={'T': T, 'p': P},
    Diluent={'self': C1, 'air': 1.0 - C1},
    HITRAN_units=False 
)
peak1 = coef1.max()
print(f"Conc = {C1}: Peak Coef = {peak1:.6e}")

# Run 2: Conc = 1.0
C2 = 1.0
nu2, coef2 = absorptionCoefficient_Voigt(
    SourceTables=table_name,
    WavenumberRange=Nu_range,
    WavenumberStep=0.01,
    Environment={'T': T, 'p': P},
    Diluent={'self': C2, 'air': 0.0},
    HITRAN_units=False 
)
peak2 = coef2.max()
print(f"Conc = {C2}: Peak Coef = {peak2:.6e}")

ratio = peak2 / peak1
print(f"Ratio (Peak 1.0 / Peak 0.01): {ratio:.4f}")

if 90 < ratio < 110:
    print("CONCLUSION: HAPI SCALES output by Concentration.")
else:
    print("CONCLUSION: HAPI does NOT scale output linearly (only broadening changes).")







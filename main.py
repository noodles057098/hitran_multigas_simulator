import sys
import os
import json
import traceback
import numpy as np
import random
import shutil
import glob

# qdarkstyle import removed
# import qdarktheme (will use this if available)
import qdarktheme

from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                             QHBoxLayout, QLabel, QDoubleSpinBox, QComboBox, 
                             QGroupBox, QCheckBox, QMessageBox, QSpacerItem, 
                             QSizePolicy, QProgressBar, QAction, QActionGroup, QPushButton, 
                             QGridLayout, QScrollArea, QSplitter, QStyledItemDelegate, QStyle)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QObject
from PyQt5 import uic

import pyqtgraph as pg

# HAPI Import
# Ensure hapi is in path or installed
try:
    from hapi import *
except ImportError:
    print("Error: HAPI not found. Please pip install hapi.")
    sys.exit(1)

# Helper to load available gases
def load_gases():
    # Priority 1: custom json
    try:
        with open('available_gases.json', 'r') as f:
            return json.load(f)
    except FileNotFoundError:
        pass

    # Priority 2: Extract from HAPI metadata
    # hapi.ISO_ID contains [M, I, IsoName, Abundance, Mass, MolName]
    # We want unique MolName per M.
    gases_dict = {}
    
    # Access ISO_ID from globals since 'from hapi import *' is used
    source = globals().get('ISO_ID', {})
    
    for val in source.values():
        if len(val) >= 6:
            m_id = val[0]
            mol_name = val[5] # Index 5 is molecule name e.g. 'H2O'
            # Also sometimes val[-1] is used, check if it's string
            if isinstance(mol_name, str):
                gases_dict[m_id] = mol_name
    
    # Sort by ID
    gases_list = [{'id': mid, 'name': name} for mid, name in sorted(gases_dict.items())]
    
    if not gases_list:
        # Fallback to defaults if HAPI extraction fails
        return []
        
    return gases_list

AVAILABLE_GASES = load_gases()

class IndexManager:
    INDEX_FILE = 'hitran_file_index.json'
    REPO_DIR = 'hitran_database'
    RUNTIME_DIR = 'hitran_runtime'

    @staticmethod
    def ensure_folders():
        if not os.path.exists(IndexManager.REPO_DIR):
            os.makedirs(IndexManager.REPO_DIR)
        if not os.path.exists(IndexManager.RUNTIME_DIR):
            os.makedirs(IndexManager.RUNTIME_DIR)

    @staticmethod
    def build_index():
        print("Building file index...")
        index = {}
        if os.path.exists(IndexManager.REPO_DIR):
            for f in os.listdir(IndexManager.REPO_DIR):
                if f.startswith('tbl_') and (f.endswith('.data') or f.endswith('.header')):
                    # Name convention: tbl_M_I.ext
                    # We group by base name "tbl_M_I"
                    base = os.path.splitext(f)[0]
                    if base not in index:
                        index[base] = []
                    index[base].append(f)
        
        with open(IndexManager.INDEX_FILE, 'w') as f:
            json.dump(index, f)
        return index

    @staticmethod
    def get_files(base_name):
        if not os.path.exists(IndexManager.INDEX_FILE):
            return IndexManager.build_index().get(base_name, [])
        
        try:
            with open(IndexManager.INDEX_FILE, 'r') as f:
                index = json.load(f)
                return index.get(base_name, [])
        except:
            return IndexManager.build_index().get(base_name, [])

    @staticmethod
    def stage_file(base_name):
        """
        Links or copies files for 'base_name' from REPO to RUNTIME.
        Returns True if files were staged, False if not found in REPO.
        """
        files = IndexManager.get_files(base_name)
        if not files:
            # Try re-indexing once in case file was just added
            IndexManager.build_index()
            files = IndexManager.get_files(base_name)
            if not files:
                return False

        staged = False
        for f in files:
            src = os.path.join(IndexManager.REPO_DIR, f)
            dst = os.path.join(IndexManager.RUNTIME_DIR, f)
            if not os.path.exists(dst):
                if os.path.exists(src):
                    try:
                        # Try hardlink first (fast, saves space)
                        os.link(src, dst)
                    except:
                        # Fallback to copy
                        shutil.copy2(src, dst)
                    staged = True
        return staged

class DatabaseInitializer(QObject):
    finished = pyqtSignal()
    
    def run(self):
        IndexManager.ensure_folders()
        
        # Build index at startup if missing
        if not os.path.exists(IndexManager.INDEX_FILE):
            IndexManager.build_index()
            
        # Initialize HAPI with RUNTIME folder (likely empty or small)
        try:
            db_begin(IndexManager.RUNTIME_DIR)
            CalculationWorker._db_initialized = True
        except Exception as e:
            print(f"DB Init failed: {e}")
        self.finished.emit()

class CalculationWorker(QObject):
    finished = pyqtSignal(object) # Emit result (nu, total_absorbance, components_data)
    error = pyqtSignal(str)
    progress = pyqtSignal(str)

    # Static initialized flag
    _db_initialized = False

    def __init__(self, gas_configs, allow_download=True):
        super().__init__()
        self.gas_configs = gas_configs
        self.allow_download = allow_download
        self.db_name = IndexManager.RUNTIME_DIR # Use Runtime dir

    def run(self):
        try:
            # Ensure DB initialized
            if not CalculationWorker._db_initialized:
                 db_begin(self.db_name)
                 CalculationWorker._db_initialized = True
            
            # 1. Pre-check and Stage Data
            refresh_needed = False
            for config in self.gas_configs:
                if not config['enabled']: continue
                
                mol_id = config['mol_id']
                iso_id = config['iso_id']
                table_name = f"tbl_{mol_id}_{iso_id}"
                
                # Check if in Runtime
                if not os.path.exists(os.path.join(self.db_name, f"{table_name}.header")):
                    self.progress.emit(f"Staging data for {table_name}...")
                    # Try to stage from Repo
                    if IndexManager.stage_file(table_name):
                        refresh_needed = True
                    else:
                        # Not in Repo, will need download (handled in loop below)
                        pass

            if refresh_needed:
                self.progress.emit("Refreshing database index...")
                db_begin(self.db_name)

            # Determine global range
            min_v0 = min(c['v0'] for c in self.gas_configs if c['enabled'])
            max_v1 = max(c['v1'] for c in self.gas_configs if c['enabled'])
            
            # Convert to cm-1
            # nu = 10000 / lambda(um)
            # Max wavenumber corresponds to Min wavelength
            nu_max = 10000.0 / min_v0
            nu_min = 10000.0 / max_v1
            
            # Add a small buffer and ensure min < max
            if nu_min > nu_max:
                nu_min, nu_max = nu_max, nu_min
            
            nu_step = 0.01
            
            # Common wavenumber grid for plotting summation
            # We will calculate each component on this grid or interpolate?
            # HAPI calculates on its own grid. To sum them up, it's best to define a common grid.
            nu_grid = np.arange(nu_min, nu_max, nu_step)
            total_absorbance = np.zeros_like(nu_grid)
            
            components_results = []

            for config in self.gas_configs:
                if not config['enabled']:
                    continue
                
                mol_id = config['mol_id']
                iso_id = config['iso_id'] # Use primary isotopologue by default or user selection? UI currently selects Molecule.
                # Assuming Iso 1 for simplicity unless we add Iso selector. 
                # Or we can iterate all isos? Let's stick to Iso 1 for "Main" component simulation usually.
                # Update: Let's use Iso 1 as default.
                
                mol_name = config['name']
                T = config['T']
                P = config['P']
                Conc = config['Conc'] # 0.0-1.0
                L = config['L']
                
                # HAPI needs table name
                table_name = f"tbl_{mol_id}_{iso_id}"
                
                # Check range for this gas (user might have specified subset, but we plot full graph range?
                # The user requirement says "Start/End Wavelength" per gas.
                # So we only calculate this gas in its specific range.
                
                gas_nu_max = 10000.0 / config['v0']
                gas_nu_min = 10000.0 / config['v1']
                if gas_nu_min > gas_nu_max: gas_nu_min, gas_nu_max = gas_nu_max, gas_nu_min
                
                if self.allow_download:
                     # Online Mode (Standard): Prioritize Local (Runtime), but Download if missing/incomplete
                     # HAPI's fetch automatically checks if local data exists and covers the range.
                     # If local is sufficient, it uses it (fast). If not, it downloads.
                     try:
                         # Fetch checks active DB (Runtime)
                         # If it downloads, it goes to Runtime
                         self.progress.emit(f"Checking/Fetching data for {mol_name}...")
                         fetch(table_name, mol_id, iso_id, gas_nu_min, gas_nu_max)
                         
                         # Backup to Repo if new files appear?
                         # Simple check: if we just fetched, and files are in Runtime, copy to Repo if missing there.
                         # But let's keep it simple: assume user will re-run IndexManager next time.
                         
                     except Exception as e:
                         self.progress.emit(f"Download warning for {mol_name}: {e}")
                
                else:
                     # Offline Mode: Use Local Only (Runtime)
                     table_exists = False
                     try:
                        if os.path.exists(os.path.join(self.db_name, f"{table_name}.header")):
                             table_exists = True
                     except:
                        pass

                     if not table_exists:
                         self.progress.emit(f"Skipping {mol_name}: Data missing locally (Runtime/Repo) and download disabled.")
                         continue
                
                self.progress.emit(f"Calculating profile for {mol_name}...")
                
                # Calculate absorption coefficient
                # Note: Conc (Volume Mixing Ratio) affects self-broadening
                # Diluent: {'self': Conc, 'air': 1.0 - Conc}
                
                nu_calc, coef_calc = absorptionCoefficient_Voigt(
                    SourceTables=table_name,
                    WavenumberRange=[gas_nu_min, gas_nu_max],
                    WavenumberStep=nu_step,
                    Environment={'T': T, 'p': P},
                    Diluent={'self': Conc, 'air': 1.0 - Conc},
                    HITRAN_units=False
                )
                
                # Calculate absorbance (Optical Depth, Base e)
                # Without MoleFraction param (not supported in this HAPI version),
                # scale by mixing ratio explicitly.
                abs_calc = coef_calc * Conc * L
                # If Base 10 is needed: abs_calc = (coef_calc * Conc * L) / np.log(10)
                
                # Interpolate to common grid for summation
                # If ranges don't overlap, interp will fill zeros (default behavior of np.interp needs checking)
                # np.interp: if x < xp[0], returns fp[0]. We need 0 outside range.
                abs_interp = np.interp(nu_grid, nu_calc, abs_calc, left=0, right=0)
                
                total_absorbance += abs_interp
                
                components_results.append({
                    'name': mol_name,
                    'nu': nu_calc,
                    'absorbance': abs_calc,
                    'color': config['color'],
                    'params': {'T': T, 'P': P, 'Conc': Conc, 'L': L}
                })
            
            result = {
                'nu_grid': nu_grid,
                'total_absorbance': total_absorbance,
                'components': components_results
            }
            self.finished.emit(result)

        except Exception as e:
            self.error.emit(str(e))
            traceback.print_exc()

class GasItemDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        painter.save()
        
        # Draw Background
        if option.state & QStyle.State_Selected:
            painter.fillRect(option.rect, option.palette.highlight())
            painter.setPen(option.palette.highlightedText().color())
        else:
            painter.setPen(option.palette.text().color())
            
        text = index.data(Qt.DisplayRole)
        # Parse "Name (ID:X)"
        if text and "(" in text:
            parts = text.split("(")
            name = parts[0].strip()
            # "ID:1)" -> "ID:1"
            id_str = parts[1].replace(")", "").strip()
        else:
            name = text
            id_str = ""
            
        # Draw Name (Left)
        # Add padding
        rect = option.rect.adjusted(5, 0, -5, 0)
        
        painter.drawText(rect, Qt.AlignLeft | Qt.AlignVCenter, name)
        
        # Draw ID (Right)
        if id_str:
            painter.drawText(rect, Qt.AlignRight | Qt.AlignVCenter, id_str)
            
        painter.restore()

class ScientificDoubleSpinBox(QDoubleSpinBox):
    """
    Enhanced SpinBox that supports scientific notation string input (e.g. '1e-6').
    """
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setDecimals(10) # High precision for small numbers
        
    def validate(self, text, pos):
        # Allow typing 'e', '-', '.', numbers
        import re
        if re.match(r'^[+\-]?(?:[0-9]*\.?[0-9]+|[0-9]+\.?[0-9]*)(?:[eE][+\-]?[0-9]*)?$', text.strip()):
            return (2, text, pos) # Acceptable
        elif text.strip() == "" or text.strip() in "+-.":
             return (2, text, pos) # Intermediate
        return super().validate(text, pos)

    def valueFromText(self, text):
        try:
            return float(text)
        except ValueError:
            return 0.0

    def textFromValue(self, value):
        # Display as float, maybe auto-format if very small?
        # For now, standard format is fine, but with high decimals
        # Or format as scientific if < 1e-4
        if abs(value) > 0 and abs(value) < 1e-4:
            return f"{value:.4e}"
        return super().textFromValue(value)

class GasInputRow(QWidget):
    def __init__(self, index, parent=None):
        super().__init__(parent)
        self.layout = QHBoxLayout()
        self.layout.setContentsMargins(0, 1, 0, 1) # Reduced vertical margin
        self.setLayout(self.layout)
        
        # Checkbox to enable/disable
        self.chkEnable = QCheckBox(f"Gas {index+1}")
        self.chkEnable.setChecked(True)
        self.layout.addWidget(self.chkEnable)
        
        # Gas Selection
        self.comboGas = QComboBox()
        self.populate_gases()
        self.layout.addWidget(self.comboGas)
        self.layout.addSpacing(10) # Add some spacing after combo
        
        # Parameters
        self.spinT = self.create_spinbox(296.0, 0, 3000, "Temperature (K)")
        self.spinP = self.create_spinbox(1.0, 0, 100, "Pressure (atm)")
        
        # Use Scientific Spinbox for Concentration
        self.spinConc = self.create_scientific_spinbox(0.01, 0, 1.0, "Concentration X (0-1)")
        
        self.spinL = self.create_spinbox(100.0, 0, 100000, "Path Length (cm)")
        
        self.spinV0 = self.create_spinbox(1.3, 0.1, 1000, "Start Wavelength (um)")
        self.spinV1 = self.create_spinbox(1.5, 0.1, 1000, "End Wavelength (um)")

        # Use addWidget directly with minimal stretch/spacing
        # To make them closer, ensure no Stretch is added between label and spinbox
        self.layout.addWidget(QLabel("T(K):"))
        self.layout.addWidget(self.spinT)
        self.layout.addStretch(1) # Stretch between groups
        
        self.layout.addWidget(QLabel("P(atm):"))
        self.layout.addWidget(self.spinP)
        self.layout.addStretch(1) # Stretch between groups
        
        self.layout.addWidget(QLabel("X:"))
        self.layout.addWidget(self.spinConc)
        self.layout.addStretch(1) # Stretch between groups
        
        self.layout.addWidget(QLabel("L(cm):"))
        self.layout.addWidget(self.spinL)
        self.layout.addStretch(1) # Stretch between groups
        
        self.layout.addWidget(QLabel("v0(um):"))
        self.layout.addWidget(self.spinV0)
        self.layout.addStretch(1) # Stretch between groups
        
        self.layout.addWidget(QLabel("v1(um):"))
        self.layout.addWidget(self.spinV1)
        
        # Add a stretch at the end to push everything to the left
        # Removed stretch at end to allow distribution across width
        # self.layout.addStretch()
        
        # Color indicator (optional)
        self.color = ['r', 'g', 'b', 'c', 'm'][index % 5]
        lblColor = QLabel("█")
        lblColor.setStyleSheet(f"color: {self.color if self.color != 'c' else 'cyan'};") 
        # map matplotlib chars to css params roughly or use simple text
        self.layout.addWidget(lblColor)

    def create_scientific_spinbox(self, val, min_val, max_val, tooltip):
        sb = ScientificDoubleSpinBox()
        sb.setRange(min_val, max_val)
        sb.setValue(val)
        sb.setToolTip(tooltip)
        sb.setMinimumWidth(80) # Slightly wider for scientific
        return sb

    def create_spinbox(self, val, min_val, max_val, tooltip, decimals=2, step=0.1):
        sb = QDoubleSpinBox()
        sb.setRange(min_val, max_val)
        sb.setValue(val)
        sb.setDecimals(decimals)
        sb.setSingleStep(step)
        sb.setToolTip(tooltip)
        sb.setMinimumWidth(70)
        # Enable scientific notation if value is very small or user prefers
        # QDoubleSpinBox doesn't strictly support typing "e" by default in standard editing,
        # but it displays it if configured.
        # To strictly allow typing "1e-6", we usually need a validator or subclass, 
        # BUT standard Qt QDoubleSpinBox usually accepts 'e' input if configured?
        # Actually standard QDoubleSpinBox is a bit restrictive.
        # Let's try setting a display format or just rely on sufficient decimals.
        
        # However, for convenience, we can set a very high precision
        if "X" in tooltip or "Conc" in tooltip:
             sb.setDecimals(6) # Increase decimals for concentration
             
        return sb

    def populate_gases(self):
        # Default common gases
        common_gases = [
            (1, "H2O"), (2, "CO2"), (6, "CH4"), (5, "CO"), (4, "N2O")
        ]
        
        # If we have the full json loaded, use that, otherwise use common
        source = AVAILABLE_GASES if AVAILABLE_GASES else [{'id': m, 'name': n} for m, n in common_gases]
        
        for g in source:
            self.comboGas.addItem(f"{g['name']} (ID:{g['id']})", g['id'])
            
        # Use custom delegate for alignment
        self.comboGas.setItemDelegate(GasItemDelegate(self.comboGas))
            
    def get_config(self):
        if not self.chkEnable.isChecked():
            return {'enabled': False}
        
        return {
            'enabled': True,
            'mol_id': self.comboGas.currentData(),
            'iso_id': 1, # Default to 1 for now
            'name': self.comboGas.currentText().split(' ')[0],
            'T': self.spinT.value(),
            'P': self.spinP.value(),
            'Conc': self.spinConc.value(),
            'L': self.spinL.value(),
            'v0': self.spinV0.value(),
            'v1': self.spinV1.value(),
            'color': self.color
        }

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        # Load UI
        uic.loadUi('mainwindow.ui', self)
        
        # --- UI Layout Re-structuring ---
        # Goal: Remove GroupBoxes and layout everything directly for max space efficiency.
        # Structure: 
        # Main VBox
        #   -> Top HBox
        #       -> Gas Scroll Area (Left)
        #       -> Controls VBox (Right)
        #   -> Plot Widget
        #   -> Legend Scroll
        
        # 1. Extract Key Widgets & Reparent to detach from old layout
        self.gasScrollArea = self.findChild(QScrollArea, 'scrollArea')
        self.gasScrollArea.setParent(None)
        
        self.plotWidget = self.findChild(QWidget, 'plotWidget')
        self.plotWidget.setParent(None)
        
        # 2. Create NEW Central Widget and Main Layout
        new_central = QWidget()
        self.setCentralWidget(new_central)
        main_layout = QVBoxLayout(new_central)
        main_layout.setContentsMargins(2, 2, 2, 2)
        main_layout.setSpacing(2)
        
        # 3. Top Area (Gas Inputs + Controls)
        top_container = QWidget()
        top_layout = QHBoxLayout(top_container)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.setSpacing(10)
        
        # Left: Gas Inputs (Scroll Area)
        self.gasScrollArea.setFrameShape(0) # No border
        self.gasScrollArea.setStyleSheet("background-color: transparent;")
        top_layout.addWidget(self.gasScrollArea, stretch=3)
        
        # Right: Controls
        controls_container = QWidget()
        self.controlsLayout = QVBoxLayout(controls_container)
        self.controlsLayout.setAlignment(Qt.AlignTop)
        self.controlsLayout.setContentsMargins(0, 2, 0, 0) 
        self.controlsLayout.setSpacing(8)
        
        top_layout.addWidget(controls_container, stretch=1)
        
        # Adjust horizontal stretch (Gas Inputs : Controls)
        top_layout.setStretch(0, 5) 
        top_layout.setStretch(1, 1)

        # --- Main Splitter (Top, Plot) ---
        self.mainSplitter = QSplitter(Qt.Vertical)
        
        # 1. Top Area (Gas + Controls)
        top_container.setMinimumHeight(100) 
        self.mainSplitter.addWidget(top_container)
        
        # 2. Plot Area
        self.mainSplitter.addWidget(self.plotWidget)
        
        # Configure Splitter Behavior
        self.mainSplitter.setStretchFactor(0, 0) # Top doesn't auto-expand
        self.mainSplitter.setStretchFactor(1, 1) # Plot expands
        
        # Set Initial Sizes (Top ~210px to ensure 5 rows visible, Plot Rest)
        self.mainSplitter.setSizes([210, 600])
        
        self.mainSplitter.setCollapsible(0, True)
        self.mainSplitter.setCollapsible(1, False)
        
        # Add to Main Layout
        main_layout.addWidget(self.mainSplitter)
        
        # --- RE-CREATE CONTROLS ---
        # Since we discarded the old layout structures, we create fresh control widgets
        
        # Calculate Button
        self.btnCalculate = QPushButton("Calculate Plot Spectrum") 
        self.controlsLayout.addWidget(self.btnCalculate)
        self.btnCalculate.setMinimumHeight(35)
        
        # Style Calculate Button
        self.btnCalculate.setStyleSheet("""
            QPushButton {
                background-color: #0e639c;
                border: 1px solid #0e639c;
                color: white;
                border-radius: 5px;
                font-size: 11pt;
                padding: 5px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #1177bb;
            }
            QPushButton:pressed {
                background-color: #094771;
            }
            QPushButton:disabled {
                background-color: #3a3d41;
                border-color: #3a3d41;
                color: #888;
            }
        """)
        
        # Clear Plot Button
        self.btnClearPlot = QPushButton("Clear Plot")
        self.btnClearPlot.setMinimumHeight(30)
        self.btnClearPlot.clicked.connect(self.clear_plot)
        self.controlsLayout.addWidget(self.btnClearPlot)
        
        # Divider / Spacing
        self.controlsLayout.addSpacing(5)
        
        # Checkboxes
        self.chkAllowDownload = QCheckBox("Allow HITRAN Download")
        self.chkAllowDownload.setChecked(True) # Online default for v1.0.2
        self.chkAllowDownload.setToolTip("Checked: Fetch missing data from HITRAN online.\\nUnchecked: Use local database only.")
        self.controlsLayout.addWidget(self.chkAllowDownload)
        
        self.chkXAxisDesc = QCheckBox("X-Axis Descending")
        self.chkXAxisDesc.setChecked(False)
        self.chkXAxisDesc.setToolTip("Reverse X-axis (High Wavelength/Low Wavenumber on left)")
        self.chkXAxisDesc.toggled.connect(self.update_plot_x_direction)
        self.controlsLayout.addWidget(self.chkXAxisDesc)

        # Theme selector (moved from menu bar to the top-right controls area)
        self.controlsLayout.addSpacing(8)
        theme_row = QHBoxLayout()
        theme_row.setContentsMargins(0, 0, 0, 0)
        theme_row.setSpacing(6)
        lblTheme = QLabel("Theme:")
        lblTheme.setStyleSheet("color: #aaa;")
        theme_row.addWidget(lblTheme)
        self.comboTheme = QComboBox()
        self.comboTheme.addItems(["Dark Modern", "Light Modern", "Dark Legacy (QDarkStyle)", "Fusion Light", "Windows Native"])
        self.comboTheme.currentTextChanged.connect(self.apply_theme)
        theme_row.addWidget(self.comboTheme)
        self.controlsLayout.addLayout(theme_row)
        
        # Add stretch to push controls up
        self.controlsLayout.addStretch()

        # --- LOGIC INITIALIZATION ---
        
        self.active_curves = []
        self.existing_labels = set()
        
        # Connect Calculate Signal
        self.btnCalculate.clicked.connect(self.start_calculation)
        
        # DB Initialization
        self.btnCalculate.setEnabled(False)
        self.statusBar().showMessage("Initializing database in background...")
        
        self.db_thread = QThread()
        self.db_worker = DatabaseInitializer()
        self.db_worker.moveToThread(self.db_thread)
        self.db_thread.started.connect(self.db_worker.run)
        self.db_worker.finished.connect(self.on_db_init_finished)
        self.db_worker.finished.connect(self.db_thread.quit)
        self.db_worker.finished.connect(self.db_worker.deleteLater)
        self.db_thread.finished.connect(self.db_thread.deleteLater)
        self.db_thread.start()
        
        # Setup Gas Input Rows
        self.gas_rows = []
        # The 'scrollArea' we preserved still has its 'scrollAreaWidgetContents'.
        # We need to find the layout inside it.
        # Note: In UI file, scrollArea -> scrollAreaWidgetContents -> verticalLayout
        contents_widget = self.gasScrollArea.widget()
        gas_layout = contents_widget.layout()
        if gas_layout:
            gas_layout.setSpacing(2) # Reduce row spacing
            gas_layout.setContentsMargins(0, 0, 0, 0)
        
        # IMPORTANT: The old rows from UI (if any placeholder) should be cleared,
        # but usually we add ours.
        # But wait, did I discard the widgets inside gasLayout? No, I just moved scrollArea.
        # So contents are preserved.
        
        for i in range(5):
            row = GasInputRow(i)
            self.gas_rows.append(row)
            gas_layout.addWidget(row)
            
            # Defaults
            if i == 1: # CO2
                row.comboGas.setCurrentIndex(1)
            elif i == 2: # CH4
                row.comboGas.setCurrentIndex(5)
        
        gas_layout.addItem(QSpacerItem(20, 40, QSizePolicy.Minimum, QSizePolicy.Expanding))
        
        # Setup Plot Widget
        self.plotWidget.addLegend(offset=(30, 30))
        # Crosshair & hover info
        self.crosshair_v = pg.InfiniteLine(angle=90, movable=False, pen=pg.mkPen('#888', style=Qt.DashLine))
        self.crosshair_h = pg.InfiniteLine(angle=0, movable=False, pen=pg.mkPen('#888', style=Qt.DashLine))
        self.plotWidget.addItem(self.crosshair_v, ignoreBounds=True)
        self.plotWidget.addItem(self.crosshair_h, ignoreBounds=True)
        self.hover_text = pg.TextItem("", anchor=(0, 1))
        self.hover_text.setZValue(10)
        self.plotWidget.addItem(self.hover_text)
        self.hover_proxy = pg.SignalProxy(self.plotWidget.scene().sigMouseMoved, rateLimit=60, slot=self.on_mouse_moved)
        self.curve_data = []
        
        # Status Bar Progress
        self.progressBar = QProgressBar()
        self.progressBar.setVisible(False)
        self.statusBar().addPermanentWidget(self.progressBar)
        
        # Hide menu bar (theme control now placed in the controls panel)
        self.menuBar().setVisible(False)
        self.apply_theme("Dark Modern")
        
        # Color Palette
        self.plot_colors = [
            (0, 255, 255), (255, 0, 255), (255, 255, 0), (50, 255, 50),
            (255, 80, 80), (100, 150, 255), (255, 165, 0), (238, 130, 238),
            (64, 224, 208), (255, 215, 0), (255, 105, 180), (173, 255, 47)
        ]
        self.plot_color_index = 0

    def apply_theme(self, theme_name):
        app = QApplication.instance()
        app.setStyleSheet("") # Reset
        
        # Common plot styles
        plot_bg = 'k'
        axis_pen = '#EEE'
        grid_alpha = 0.3
        
        if theme_name == "Dark Modern":
            try:
                app.setStyleSheet(qdarktheme.load_stylesheet(theme="dark"))
                self.apply_dark_title_bar(True)
            except:
                # Fallback if qdarktheme fails, but we removed qdarkstyle
                pass
            
            # Extra tweaks for Dark Modern UI
            extra_css = """
                /* Global Font & Colors */
                QWidget {
                    font-family: 'Segoe UI', 'Microsoft YaHei', sans-serif;
                    font-size: 10pt;
                    color: #e0e0e0;
                }
                
                QMainWindow, QScrollArea, QWidget#scrollAreaWidgetContents {
                    background-color: #1e1e1e;
                }

                /* GroupBox Styling - REMOVED or Minimal */
                QGroupBox {
                    border: none;
                    margin-top: 0px;
                }

                /* Input Fields */
                QDoubleSpinBox, QComboBox {
                    background-color: #3c3c3c;
                    border: 1px solid #555555;
                    border-radius: 4px;
                    padding: 4px 8px;
                    color: #f0f0f0;
                    min-height: 20px;
                }
                QDoubleSpinBox:focus, QComboBox:focus {
                    border: 1px solid #007acc; /* Blue focus */
                    background-color: #404040;
                }
                QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {
                    background-color: transparent;
                    width: 16px;
                }
                
                /* Labels */
                QLabel {
                    color: #cccccc;
                    font-weight: normal;
                }

                /* Checkboxes */
                QCheckBox {
                    spacing: 5px;
                    margin: 0px;
                    padding: 0px; /* Compact padding */
                }
                QCheckBox::indicator {
                    width: 18px;
                    height: 18px;
                    border: 1px solid #666;
                    border-radius: 3px;
                    background-color: #333;
                }
                QCheckBox::indicator:checked {
                    background-color: #007acc;
                    border-color: #007acc;
                }

                /* Push Buttons - General */
                QPushButton {
                    background-color: #3c3c3c;
                    border: 1px solid #555;
                    border-radius: 5px;
                    color: white;
                    padding: 6px 15px;
                    font-weight: bold;
                }
                QPushButton:hover {
                    background-color: #4a4a4a;
                    border-color: #666;
                }
                QPushButton:pressed {
                    background-color: #2d2d2d;
                }

                /* Status Bar - Compact */
                QStatusBar {
                    min-height: 20px;
                    max-height: 24px;
                    background-color: #1e1e1e;
                    border-top: 1px solid #333;
                    color: #aaa;
                }
                QStatusBar::item {
                    border: none;
                }
                QProgressBar {
                    max-height: 10px;
                    min-height: 10px;
                    border: 1px solid #444;
                    border-radius: 5px;
                    background-color: #2d2d2d;
                    text-align: center;
                }
                QProgressBar::chunk {
                    background-color: #0e639c;
                    border-radius: 4px;
                }
            """
            
            app.setStyleSheet(app.styleSheet() + extra_css)
            plot_bg = '#1e1e1e' # VSCode-like dark bg
            axis_pen = '#d4d4d4'

        elif theme_name == "Light Modern":
            try:
                app.setStyleSheet(qdarktheme.load_stylesheet(theme="light"))
                self.apply_dark_title_bar(False)
            except:
                app.setStyle("Fusion")
            
            app.setStyleSheet(app.styleSheet() + """
                QCheckBox::indicator { width: 20px; height: 20px; }
            """)
            plot_bg = 'w'
            axis_pen = 'k'

        elif theme_name == "Dark Legacy (QDarkStyle)":
            # app.setStyleSheet(qdarkstyle.load_stylesheet(qt_api='pyqt5'))
            # Fallback to dark theme since qdarkstyle is removed
            try:
                app.setStyleSheet(qdarktheme.load_stylesheet(theme="dark"))
                self.apply_dark_title_bar(True)
            except:
                pass 
            plot_bg = '#19232D'
            axis_pen = '#F0F0F0'

        elif theme_name == "Fusion Light":
            app.setStyle("Fusion")
            self.apply_dark_title_bar(False)
            plot_bg = 'w'
            axis_pen = 'k'
            
        elif theme_name == "Windows Native":
            app.setStyle("Windows")
            self.apply_dark_title_bar(False)
            plot_bg = 'w'
            axis_pen = 'k'

        # Update Plot Style
        self.plotWidget.setBackground(plot_bg)
        styles = {'color': axis_pen, 'font-size': '10pt'}
        self.plotWidget.setLabel('left', 'Absorbance', **styles)
        self.plotWidget.setLabel('bottom', 'Wavelength', units='um', **styles)
        self.plotWidget.showGrid(x=True, y=True, alpha=grid_alpha)
        
        # Configure Axis to not use scientific notation
        left_axis = self.plotWidget.getAxis('left')
        left_axis.enableAutoSIPrefix(False) # Disable SI prefixes (k, M, G etc)
        
        # Force standard notation if possible, though pyqtgraph usually defaults to scientific for large/small numbers.
        # We can set a custom TickString converter if needed, but enableAutoSIPrefix(False) helps.
        # Another way is setLogMode(False, False) which is default.
        
        # To enforce standard notation strictly requires subclassing or a callback, 
        # but disabling SI prefix is usually what users mean by "raw values".
        
        self.plotWidget.getAxis('bottom').setPen(axis_pen)
        self.plotWidget.getAxis('left').setPen(axis_pen)
        self.plotWidget.getAxis('bottom').setTextPen(axis_pen)
        self.plotWidget.getAxis('left').setTextPen(axis_pen)
        
        # Configure Top Axis (Wavenumber cm-1)
        self.plotWidget.showAxis('top', True)
        self.plotWidget.getAxis('top').setPen(axis_pen)
        self.plotWidget.getAxis('top').setTextPen(axis_pen)
        self.plotWidget.getAxis('top').setLabel('Wavenumber', units='cm-1', **styles)
        
        # Link top axis to bottom axis with inverse mapping
        # Since Bottom is Wavelength (um) and Top is Wavenumber (cm-1), relation is nu = 10000/lambda
        # This is non-linear. PyQtGraph view boxes link linearly.
        # To display non-linear dual axis correctly, we usually need to update the ticks manually 
        # based on the view range change, OR assume a narrow enough range where it's approx linear (not true here).
        # 
        # Correct approach for non-linear dual axis in pyqtgraph:
        # We need to listen to sigXRangeChanged and update the top axis ticks to match the bottom axis.
        # We'll attach a custom update function.
        
        self.plotWidget.sigXRangeChanged.connect(self.update_top_axis)

    def update_top_axis(self):
        # Get the current view range of the main plot (Bottom Axis: Wavelength um)
        # Note: viewRange returns the data coordinates of the visible area
        vb = self.plotWidget.plotItem.vb
        (min_wl, max_wl) = vb.viewRange()[0]
        
        # Avoid division by zero/negative if range is weird
        if min_wl <= 1e-5: min_wl = 1e-5
        if max_wl <= 1e-5: max_wl = 1e-5
        
        # Calculate corresponding wavenumbers
        # Note: min_wl corresponds to max_nu, max_wl corresponds to min_nu
        nu_at_min_wl = 10000.0 / min_wl
        nu_at_max_wl = 10000.0 / max_wl
        
        max_nu = max(nu_at_min_wl, nu_at_max_wl)
        min_nu = min(nu_at_min_wl, nu_at_max_wl)
        
        span_nu = max_nu - min_nu
        if span_nu <= 0: 
            self.plotWidget.getAxis('top').setTicks([])
            return
        
        # Determine step size
        # We want about 5-8 ticks
        target_tick_count = 6
        raw_step = span_nu / target_tick_count
        
        # Find nice step magnitude (10^k)
        mag = 10 ** np.floor(np.log10(raw_step))
        # Normalized step
        norm_step = raw_step / mag
        
        # Snap to nice multipliers
        if norm_step < 1.5:
            step = 1.0 * mag
        elif norm_step < 3.0:
            step = 2.0 * mag
        elif norm_step < 7.0:
            step = 5.0 * mag
        else:
            step = 10.0 * mag
            
        # Determine Decimal Precision for Labels
        # If step is >= 1, 0 decimals. If < 1, need decimals.
        if step >= 1:
            decimals = 0
        else:
            # e.g. step 0.1 -> 1 decimal, 0.01 -> 2
            decimals = int(np.ceil(-np.log10(step)))
            
        fmt = f"{{:.{decimals}f}}"
        
        # Generate Ticks
        start_nu = np.ceil(min_nu / step) * step
        
        ticks_major = []
        
        val = start_nu
        # Use epsilon to handle floating point inequality issues at boundary
        while val <= max_nu + (step * 0.001):
            wl = 10000.0 / val
            ticks_major.append((wl, fmt.format(val)))
            val += step
            
        # Apply to top axis
        self.plotWidget.getAxis('top').setTicks([ticks_major, []])

    def apply_dark_title_bar(self, enable):
        """
        Attempt to enable Windows 10/11 Dark Title Bar using DWM API.
        """
        try:
            import ctypes
            from ctypes import windll, c_int, byref
            
            # DWMWA_USE_IMMERSIVE_DARK_MODE = 20 (Windows 10 2004+ and Windows 11)
            # DWMWA_USE_IMMERSIVE_DARK_MODE_BEFORE_20H1 = 19
            
            hwnd = int(self.winId())
            
            # SetAttribute(hwnd, attr, &value, sizeof(value))
            value = c_int(1 if enable else 0)
            
            # Try attribute 20
            windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, byref(value), 4)
            
            # If that failed or on older version, one might try 19, 
            # but usually 20 covers modern dark mode needs.
        except:
            pass

    def on_db_init_finished(self):
        self.btnCalculate.setEnabled(True)
        self.statusBar().showMessage("Database ready.", 5000)

    def update_plot_x_direction(self):
        """Invert X-axis if checkbox is checked."""
        invert = self.chkXAxisDesc.isChecked()
        self.plotWidget.getPlotItem().invertX(invert)
        self.update_top_axis() # Update top axis ticks as well

    def clear_plot(self):
        self.plotWidget.clear()
        
        # Re-add crosshair and hover text after clear
        if hasattr(self, 'crosshair_v'):
            self.plotWidget.addItem(self.crosshair_v, ignoreBounds=True)
        if hasattr(self, 'crosshair_h'):
            self.plotWidget.addItem(self.crosshair_h, ignoreBounds=True)
        if hasattr(self, 'hover_text'):
            self.plotWidget.addItem(self.hover_text)
            
        self.plot_color_index = 0
        self.existing_labels = set()
        self.curve_data = []
        
        # Clear visibility controls (No longer used, but clear list just in case)
        self.active_curves = []

    def start_calculation(self):
        configs = [row.get_config() for row in self.gas_rows]
        if not any(c['enabled'] for c in configs):
            QMessageBox.warning(self, "Warning", "Please enable at least one gas.")
            return

        self.btnCalculate.setEnabled(False)
        self.progressBar.setVisible(True)
        self.progressBar.setRange(0, 0) # Indeterminate
        self.statusBar().showMessage("Calculating...")
        
        allow_download = self.chkAllowDownload.isChecked()
        
        self.thread = QThread()
        self.worker = CalculationWorker(configs, allow_download=allow_download)
        self.worker.moveToThread(self.thread)
        
        # Ensure hover data holder exists
        if not hasattr(self, 'curve_data'):
            self.curve_data = []
        
        self.thread.started.connect(self.worker.run)
        self.worker.finished.connect(self.on_calculation_finished)
        self.worker.error.connect(self.on_calculation_error)
        self.worker.progress.connect(self.update_status)
        
        # Clean up
        self.worker.finished.connect(self.thread.quit)
        self.worker.finished.connect(self.worker.deleteLater)
        self.thread.finished.connect(self.thread.deleteLater)
        
        self.thread.start()

    def update_status(self, msg):
        self.statusBar().showMessage(msg)

    def on_calculation_finished(self, result):
        self.btnCalculate.setEnabled(True)
        self.progressBar.setVisible(False)
        self.statusBar().showMessage("Calculation Complete.")
        
        # NOTE: self.plotWidget.clear() is REMOVED to allow overlay.
        # User must click "Clear Plot" to clear.
        
        # Plot Total
        nu_grid = result['nu_grid']
        total_abs = result['total_absorbance']
        
        # Convert nu (cm-1) back to um for x-axis
        # avoid div by zero
        wl_grid = 10000.0 / nu_grid
        
        # Only show Total if more than one gas is enabled
        enabled_count = len(result['components'])
        if enabled_count > 1:
            # Name Total with simple distinctive text or timestamp? 
            # If overlaying, multiple "Total"s might be confusing. 
            # We can't list all params in "Total" label easily.
            # Use random color for Total to distinguish from previous runs? 
            # Or keep it white but maybe dashed? Let's stick to White for now.
            total_curve = self.plotWidget.plot(wl_grid, total_abs, pen=pg.mkPen('w', width=4), name="Total (Mixed)")
            self.curve_data.append({
                'curve': total_curve,
                'x': np.array(wl_grid),
                'y': np.array(total_abs),
                'label': "Total (Mixed)",
                'visible_fn': total_curve.isVisible
            })
            
            # (Checkbox logic removed per user request)
            
            self.active_curves.append({'curve': total_curve})
        elif enabled_count == 1:
            pass
        
        # Plot Components (optional, thinner lines)
        for comp in result['components']:
            wl = 10000.0 / comp['nu']
            
            # Use cyclic distinct color palette
            c = self.plot_colors[self.plot_color_index % len(self.plot_colors)]
            self.plot_color_index += 1
            
            # If only one gas, make the component line thicker to look like the main result
            width = 4 if enabled_count == 1 else 2
            style = Qt.SolidLine if enabled_count == 1 else Qt.DashLine
            
            # Construct detailed label
            p = comp['params']
            label = f"{comp['name']} (T={p['T']}K, P={p['P']}atm, X={p['Conc']}, L={p['L']}cm)"
            
            # Check for duplicates (same gas, same parameters)
            if label in self.existing_labels:
                continue
            
            self.existing_labels.add(label)
            
            curve_item = self.plotWidget.plot(wl, comp['absorbance'], pen=pg.mkPen(c, width=width, style=style), name=label)
            
            # Store reference to clean up later
            self.active_curves.append({'curve': curve_item})
            # Store hover data
            self.curve_data.append({
                'curve': curve_item,
                'x': np.array(wl),
                'y': np.array(comp['absorbance']),
                'label': label,
                'visible_fn': curve_item.isVisible
            })

    def on_calculation_error(self, err_msg):
        self.btnCalculate.setEnabled(True)
        self.progressBar.setVisible(False)
        self.statusBar().showMessage("Error occurred.")
        QMessageBox.critical(self, "Error", f"Calculation failed:\n{err_msg}")

    def on_mouse_moved(self, evt):
        """Display crosshair and nearest curve value under mouse."""
        if not hasattr(self, 'curve_data'):
            return
        if not self.curve_data:
            return
        pos = evt[0]
        vb = self.plotWidget.getPlotItem().vb
        try:
            mouse_point = vb.mapSceneToView(pos)
        except Exception:
            return
        x = mouse_point.x()
        y = mouse_point.y()
        self.crosshair_v.setPos(x)
        self.crosshair_h.setPos(y)

        # Collect info for all visible curves
        visible_items = []
        
        # Calculate common X info
        wl_mouse = x
        try:
            nu_mouse = 10000.0 / wl_mouse if wl_mouse != 0 else float('inf')
        except Exception:
            nu_mouse = 0.0

        for item in self.curve_data:
            try:
                if item.get('visible_fn') and not item['visible_fn']():
                    continue
                x_arr = item.get('x')
                y_arr = item.get('y')
                if x_arr is None or y_arr is None or len(x_arr) == 0:
                    continue
                
                # Check range
                x_min, x_max = min(x_arr[0], x_arr[-1]), max(x_arr[0], x_arr[-1])
                if not (x_min <= x <= x_max):
                    continue

                idx = (np.abs(x_arr - x)).argmin()
                y_val = y_arr[idx]
                visible_items.append((item['label'], y_val))
            except Exception:
                continue

        if not visible_items:
            self.hover_text.setText("")
            return

        # Sort: "Total (Mixed)" always first
        visible_items.sort(key=lambda x: 0 if "Total (Mixed)" in x[0] else 1)

        if len(visible_items) == 1:
            label, y_val = visible_items[0]
            text = f"{label}: λ={wl_mouse:.4f} µm, Abs={y_val:.4e}"
        else:
            # Header with X info
            text = f"λ={wl_mouse:.4f} µm (ν={nu_mouse:.2f} cm⁻¹)\n"
            # Lines for each curve
            for label, y_val in visible_items:
                text += f"{label}: Abs={y_val:.4e}\n"
            text = text.strip()

        self.hover_text.setText(text)
        # Position text at cursor (anchor handles offset)
        self.hover_text.setPos(x, y)

if __name__ == '__main__':
    # Set Environment Variable to force Fusion style which often works better with dark themes on Windows
    os.environ['QT_API'] = 'pyqt5'
    
    # Enable High DPI scaling
    if hasattr(Qt, 'AA_EnableHighDpiScaling'):
        QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    if hasattr(Qt, 'AA_UseHighDpiPixmaps'):
        QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    
    app = QApplication(sys.argv)
    
    # Style loading is now handled in MainWindow apply_theme
    # But we can force a default font or other app-wide settings here if needed

    window = MainWindow()
    window.show()
    sys.exit(app.exec_())

# HITRAN Multi-Gas Simulator (v1.0.2)

![Python](https://img.shields.io/badge/Python-3.8%2B-blue)
![License](https://img.shields.io/badge/License-MIT-green)

A powerful, user-friendly GUI application for simulating gas absorption spectra using the HITRAN database and HAPI library.

## ✨ Features

*   **Multi-Gas Simulation**: Simulate and overlay absorption spectra for multiple gas components simultaneously.
*   **Dynamic Data Loading**: Automatically fetches available gas molecules from the HAPI database.
*   **Interactive Plotting**:
    *   Real-time zooming and panning.
    *   **Smart Cursor**: Hover to see precise Wavelength (λ), Wavenumber (ν), and Absorbance (Abs) values.
    *   Support for "Total Mixed" absorbance curve.
*   **Adjustable UI**:
    *   Optimized layout for maximum plot visibility.
    *   Draggable splitters to resize control and plot areas.
    *   Customizable themes (Dark/Light modes).
*   **Smart Database Management**:
    *   **Online Download**: Automatically downloads missing HITRAN data on-the-fly (optional).
    *   **Local Cache**: Manages a local `hitran_runtime` folder to speed up subsequent simulations.
    *   **Stand-alone**: Available as a portable `.exe` (Windows) requiring no Python installation.

## 🚀 Installation & Usage

### Option 1: Standalone Executable (Recommended for Users)
1.  Go to the [Releases](../../releases) page.
2.  Download the latest `HITRAN_Release_v1.0.2.zip`.
3.  Unzip the folder.
4.  Run `HITRAN_Simulator_v1.0.2.exe`.

### Option 2: Running from Source (For Developers)

**Prerequisites:**
*   Python 3.8+
*   pip

1.  **Clone the repository:**
    ```bash
    git clone https://github.com/noodles057098/hitran_multigas_simulator.git
    cd hitran_multigas_simulator
    ```

2.  **Install dependencies:**
    ```bash
    pip install numpy pyqt5 pyqtgraph pyqtdarktheme
    # Note: 'hapi' is included in the source or needs to be installed if updated.
    ```

3.  **Run the application:**
    ```bash
    python main.py
    ```

## 🛠️ How to Use

1.  **Configure Gases**:
    *   Select a gas (e.g., H2O, CO2) from the dropdown.
    *   Set Temperature (K), Pressure (atm), Concentration (0-1), and Path Length (cm).
    *   Define the spectral range (Start/End Wavelength in µm).
    *   Check the box to enable the gas.

2.  **Calculate**:
    *   Click **"Calculate Plot Spectrum"**.
    *   If "Allow HITRAN Download" is checked, it will fetch data if missing locally.

3.  **Analyze**:
    *   Use the mouse to hover over curves for detailed data.
    *   Zoom in/out with the right mouse button or scroll wheel.
    *   Toggle curve visibility using the checkboxes at the bottom.

## 📦 Packaging

To build the executable yourself:

```bash
pyinstaller HITRAN_Simulator_v1.0.2.spec
```

## 📄 License

This project is open-source. Please refer to the LICENSE file for details.
Data is provided by [HITRAN](https://hitran.org/).


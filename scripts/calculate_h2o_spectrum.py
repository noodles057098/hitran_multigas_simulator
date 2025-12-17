from hapi import *
import numpy as np
import matplotlib.pyplot as plt

# ----------------------------------------------------------------------------------
# 用户输入参数配置区
# ----------------------------------------------------------------------------------
MOLECULE_NAME = 'H2O'
MOLECULE_ID = 1      # H2O
ISO_ID = 1           # 主同位素 H2(16O)

T_K = 296.0          # 温度 (Kelvin)
P_atm = 1.0          # 总压 (atm)
C_conc = 0.01        # 浓度 (体积分数, e.g., 1% = 0.01)
L_cm = 100.0         # 光程 (cm, 注意HAPI单位通常是cm)

# 波长范围 (um) -> 转换为波数 (cm-1)
v0_um = 1.35         # 起始波长 (um)
v1_um = 1.40         # 终止波长 (um)

# ----------------------------------------------------------------------------------
# 物理量转换
# ----------------------------------------------------------------------------------
# 波数 nu (cm-1) = 10000 / 波长 (um)
nu_min = 10000.0 / v1_um
nu_max = 10000.0 / v0_um

# 确保 min < max
if nu_min > nu_max:
    nu_min, nu_max = nu_max, nu_min

print(f"计算范围: {v0_um}-{v1_um} um -> {nu_min:.2f}-{nu_max:.2f} cm-1")

# ----------------------------------------------------------------------------------
# HAPI 计算流程
# ----------------------------------------------------------------------------------
db_name = 'hitran_database'
db_begin(db_name)

# 定义表名
table_name = f"tbl_{MOLECULE_ID}_{ISO_ID}"

# 检查数据是否已存在，如果不存在则需要下载
# 这里假设用户之前已经运行过下载脚本，或者我们只fetch此范围
# 为了保险，先检查本地是否有数据覆盖此范围，如果没有则fetch
# HAPI 的 fetch 会自动处理去重或追加，这里简单起见直接 fetch 该范围
print(f"正在获取 {MOLECULE_NAME} 数据 (范围 {nu_min:.1f}-{nu_max:.1f} cm-1)...")
try:
    fetch(table_name, MOLECULE_ID, ISO_ID, nu_min, nu_max)
except Exception as e:
    print(f"Fetch warnings/errors (可能是数据已存在): {e}")

# 计算吸收系数 (Absorption Coefficient)
# HAPI 函数: absorptionCoefficient_Voigt
# 参数:
#   SourceTables: 表名
#   WavenumberStep: 计算步长 (cm-1)
#   HITRAN_units: True (输出单位 cm-1 / (molecule * cm-2)), False (cm-1 / atm) ??
#   实际上 HAPI 的 absorptionCoefficient_Voigt 返回的是吸收系数 k(nu) [cm-1] 
#   如果是默认 Environment (p=1atm, T=296K), 并且 Diluent={'air':1.0}
#   我们需要指定 T, p, 以及 Self/Air 比例

print("正在计算 Voigt 线型吸收系数...")

# 计算步长
step = 0.01 # cm-1

# HAPI 计算吸收系数
# 注意：absorptionCoefficient_Voigt 计算的是 "Cross Section" 还是 "Absorption Coefficient" ?
# 文档说明: calculates absorption coefficient in cm-1
# 参数 Environment:
#   T: 温度 K
#   p: 压力 atm
#   VolMixingRatio: 摩尔分数/浓度 (例如 0.01) -> 这会影响 Self-Broadening 的权重
#       Part = VolMixingRatio * p
#       对于 HAPI，通常指定 Diluent={'self': C_conc, 'air': 1.0 - C_conc}

nu, coef = absorptionCoefficient_Voigt(
    SourceTables=table_name,
    WavenumberRange=[nu_min, nu_max],
    WavenumberStep=step,
    Environment={'T': T_K, 'p': P_atm},
    Diluent={'self': C_conc, 'air': 1.0 - C_conc},
    HITRAN_units=False # False返回 cm-1 (每cm路径的衰减), True返回 cm2/molecule ?
    # HAPI 文档有些版本差异，通常 HITRAN_units=False 时返回的是 absorption coefficient in cm-1
)

# 计算吸光度 Absorbance
# 根据 Beer-Lambert 定律: I = I0 * exp(-k * L)
# Absorbance A = -ln(I/I0) = k * L
# 或者 A_log10 = -log10(I/I0) = k * L / ln(10)
# 通常光谱学中的 "Absorbance" 指的是光密度 (Optical Density) 还是自然对数下的光程衰减?
# 物理各界定义不同。
# 化学常用 A = -log10(T)
# 物理常用 Optical Depth (tau) = k * L (base e)
# 用户要求 "吸光度曲线"，通常指 A = -log10(I/I0) 或者 A = k*L (base e)
# 为了明确，我们计算 Base e 的 Optical Depth (tau) 和 Base 10 的 Absorbance

tau = coef * L_cm
absorbance = tau / np.log(10)

# ----------------------------------------------------------------------------------
# 绘图
# ----------------------------------------------------------------------------------
print("正在绘图...")

# 将 x 轴转换回波长 um
wavelength_um = 10000.0 / nu

plt.figure(figsize=(10, 6))
plt.plot(wavelength_um, absorbance, label=f'H2O (T={T_K}K, P={P_atm}atm, C={C_conc}, L={L_cm}cm)')
plt.xlabel('Wavelength (um)')
plt.ylabel('Absorbance (Base 10)')
plt.title(f'Absorbance Spectrum of H2O ({v0_um}-{v1_um} um)')
plt.grid(True)
plt.legend()
plt.tight_layout()

output_img = 'h2o_absorbance_spectrum.png'
plt.savefig(output_img)
print(f"图表已保存至: {output_img}")
# plt.show() # 在无头环境中不显示








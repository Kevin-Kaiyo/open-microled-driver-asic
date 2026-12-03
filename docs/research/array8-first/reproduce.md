# 怎样复核和重跑 8×8 实验

用报告中的数值做技术决策，可以先核对紧凑结果，再选一条路线恢复原始网表、波形和日志。阶段代码固定在 `array8-first-20261203` 标签。全部路径相对仓库根目录。[阶段版本及原始数据](https://github.com/Kevin-Kaiyo/open-microled-driver-asic/releases/tag/array8-first-20261203)

## 在新电脑恢复原始证据

在新的工作目录执行以下命令，下载、逐卷核对 SHA-256、打开归档并校验每个成员。遇到已经存在但内容不同的文件时，恢复工具会指出冲突并停下。单独复核某一路时，`verify` 和 `restore` 都可加 `--group display`、`layout`、`microled` 或 `vcsel`。

```sh
git clone --branch array8-first-20261203 https://github.com/Kevin-Kaiyo/open-microled-driver-asic.git
cd open-microled-driver-asic
mkdir -p ../array8-release
gh release download array8-first-20261203 --repo Kevin-Kaiyo/open-microled-driver-asic \
  --dir ../array8-release --pattern '*.tar.gz' --pattern 'raw-manifest.json' --skip-existing
cmp evidence/array8-first/raw-manifest.json ../array8-release/raw-manifest.json
python3.12 scripts/backup/release_bundle.py verify \
  --manifest evidence/array8-first/raw-manifest.json --asset-dir ../array8-release
python3.12 scripts/backup/release_bundle.py restore \
  --manifest evidence/array8-first/raw-manifest.json --asset-dir ../array8-release --root .
```

波形、网表、正式求解日志和编号测试在 `build/array8-*`。显示早期用于定位参考支路未激活和回流节点接错的两个诊断目录也随归档保留，正式结果只取显示的两个原始索引。早期分析草稿、Python 缓存、编译出的 RTL 仿真程序和报告的临时预览可重新生成。金属 GDS 在 Git 的 `layout/array8_first/` 下。[多像素显示证据](../../../evidence/array8-display/raw-index.json) · [显示与金属耦合证据](../../../evidence/array8-display/gds-raw-index.json)

## 重跑前恢复冻结输入

| 路线 | 上一阶段输入及用途 |
|---|---|
| 显示 | `reference-v2-20261024` 的单像素参考与监视宏、PDK include、直流对照。[显示上游恢复](../pwm-reference-startup-20261024/reproduce.md) |
| MicroLED 通信和金属直流 | `driver-ab-20261118` 的 `b_final/unit6-r260-n4ff36` 含冻结参考、保护与数据帧。`b-final-grid/unit6-n4ff36` 含角点网表。旧阶段部分大卷分段传输，按该阶段的清单逐段校验和拼回。确保父输入最终在本工作区的同名 `build/` 相对路径下。[A/B 数据恢复](../driver-ab-20261118/reproduce.md) |
| VCSEL 通信 | `driver-pvt-20261117` 的 `vcsel/cmd-r330`，含典型及慢热的原生完整帧、独立种子和两个码电平的直流测试。[VCSEL 上游恢复](../driver-pvt-20261117/reproduce.html) |
| 金属版图 | 按锁定版本安装完整 GF180MCU-D PDK 及 Magic、KLayout 环境。模拟 primitive 子集可核对其独立的模型锁文件。[物理环境](../../layout/README.md) · [完整 PDK 版本](../../../layout/pdk-lock.json) · [模拟模型子集](../../../analog/models/pdk-lock.json) |

恢复上游数据后执行 `python3.12 scripts/array8_first/archive.py restore-links`，在当前机器重建指向父模型的相对链接。新阶段数据卷只保存本轮新生成的文件。部分保存的历史网表内含生成机的绝对 include 路径，新工作区应运行生成器写入本地路径。要重新求解并与归档比较，可在另一个 Git 工作区仅恢复上游输入、保留空的本阶段输出目录。归档比对检查原始字节。重跑比较工作点、电荷、位计数和余量，求解时间戳等元数据会改变文件哈希。

## 复核运行顺序

环境使用 Python 3.12、NumPy 2、Matplotlib、KLayout Python API、Icarus Verilog、ngspice 47/KLU 及完整 PDK 自带 Magic 规则。下面的 Python 指向含这些依赖的工程环境。先画金属结构，再把 GDS 读回的电阻网分别接到三个实际电路。高速动态试验另有各自的供电和接收条件。

```sh
py=build/layout/venv/bin/python
"$py" scripts/array8_layout/run.py
"$py" scripts/array8_layout/coupled_b.py
"$py" scripts/array8_layout/corner_grid.py
"$py" scripts/array8_layout/verify.py
"$py" scripts/array8_display/run.py
"$py" scripts/array8_display/gds_rail.py
"$py" scripts/array8_display/audit.py
"$py" scripts/array8_display/plot.py
"$py" scripts/array8_vcsel/dc.py
"$py" scripts/array8_vcsel/dc_gds.py
"$py" scripts/array8_vcsel/run.py
"$py" scripts/array8_vcsel/verify.py
```

MicroLED 高速瞬态分正常显式阵列、同相等效、慢热故障与恢复三组。先运行求解器，再运行评分、敏感性、作图与验证脚本。参数和顺序见专项说明。源端供能与光耦合重放的范围均可追溯到实验脚本。[MicroLED 完整命令及计分口径](../../../scripts/array8_microled/README.md) · [显示方法](display-method.md) · [VCSEL 方法](vcsel.md)

报告由本目录的 Markdown 和本阶段图表生成。安装 Python-Markdown 后运行 `python3.12 scripts/array8_first/report.py`。安装 Playwright、PyMuPDF 和 Pillow 后，运行 `python3.12 scripts/array8_first/pdf.py --browser /path/to/chrome`，检查 1280 px 与 390 px 页面并生成打印版与逐页预览。

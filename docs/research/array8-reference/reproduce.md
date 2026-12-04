# 恢复原始数据与重跑 8×8 参考误差试验

本阶段数据分为四组。budget 包含静态误差、电阻和联合端点，noise 包含交流与带限噪声，start 包含上电前导、首帧与直流分母，control 包含电荷校准和 RTL 时序回放。单个 ngspice 台架保存实际求解网表、日志、压缩时间序列和相应的提取模型哈希。

## 在新目录恢复

```sh
git clone --branch array8-reference-20261204 https://github.com/Kevin-Kaiyo/open-microled-driver-asic.git
cd open-microled-driver-asic
mkdir -p ../ref-raw
gh release download array8-reference-20261204 --repo Kevin-Kaiyo/open-microled-driver-asic \
  --dir ../ref-raw --pattern '*.tar.gz' --pattern raw-manifest.json --skip-existing
cmp evidence/array8-reference/raw-manifest.json ../ref-raw/raw-manifest.json
python3.12 scripts/backup/release_bundle.py verify --manifest evidence/array8-reference/raw-manifest.json --asset-dir ../ref-raw
python3.12 scripts/backup/release_bundle.py restore --manifest evidence/array8-reference/raw-manifest.json --asset-dir ../ref-raw --root .
```

恢复路径为 `build/array8-ref-budget`、`build/array8-ref-noise`、`build/array8-ref-start`、`build/array8-ref-control`。清单逐一记录 SHA-256。在 main 分支同名 evidence 目录查阅发布后的下载和恢复回执。[本阶段原始数据](https://github.com/Kevin-Kaiyo/open-microled-driver-asic/releases/tag/array8-reference-20261204)

## 科学输入

按上一轮说明恢复 2026-12-04 的 corners 标签里 pvt 和 joint 两组，再按其上游恢复 R3 完整 RC 网表、64 通道时序与原板端参考源输入。重新综合还需要锁定的 GF180MCU-D 7 轨标准单元 Liberty。R3 关键网表 SHA-256 为 `8245655dff61db72b4c8845a8c887821947576feb3b29975088c6ccbbe97d28e`。模拟使用 ngspice 47/KLU，数字回放用 Icarus Verilog，综合用 Yosys。原始波形计算依赖 Python 3.12、NumPy 2.x，图表另用 Matplotlib。[上游阶段恢复步骤](../array8-corners/reproduce.md)

恢复全部数据后可以直接核算。要在新机器从头求解，使用单独检出的仓库，仅恢复上游组，不导入本阶段的 build 原始数据。先将此新检出内 Git 自带的四组 `evidence/array8-ref-*` 目录移至该检出外的对照目录，保存作为数值基准。各程序会在缺少运行结果时启动求解器。

## 逐项复核

- 按[误差预算试验](budget.md)和[噪声试验](noise.md)中的命令复查全亮电流、同组参考及完整帧内的每颗电荷。
- 按[冷启动记录](startup.md)先取得未点亮时的监视波形，再重现其实际放行时刻和完整首帧。
- 运行 `python3.12 scripts/array8_ref_control/trim.py` 复算宽公差下的参考校码，再运行 `python3.12 scripts/array8_ref_control/trim.py --audit` 从归档波形重算电荷。运行 `python3.12 scripts/array8_ref_control/gate.py --native`，把各场景的实际比较器判决逐拍送入 RTL，核对就绪时刻与所有像素的输出。
- 运行 `python3.12 scripts/array8_ref_control/code_budget.py`，可用上一阶段的两点斜率复算固定参考码的筛选。运行 `python3.12 scripts/array8_ref_control/spectrum.py` 分别以两种频率采样密度复核像素导通工作点的小信号噪声积分。[ngspice 47 官方手册入口](https://ngspice.sourceforge.io/docs.html)
- 运行 `python3.12 scripts/array8_ref_control/sense.py` 重跑直接观察 SENSE 的对照。随后执行 `python3.12 scripts/array8_ref_control/sense.py --audit`，校验原始文件哈希、逐拍判决和两帧各 64 路电荷。数据就绪后运行 `python3.12 scripts/array8_ref_control/report.py` 重建校准图与控制章节。
- 运行 `python3.12 scripts/array8_ref_control/mixed.py` 并行求解 FS、−40 °C、高压、码 1985 的第二帧和独立直流；使用 `--audit` 从恢复的波形复核 64 颗、同组直流与上一阶段 FS 对照。
- 网页使用 `uv run --no-project --with Markdown==3.8.2 python scripts/array8_first/report.py --stage array8-reference` 从 Markdown 构建。安装 Playwright、PyMuPDF 与 Pillow 后运行 `python scripts/array8_first/pdf.py --stage array8-reference --browser /path/to/chrome`，可检查桌面与窄屏插图并重建 PDF。

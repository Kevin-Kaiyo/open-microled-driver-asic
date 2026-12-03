# 恢复与复核这轮 8×8 验证

在仓库根目录运行。源代码、版图 GDS、独立原理网表、紧凑结果、图表和报告在 Git 中。原始提取文件、DRC/LVS 日志、求解网表与波形另行分卷存放。[本阶段 GitHub Release](https://github.com/Kevin-Kaiyo/open-microled-driver-asic/releases/tag/array8-active-20261204)

## 取回证据

```sh
git clone --branch array8-active-20261204 https://github.com/Kevin-Kaiyo/open-microled-driver-asic.git
cd open-microled-driver-asic
mkdir -p ../array8-active-data
gh release download array8-active-20261204 --repo Kevin-Kaiyo/open-microled-driver-asic \
  --dir ../array8-active-data --pattern '*.tar.gz' --pattern raw-manifest.json --skip-existing
cmp ../array8-active-data/raw-manifest.json evidence/array8-active/raw-manifest.json
python3.12 scripts/backup/release_bundle.py verify \
  --manifest evidence/array8-active/raw-manifest.json --asset-dir ../array8-active-data
python3.12 scripts/backup/release_bundle.py restore --root . \
  --manifest evidence/array8-active/raw-manifest.json --asset-dir ../array8-active-data
```

可加 `--group layout`、`--group display`、`--group optics` 或 `--group vcsel` 仅提取相应部分。检查归档后可直接阅读冻结波形。建议在另一份空工作区重跑，以保留首次实验及失败对照。日志存在运行时路径，重跑前先用生成器写入新机器的网表。

## 恢复上游实验和工具

- 恢复上一阶段 `array8-first-20261203`，保留 `build/array8-display/rtl-slots.csv`、`build/array8-microled` 中 64 路典型不同数据与慢热同相故障帧，以及 VCSEL 的原生完整帧和台架文件。上一阶段复现页列明所需的 `reference-v2-20261024`、`driver-ab-20261118`、`driver-pvt-20261117` 各自输入。在本阶段 checkout 恢复上一阶段的组卷后，执行 `python3.12 scripts/array8_first/archive.py restore-links` 以重建指向父模型的相对链接。旧卷含 2026-11-18 大卷的分段恢复。[前一阶段完整路径和命令](../array8-first/reproduce.md)
- 按项目锁文件准备 GF180MCU-D 完整 PDK、Magic 和 Netgen。本地 KLayout Python 环境处理 GDS，独立规则检查沿用工程锁定的 LibreLane/Linux 容器与对应主规则文件。若 Lima 与宿主机的挂载路径不同，在本机的 `build/physical-flow/storage-mount.json` 将 `host_root` 和 `guest_root` 分别设为仓库在两端的真实绝对路径；同路径可省略此映射。复用的 39 管参考宏 GDS 已在 `evidence/layout-v3/r5/`。仿真使用支持 KLU 的 ngspice 47，科学脚本使用 Python 3.12、NumPy、Matplotlib 及所列工具。完整 PDK 和容器按上游安装方式另行获取。[环境与锁地址](../../layout/README.md) · [物理 PDK 锁](../../../layout/pdk-lock.json)
- 从作者开放数据集下载 `source_data.zip` 保存为 `build/led-fit/lin2026-source-data.zip`。光学脚本先验 SHA-256，再打开指定工作表。本文图表只使用单独开放的数值，不随本阶段归档再分发论文图片。[Zenodo 版本 1.0](https://zenodo.org/records/20034288) · [文件校验值](../../../analog/models/measured-led/source-lock.json)

## 按工序重跑

有源版图先生成 GDS 与独立原理网表，再从 GDS 回读执行 Magic DRC/提取、Netgen LVS、KLayout 主规则、RC 汇总和连通性检查。显示仿真沿用相同晶体管模型、真实端子、10 ns 边沿与第二帧积分，分别运行理想新布线、电容与完整 RC 三项。按版图脚本说明依次运行三份 GDS，阵列模型需同时引用 `typical` 与 `res_typical`。核对本机的温度、步长、单位、引脚顺序以及对照失败是否被识别。原始证据按哈希核验，重跑时另比对电气结果。[版图与物理检查](display-layout.md) · [GDS 生成与双 DRC 命令](../../../scripts/array8_active_layout/README.md) · [逐像素电荷](display-charge.md) · [电荷与地址复核命令](../../../scripts/array8_active_display/README.md) · [脉宽细分对照](display-trim.md)

光学部分从实际 B 发端电流波形重新计算本路与邻路接收信号，然后复核 64 路旧离散扫描与本轮逐码元限制。运行 `analyze.py` 和 `figures.py` 会读取较大的冻结原始波形，执行前需要恢复上一阶段输入。

```sh
py=build/layout/venv/bin/python
"$py" scripts/array8_active_optics/analyze.py
"$py" scripts/array8_active_optics/verify.py
"$py" scripts/array8_active_optics/figures.py
```

VCSEL 专项说明给出局部参考、GDS 馈电、电阻串 DAC、受控休眠、唤醒后发帧及码型重放的脚本和证据。判断恢复时要复核同一阈值和采样相位的载荷成绩，同时看唤醒边沿对保持传输的邻道造成的电流扰动。[VCSEL 电路与验证](vcsel.md)

打印版来自与网页版相同的中文 Markdown。HTML 再生成使用 `python3.12 scripts/array8_first/report.py --stage array8-active`，PDF 使用 `python3.12 scripts/array8_first/pdf.py --stage array8-active --browser /path/to/chrome`。后者需要 Playwright、PyMuPDF 和 Pillow，检查宽屏和手机视口并输出逐页渲染图。交付后的校验回执可在仓库 main 的 `evidence/array8-active/` 查看。

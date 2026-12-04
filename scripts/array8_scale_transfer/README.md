# 复核 8×8 同时开启数量与半行错相

原有源阵列阶段的 GF180 R3 完整 RC 网表、冻结 PDK 模型、共用同一供电和 LED 支路电流探头的 18 图案恒定台架、完整一帧结果及原 RTL 12 帧时隙表是本实验的输入。先恢复前一阶段数据和上游输入，并安装工程记录的 ngspice 47（KLU）、Icarus Verilog、Yosys、Python 3.12、NumPy、Matplotlib 及 GF180MCU-D 标准单元 Liberty。[前一阶段恢复说明](../../docs/research/array8-active/reproduce.md)

下列命令从仓库根目录运行。每个 ngspice 工况写到自己的目录；同一个工况中只有网表和原始模拟输出哈希完全匹配才会复用。供回流计算使用锁定的原生 GF180 金属电阻典型参数和已有的整阵列 R3 波形。

```sh
py=build/layout/venv/bin/python
"$py" scripts/array8_scale_transfer/run.py --step-ns 100
"$py" scripts/array8_scale_transfer/run.py --step-ns 50
"$py" scripts/array8_scale_transfer/banks.py dc
"$py" scripts/array8_scale_transfer/banks.py coarse
"$py" scripts/array8_scale_transfer/banks.py fine
"$py" scripts/array8_scale_transfer/bias.py control
"$py" scripts/array8_scale_transfer/bias.py hold
"$py" scripts/array8_scale_transfer/bias.py analyze
"$py" scripts/array8_scale_transfer/rtl.py
"$py" scripts/array8_scale_transfer/rails.py
"$py" scripts/array8_scale_transfer/analyze.py
"$py" scripts/array8_scale_transfer/figures.py
```

`rtl.py` 用此前 12 帧原始 RTL 输出作字节级对照，并逐颗核查两份完整帧台架的 128 个半行驱动时刻均与 16 相 RTL 的最低码一致。触发器数、映射面积及库 SHA-256 保存在 `evidence/array8-scale/rtl.json`。DC 分析使用 27 °C 的 PDK `res_typical`，原生 MOS 驱动温度同为 27 °C。

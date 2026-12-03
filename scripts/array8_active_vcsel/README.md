# 850 nm VCSEL 的 8×8 电气和接收验证

在仓库根目录运行命令。先按[上一阶段](../../docs/research/array8-first/reproduce.md)恢复冻结的 8×8 金属 GDS、前一阶段输入与 2026-11-17 的 VCSEL 供电、波形、刺激序列和模型。上游目录为 `build/driver-pvt-20261117/vcsel/cmd-r330/` 和 `build/driver-pvt-20261117/vcsel/_inputs/`。无需复制工艺模型。Python 需 NumPy、Matplotlib 和 KLayout Python API。

本阶段使用 ngspice 47/KLU。深睡恢复实验额外调用同版 ngspice 的公共共享库及同步步长回调，编译需 C 编译器、pkg-config、ngspice 开发头文件和 libngspice。macOS 可分别安装 ngspice 与 libngspice，头文件位置由 `pkg-config --cflags --libs ngspice` 给出。可用 `SPICE_SCRIPTS` 指向匹配 ngspice 的 `share/ngspice/scripts/`。源码在 `step_control.c`。回调在第一个数据位出现时允许的最大步长与单通道基线一致。独立比较同一 1.049 µs 保护间隔下全程细步长 CLI 和回调求解。电源、波形和端口在本阶段原目录留存。

```sh
py=build/layout/venv/bin/python
"$py" scripts/array8_active_vcsel/circuit.py
"$py" scripts/array8_active_vcsel/threshold.py
"$py" scripts/array8_active_vcsel/sleep.py
"$py" scripts/array8_active_vcsel/readiness.py
"$py" scripts/array8_active_vcsel/frame.py
"$py" scripts/array8_active_vcsel/recovered.py
"$py" scripts/array8_active_vcsel/guard_energy.py
"$py" scripts/array8_active_vcsel/joint_rx.py
"$py" scripts/array8_active_vcsel/phase_dac.py
```

64 套接有源器件的 GDS 供电/回流瞬态中，正式比较统一使用 5 ns 边沿、每控制端 150 Ω / 0.25 pF 的假设布线、Gear2 和相同求解容差。不同附加触点数量沿用同一四主干 GDS 的原端口。触点电阻设 0.2 Ω。间距参数 `2` 表示 16 对，`1` 表示每像素一对，`-1` 表示仅给中心持续发射的一路加一对。局部补偿试验只修改 3/4 mA 两路电流环的补偿电容。

```sh
"$py" scripts/array8_active_vcsel/tile_wake.py --integration gear --distributed
"$py" scripts/array8_active_vcsel/tile_wake.py --integration gear --distributed --skew-ns 80
"$py" scripts/array8_active_vcsel/tile_wake.py --integration gear --distributed --skew-ns 80 --tile-contact 2
"$py" scripts/array8_active_vcsel/tile_wake.py --integration gear --distributed --skew-ns 80 --tile-contact -1
"$py" scripts/array8_active_vcsel/tile_wake.py --integration gear --distributed --skew-ns 80 --tile-contact 1
"$py" scripts/array8_active_vcsel/tile_wake.py --integration gear --distributed --skew-ns 80 --servo-cc-pf 1.5
"$py" scripts/array8_active_vcsel/tile_wake.py --integration gear --distributed --skew-ns 80 --tile-contact 1 --step-ns 1
"$py" scripts/array8_active_vcsel/figures.py
"$py" scripts/array8_active_vcsel/report.py
"$py" scripts/array8_active_vcsel/verify.py
```

初次诊断中用理想、1 ns 开关沿驱动 63 路控制负载，默认梯形积分及 Gear2 均出现时间步崩溃。失败网表、求解日志和部分结果保留供诊断。正式物理控制案例把驱动与门间的有限连线阻抗/容性和控制边沿纳入仿真，使用单独的目录和明确的求解条件。用于排队和探索不同时步算法的运行日志可独立识别，定量证据取 `evidence/array8-active-vcsel/` 已核验的病例及其指向的原始压缩波形。

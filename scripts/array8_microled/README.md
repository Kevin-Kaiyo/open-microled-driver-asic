# 8×8 MicroLED B 通信实验

本目录使用 2026-11-18 冻结的 GF180MCU 单通道 B 电路。完整电路使用 46 只 MOS 和 20 µm 黄光 MicroLED 负载。假设结电容 200 fF、封装 1 Ω 与 0.5 nH、光学一阶时间常数 200 ps、接收一阶带宽 1 GHz。固定判决门槛为 62.5 µAeq。门槛距离至少 7.5 µAeq、单侧时间余量至少 0.37 UI 才通过。两个速率的时间门槛分别为 200 和 100 ps。

## 运行

先按[单通道恢复说明](../../docs/research/driver-ab-20261118/reproduce.md)恢复已核验的单通道输入和波形。所需父目录为 `build/driver-ab-20261118/b_final/unit6-r260-n4ff36/`，含 `inputs`、`tt-normal1-s40`、`ss_hot_low-full-s40` 和 `ss_hot_low-full-s80`。脚本通过相对符号链接引用原位的 PDK 和网表。本项目的 Python 3.12 环境使用 NumPy、Matplotlib 和 ngspice 47。从仓库根目录运行下列电路求解。

```sh
python3.12 scripts/array8_microled/bench.py --jobs 3
python3.12 scripts/array8_microled/explicit.py --jobs 3
python3.12 scripts/array8_microled/slow_array.py
python3.12 scripts/array8_microled/slow_array.py --lanes-per-bank 16
```

求解后运行阵列评分、两项灵敏度扫描、出图与独立核验。

```sh
python3.12 scripts/array8_microled/analyze.py
python3.12 scripts/array8_microled/ss_optics.py
python3.12 scripts/array8_microled/bandwidth.py
python3.12 scripts/array8_microled/figures.py
python3.12 scripts/array8_microled/schematic.py
python3.12 scripts/array8_microled/verify.py
```

## 试验分工

- **显式阵列。** `explicit.py` 从冻结网表生成局部子电路，实例化 1、4、16、64 个完整发送器。64 路共 2,944 个 MOS 实例，各自保留参考源、输入缓冲、关断保护、封装及 LED。每条活动通道都有独立的外部数据源和 100 Ω 源阻抗。64 通道共享 VIN、VDD、VREF 与 VLED 供电网络的上游阻抗，地节点理想。数据源逐个检查。中心通道固定在零基坐标 (3,3)，其余独立码用各自种子生成。未激活单元按电源完全断开、无光输出计算，真实待机功耗需另验。
- **同相数据。** 完全相同的通道连接到同一个供电节点且同步翻转时，在单支路中把共享电阻和电感乘以活动数 N，共享电容除以 N，可得到各通道相同的供电波形，再把代表支路电流乘以 N 恢复阵列总电流。脚本只改变共用供电网络，逐通道 LED/封装、输入、参考和保护保持原值。用显式 1 路与 4 路作数值对照。这个等效条件要求电路一致、温度一致、相邻布线寄生可以忽略。
- **时间窗。** 显式阵列正常传输仿真运行 128 个线路位，同相等效运行 448 位，两者均用第 32 至 119 位做相同 88 位扫描。时钟相位从单路训练段选定，同一速率的所有并发工况均固定。短窗码位取自父试验码流的前导/训练区，不能给出有效载荷 BER。净速率与线路速率之间沿用 4096/4736 的载荷比例。另有新 3.2 Gb/s 典型单路完整帧和 1.6 Gb/s 慢热低压 64 路同相双帧。慢热双帧比较单一供电组与四个各管 16 路的独立供电组，后者配置四倍的上游供电及去耦资源。后者在第二个完整帧验证 4,096 载荷位，复用本次故障前训练相位。
- **光耦合。** 对各通道实际 LED 导电电流施加冻结光学和接收响应，得到各自直接通道贡献。令直接通道响应为 1，来自上下左右每个活动邻居的接收分量按同一系数加到本路，固定接收阈值。设计未知的绝对光耦合效率、对角/远邻、非均匀对准、接收噪声和检测器能耗没有在本阶段标定。模型保留相邻通道的直流背景光，训练后保持原阈值与相位。灵敏度结果依赖这些条件。
- **能耗。** 七类源端口能量按正向、回馈和净供能分开。显式阵列先逐源分别积分，然后求和。完整帧用实际 4,096 个尝试载荷位作分母，128 位窗口用 N × 128 × 4096/4736 作等效分母。单路完整帧中的失败点和短窗结果均不能给出可靠交付每位所需能量。供电储能在短窗可能有明显变化。窄时间窗的电源测量另外重建两只共用 100 nF 电容的端点储能。慢热完整帧直接保存这两只电容的端电压。封装以集总元件表示，晶片空间布线、热反馈和实际 RX 供电需分别建立。

原始二进制波形、码流、网表、日志与每次求解的源哈希在 `build/array8-microled/`。紧凑评分与独立复核在 [evidence/array8-microled](../../evidence/array8-microled)。ngspice 二进制头含运行日期，重新执行后原始字节身份会变化。当前批次以对应 run.json 验证波形完整性。

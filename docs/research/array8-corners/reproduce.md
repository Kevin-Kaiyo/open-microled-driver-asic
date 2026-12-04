# 如何恢复并复核本轮显示试验

本阶段沿用 2026-12-04 上一轮的第三版有源模拟宏。新的输出包括每个电路的激励网表、ngspice 日志、多通道原生波形与计算结果。相同的原始数据可从标签 `array8-corners-20261204` 恢复。[阶段发布](https://github.com/Kevin-Kaiyo/open-microled-driver-asic/releases/tag/array8-corners-20261204)

## 恢复原始证据

在新的空目录执行。下载文件和逐成员清单均有 SHA-256 校验。重跑建议另用一个工作区，保留原始记录以便数值比较。

```sh
git clone --branch array8-corners-20261204 https://github.com/Kevin-Kaiyo/open-microled-driver-asic.git
cd open-microled-driver-asic
mkdir -p ../array8-corners-data
gh release download array8-corners-20261204 --repo Kevin-Kaiyo/open-microled-driver-asic \
  --dir ../array8-corners-data --pattern '*.tar.gz' --pattern raw-manifest.json --skip-existing
cmp evidence/array8-corners/raw-manifest.json ../array8-corners-data/raw-manifest.json
python3.12 scripts/backup/release_bundle.py verify --manifest evidence/array8-corners/raw-manifest.json \
  --asset-dir ../array8-corners-data
python3.12 scripts/backup/release_bundle.py restore --manifest evidence/array8-corners/raw-manifest.json \
  --asset-dir ../array8-corners-data --root .
```

原始文件在 `build/array8-pvt`、`build/array8-mismatch`、`build/array8-scale`、`build/array8-joint` 四个目录。可用 `--group pvt`、`--group mismatch`、`--group scale` 或 `--group joint` 分组核验或恢复。上游模拟器、完整工艺库和电子设计工具按原版本安装。

## 重建冻结输入

1. 参考[上一阶段恢复说明](../array8-active/reproduce.md)，恢复 `array8-active-20261204` 的 `layout` 和 `display` 组。其中 `build/array8-active-layout/r3/sim/array8_active_rc.spice` 是本次仿真共用的 R3 完整 RC 网表，SHA-256 为 `8245655dff61db72b4c8845a8c887821947576feb3b29975088c6ccbbe97d28e`。原理网表与 GDS 保存在 Git 的 `layout/array8_active/r3`。
2. 按[首轮 8×8 输入清单](../array8-first/reproduce.md)恢复 `array8-first-20261203` 的 `display` 组及 `reference-v2-20261024` 的上游参考台架，保留 `build/array8-display/rtl-slots.csv` 与 `build/pwm-reference-v2/20261024` 原有相对路径。全局开关关闭、本地失配开关启闭及随机种子写在网表中。确定性电阻库为 `res_typical`。原始日志有生成机器时间，重新求解的日志哈希可变化，电路结果另按数值核验。
3. 科学脚本采用 Python 3.12、NumPy、Matplotlib、ngspice 47/KLU。数字回归与综合需要 Icarus、Yosys、同版本 GF180 标准单元库。要复现半行时序，请在 RTL 实例上同时配置 `ROW_STAGGER=1` 与 `SPLIT_ROW=1`，对应的可执行测试为 `scripts/array8_scale_transfer/rtl.py`。各专项给出条件、对应命令与记录。[工艺温压](pvt.md) · [随机失配](mismatch.md) · [并发负载与数字逻辑](scale.md) · [联合工况](joint.md)

## 复跑联合温压与失配案例

在对应的 Python 环境中运行下列命令。下文的 `python` 指向装有 NumPy 2.x 的解释器，最后的出图另需要 Matplotlib。一个实验工作目录只同时交给一个求解进程。所有像素的电流为独立支路数据，计算会检查时间轴、实际完成时刻、直流末段漂移、原始波形哈希与抽样身份。

```sh
# 独立重跑时启用。核验已下载的原始数据时跳过本行
export ARRAY8_JOINT_RERUN_ROOT="$(mktemp -d)"
python scripts/array8_joint/run.py --corners hot cold --seeds 7102 7111 8111 --groups 8 4 --jobs 2
python scripts/array8_joint/run.py --corners coldLEDlow hotLEDhigh --seeds 8111 --groups 4
python scripts/array8_joint/run.py --corners hot cold --seeds 8111 --groups 4 --modes frame dc --step 200
for corner in hot cold; do
  for seed in 7102 7111 8111; do
    python scripts/array8_joint/calibration.py "$corner" "$seed" screen
  done
  python scripts/array8_joint/calibration.py "$corner" 8111 frame --step 200
  python scripts/array8_joint/calibration.py "$corner" 8111 dc --step 200
done
python scripts/array8_joint/calibration.py cold 8111 screen --apply-to coldLEDlow
python scripts/array8_joint/calibration.py hot 8111 screen --apply-to hotLEDhigh
python scripts/array8_joint/meter.py --quad build/array8-scale/banks-50ns/trace.txt.gz
python scripts/array8_joint/analyze.py --plot
python scripts/array8_joint/report.py
```

已用新建空输出目录实际重跑 SS/85 °C/低压、种子 7102、八颗同开筛查。同一台机器上的重新求解与原来 3,236 个时间点的压缩波形和器件抽样哈希一致。[独立重跑记录](../../../evidence/array8-joint/clean-rerun.json)

`screen` 用首末两行缩短失效定位时间，`frame` 积分完整第二帧，`dc` 提供同像素、同开通组合的长导通分母。还原原始数据后，只做核对可直接运行最后三个分析程序。对于不同主机上的模型路径或 ngspice 数值差异，保留旧记录在独立目录，并使用上方的环境变量将新计算的证据写到独立目录。要检查还原的冻结原件，先执行 `unset ARRAY8_JOINT_RERUN_ROOT`。

## 生成阅读版与复核备份

在仓库根目录、含 Python-Markdown 的环境运行 `python3.12 scripts/array8_first/report.py --stage array8-corners`。安装 Playwright、PyMuPDF、Pillow 后运行 `python3.12 scripts/array8_first/pdf.py --stage array8-corners --browser /path/to/chrome`。后者检查桌面和手机视口的全部插图，并输出可逐页检查的打印稿。

发布后，main 分支的 `evidence/array8-corners/delivery.json` 记录远端回读，`restore-check.json` 记录空目录中实际恢复的文件数及逐文件核验。复查打包规则见 `scripts/array8_active_report/archive.py --stage array8-corners`。

# 8×8 有源显示阵列电荷验收

从仓库根目录运行。先按本阶段物理说明生成初版和修订版 GDS、完整提取文件及 215 端口仿真模型。ngspice 读取上一轮冻结的原始 39 管参考源台架、二极管参数和典型角，Python 从有哈希记录的 RTL 时隙记录读出每个开通时隙。需要 Python 3.12、NumPy、Matplotlib、ngspice 47/KLU。[物理复现说明](../../docs/research/array8-active/display-layout.md)

以下命令在新的本阶段输出目录重建正式结果。四版阵列使用同一个 LED 模型、板级设定、PWM 载荷和第二帧积分窗口。有源阵列每个阳极分别通过零伏源接到光源。该支路测得的电流包括结电容。控制波形、原生电流和逐点电荷均在仓库相对路径内保存。

```sh
py=build/layout/venv/bin/python
sim=build/array8-active-layout
"$py" scripts/array8_active_display/run.py --variant ideal
"$py" scripts/array8_active_display/run.py --variant pex --name cap \
    --pex "$sim/sim/array8_active_c.spice" --resistor-model
"$py" scripts/array8_active_display/run.py --variant pex --resistor-model \
    --selected sync stagger stagger_fine
"$py" scripts/array8_active_display/run.py --variant pex --name dc-r1 --resistor-model \
    --selected full off row0 row1 row2 row3 row4 row5 row6 row7 col0 col1 col2 col3 col4 col5 col6 col7
"$py" scripts/array8_active_display/run.py --variant pex --name r3 \
    --pex "$sim/r3/sim/array8_active_rc.spice" --resistor-model --selected sync stagger stagger_fine
"$py" scripts/array8_active_display/steady_grid.py --name r3 --model "$sim/r3/sim/array8_active_rc.spice"
"$py" scripts/array8_active_display/compare.py
"$py" scripts/array8_active_display/audit.py
"$py" scripts/array8_active_display/figures.py --variant r3
"$py" scripts/array8_active_display/render.py
```

`run.py` 在每个试验内检查网表和数组模型的 SHA-256、求解退出状态、非有限数值及原生时间范围。二次运行可读取同一个已验证波形。同名试验如更改了物理输入，请另取 `--name`。R3 正式直流基线使用 `steady_grid.py` 的连续 18 个静态图案，并复查图案末段漂移。原始对照 `.op` 可能返回尚在变化的伪工作点，详见专项报告。

`compare.py` 读取上列源波形与每颗像素的固定图案电流，独立分段积分并生成 `qualified-pixels.json`。 `audit.py` 再检查数值范围、刺激边界和每个输出端接线。 `qualified-pixels.json` 是本阶段四种电路边界的最终对照表。截图和热图直接使用该表及原生压缩波形。[显示验收报告](../../docs/research/array8-active/display-charge.md)

求解器反例的逐点复核命令为 `"$py" scripts/array8_active_display/dc_diagnostics.py`。它读取发布资产中保留的早期工作点及独立 100 µs 恒定输入波形，并与针对修订版另取容差的三个直流结果交叉核对。相同条件的源网表和原始负对照均可从证据表所列目录取回。

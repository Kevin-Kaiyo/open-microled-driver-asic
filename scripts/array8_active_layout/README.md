# 复现有源显示 GDS 与 PEX

从仓库根目录执行，环境为已安装的公开 GF180MCU-D 全 PDK、锁定 Magic/Netgen 和含 KLayout Python API 的工程环境。独立 GF180-D KLayout DRC 使用物理流程既有的 Lima 实例及锁定容器。先按[物理环境说明](../../docs/layout/README.md)恢复必要工具和 PDK，另恢复 `build/physical-flow/linux-python` 的 docopt 依赖。构建只读取已入库的 R5 GDS、原理图和 GF180 原生 MOS PCell。参考和像素的外部 LED、补偿与供电见[前一阶段](../../docs/research/array8-first/display-method.md)。

在新工作区运行以下命令可分别复现三次修改。R2 是指定的失败对照，KLayout 必须在两个过孔规则上报告非零项。前三步完成后，`sim/array8_active_rc.spice` 是该版直接从最终 GDS 获得的全阵列模型。215 端口顺序由 `build_layout.EXPECTED` 定义。仿真台架应同时加载锁定器件文件的 `typical` 及 `res_typical` 节点库。

```sh
export LIMA_HOME="$PWD/build/physical-flow/lima"
limactl start asic
py=build/layout/venv/bin/python
for rev in r1 r2 r3
do
  export ARRAY8_LAYOUT_REV="$rev"
  "$py" scripts/array8_active_layout/build_layout.py
  "$py" scripts/array8_active_layout/extract.py
  "$py" scripts/array8_active_layout/assemble_rc.py
  "$py" scripts/array8_active_layout/klayout_drc.py
  "$py" scripts/array8_active_layout/check_rc.py
  "$py" scripts/array8_active_layout/audit_layout.py
done
"$py" scripts/array8_active_layout/figures.py
```

首版输出写入 `build/array8-active-layout`，后两版写入其 `r2`、`r3` 目录。每份 `flat/flat-lvs.spice`、`flat/flat-c.spice`、`resistance/flat-rc.spice`、`.ext`、`.res.ext`、`sim/` 均对应本版 GDS，原始导出和应用于仿真的电容处理都有独立存档。GDS 写出关闭日期字段以便复核。重新执行 Magic、Netgen 或 KLayout 时，日志中的当前时间可能改变文件哈希。[有源版图研究报告](../../docs/research/array8-active/display-layout.md)

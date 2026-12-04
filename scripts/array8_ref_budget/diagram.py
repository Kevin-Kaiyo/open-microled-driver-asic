"""Draw the DAC/servo connection as used by the frozen reference netlist."""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import Circle, Polygon, Rectangle
from run import DOC


def font():
    names = {a.name for a in font_manager.fontManager.ttflist}
    family = next(
        s
        for s in ("PingFang SC", "Hiragino Sans GB", "Noto Sans CJK SC", "DejaVu Sans")
        if s in names
    )
    plt.rcParams.update(
        {
            "font.family": [family, "DejaVu Sans"],
            "axes.unicode_minus": False,
            "font.size": 10,
        }
    )


def draw():
    font()
    fig, ax = plt.subplots(figsize=(12, 5.9), layout="constrained")
    ink = "#224454"
    accent = "#087870"
    warm = "#97613b"
    ax.set(xlim=(-0.2, 14.5), ylim=(0, 7.5), aspect="equal")
    ax.axis("off")

    def wire(*pts, col=ink):
        x, y = zip(*pts)
        ax.plot(x, y, color=col, lw=1.55, solid_capstyle="round")

    def dot(x, y):
        ax.add_patch(Circle((x, y), 0.052, color=ink))

    def text(x, y, s, **kw):
        ax.text(x, y, s, va=kw.pop("va", "center"), color=kw.pop("color", ink), **kw)

    def ground(x, y):
        wire((x, y), (x, y - 0.16))
        wire((x - 0.23, y - 0.16), (x + 0.23, y - 0.16))
        wire((x - 0.14, y - 0.24), (x + 0.14, y - 0.24))

    def box(x, y, w, h, s, **kw):
        ax.add_patch(
            Rectangle(
                (x, y),
                w,
                h,
                facecolor=kw.get("fill", "#f0f7f5"),
                edgecolor=ink,
                lw=1.25,
            )
        )
        text(x + w / 2, y + h / 2, s, ha="center", fontsize=kw.get("size", 10))

    def pm(x, gt):
        # source to supply, drain downward; left gate. Bubble denotes P channel.
        y = 5.4
        wire((x, y + 0.7), (x, y + 0.36), (x - 0.23, y + 0.36))
        wire((x - 0.23, y + 0.47), (x - 0.23, y - 0.47))
        wire((x - 0.23, y - 0.36), (x, y - 0.36), (x, y - 0.86))
        wire((x - 0.38, y - 0.43), (x - 0.38, y + 0.43))
        ax.add_patch(Circle((x - 0.49, y), 0.095, fill=False, edgecolor=ink, lw=1.2))
        wire((gt, y), (x - 0.585, y))

    # Direct VSET to PMOS differential gate through a finite-output DAC.
    box(0.15, 3.8, 1.25, 0.9, "12 位\nDAC")
    wire((1.4, 4.25), (1.78, 4.25))
    box(1.78, 4.12, 0.78, 0.26, "", fill="white")
    wire((2.56, 4.25), (3.1, 4.25))
    text(2.17, 4.57, "50 Ω", ha="center")
    ax.add_patch(
        Polygon(
            [(3.1, 2.7), (3.1, 4.9), (5.2, 3.8)],
            closed=True,
            facecolor="#eef3f6",
            edgecolor=ink,
            lw=1.45,
        )
    )
    text(3.25, 4.25, "−")
    text(3.25, 3.25, "+")
    text(3.89, 3.81, "误差\n放大器", ha="center", fontsize=9)
    text(2.68, 4.60, "VSET", fontsize=9)
    text(0.15, 3.38, "量化、静态误差、纹波", fontsize=9, color=warm)
    wire((5.2, 3.8), (5.62, 3.8), (5.62, 5.4), (6.15, 5.4))
    text(5.68, 4.47, "CTRL", fontsize=9)
    # Common gate line is routed above the first device with separate T connection.
    wire((5.62, 5.4), (5.62, 6.36), (8.87, 6.36), (8.87, 5.4))
    dot(5.62, 5.4)
    pm(7.12, 6.15)
    pm(9.95, 8.87)
    wire((7.12, 6.1), (7.12, 6.83), (9.95, 6.83), (9.95, 6.1))
    text(8.45, 7.05, "参考宏电源 VREF", ha="center")
    # The upper gate bridge crosses the first source trunk; use a white bridge.
    ax.plot([7.12, 7.12], [6.30, 6.43], color="white", lw=3.7)
    wire((7.12, 6.15), (7.12, 6.65))
    text(7.3, 5.28, "PREG", fontsize=9)
    text(10.12, 5.28, "POUT", fontsize=9)
    wire((7.12, 4.54), (7.12, 2.42))
    dot(7.12, 3.25)
    wire(
        (3.1, 3.25),
        (2.55, 3.25),
        (2.55, 2.47),
        (6.67, 2.47),
        (6.67, 3.25),
        (7.12, 3.25),
    )
    text(6.43, 3.52, "SENSE", fontsize=9)
    box(6.95, 1.56, 0.34, 0.86, "", fill="white")
    wire((7.12, 1.56), (7.12, 1.28))
    ground(7.12, 1.28)
    text(7.48, 2.04, "RSET  5 kΩ", fontsize=10)
    text(7.49, 1.65, "外接设定电阻", fontsize=8, color=warm)
    wire((9.95, 4.54), (9.95, 3.86), (10.55, 3.86))
    text(9.20, 4.24, "REFOUT", fontsize=9)
    box(10.55, 3.47, 1.37, 0.78, "保护隔离")
    wire((11.92, 3.86), (13.84, 3.86))
    ax.annotate(
        "",
        xy=(14.0, 3.86),
        xytext=(13.7, 3.86),
        arrowprops={"arrowstyle": "->", "color": ink, "lw": 1.55},
    )
    text(12.01, 4.19, "BIAS", fontsize=9)
    text(13.95, 4.63, "经像素选通管\n至输出 NMOS 栅极", ha="right", fontsize=8)
    # The output mirror reference is connected as a diode (gate and drain shorted).
    dot(12.23, 3.86)
    wire((12.23, 3.86), (12.23, 2.65), (11.99, 2.65))
    wire((11.99, 2.75), (11.99, 1.87))
    wire((11.99, 1.98), (12.23, 1.98), (12.23, 1.45))
    wire((11.83, 2.69), (11.83, 1.94))
    wire((11.83, 2.31), (11.48, 2.31), (11.48, 3.03), (12.23, 3.03))
    dot(12.23, 3.03)
    ground(12.23, 1.45)
    text(12.48, 2.35, "参考 NMOS", fontsize=9)
    text(12.48, 2.00, "栅漏短接", fontsize=8, color=warm)
    text(
        0.18,
        0.57,
        "工作点附近  ISET ≃ VSENSE / RSET。VSET 连接高阻 MOS 栅极，RSET 在另一条支路接地。",
        fontsize=11,
        color=accent,
    )
    DOC.mkdir(exist_ok=True, parents=True)
    fig.savefig(DOC / "reference-servo.png", dpi=165)
    plt.close(fig)


if __name__ == "__main__":
    draw()

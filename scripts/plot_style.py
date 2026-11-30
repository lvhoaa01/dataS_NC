"""Quy chuẩn trình bày chung cho các biểu đồ phân tích dataset GreenLight-Gym2 Nha Trang.

Tuân thủ AGENTS.md:
- Nền trắng tinh (#FFFFFF), ẩn đường viền trên và phải, lưới ngang mờ (#E8E8E8).
- Phông chữ sans-serif rõ ràng (Roboto / DejaVu Sans), độ phân giải 200 DPI.
- Bảng màu Okabe-Ito tương phản cao, phân biệt tốt cả khi in trắng đen.
- Đánh nhãn khung con (a), (b), ... ở góc trên bên trái; không lặp tiêu đề lớn bên trong ảnh.
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

INK = "#111111"
INK2 = "#555555"
GRID = "#E8E8E8"

BLUE = "#0072B2"
VERMILION = "#D55E00"
GREEN = "#009E73"
ORANGE = "#E69F00"
SKY = "#56B4E9"
PURPLE = "#CC79A7"

SPLIT_COLOR = {
    "train": BLUE,
    "val": ORANGE,
    "test": VERMILION,
}

plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.sans-serif": ["Roboto", "DejaVu Sans"],
        "font.size": 9,
        "axes.labelsize": 9,
        "axes.titlesize": 9,
        "xtick.labelsize": 8,
        "ytick.labelsize": 8,
        "legend.fontsize": 8,
        "text.color": INK,
        "axes.labelcolor": INK,
        "xtick.color": INK,
        "ytick.color": INK,
        "axes.edgecolor": INK2,
        "axes.linewidth": 0.7,
        "xtick.major.width": 0.7,
        "ytick.major.width": 0.7,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.titlelocation": "left",
        "axes.titlepad": 4,
        "axes.grid": True,
        "axes.grid.axis": "y",
        "grid.color": GRID,
        "grid.linewidth": 0.6,
        "axes.axisbelow": True,
        "legend.frameon": False,
        "legend.handlelength": 1.8,
        "lines.linewidth": 1.3,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "savefig.facecolor": "white",
        "savefig.dpi": 200,
        "savefig.bbox": "tight",
        "savefig.pad_inches": 0.05,
    }
)


def panel(ax, letter: str, text: str = "") -> None:
    """Đặt nhãn khung con (a), (b), ... ở góc trên bên trái."""
    ax.set_title(f"({letter}) {text}".rstrip(), loc="left", fontweight="bold")


def save(fig, path) -> None:
    """Lưu ảnh PNG 200 DPI và đóng figure."""
    fig.savefig(path)
    plt.close(fig)

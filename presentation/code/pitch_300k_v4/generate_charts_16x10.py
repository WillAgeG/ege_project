"""Генерация 6 крупноформатных графиков 16:10 (240 DPI, PNG) для презентации под проектор."""

from pathlib import Path
import sys

PYLIBS = Path("/Users/aleksej/.gemini/antigravity/brain/9722d318-d472-4492-b78e-45b1a2e9a4e4/scratch/pylibs")
sys.path.insert(0, str(PYLIBS))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mtick
import numpy as np

OUT_DIR = Path("/Users/aleksej/.gemini/antigravity/brain/9722d318-d472-4492-b78e-45b1a2e9a4e4/scratch/pitch_v4/charts")
OUT_DIR.mkdir(parents=True, exist_ok=True)

C_BLUE = "#0070FF"
C_BLUE_SOFT = "#DBEAFE"
C_GOLD = "#C59B5F"
C_GOLD_INK = "#8C6327"
C_GOLD_SOFT = "#FEF3C7"
C_GREEN = "#16A34A"
C_GREEN_SOFT = "#DCFCE7"
C_PURPLE = "#7C3AED"
C_PURPLE_SOFT = "#EDE9FE"
C_ORANGE = "#EA580C"
C_ORANGE_SOFT = "#FFEDD5"
C_RED = "#E11D48"
C_RED_SOFT = "#FFE4E6"
C_BG = "#FFFFFF"
C_PANEL = "#F8FAFC"
C_GRID = "#E2E8F0"
C_BORDER = "#CBD5E1"
C_INK = "#141517"
C_INK2 = "#334155"
C_MUTED = "#64748B"

DPI = 240

plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["DejaVu Sans"],
    "axes.edgecolor": C_BORDER,
    "axes.linewidth": 1.2,
    "figure.facecolor": C_BG,
    "axes.facecolor": C_PANEL,
    "text.color": C_INK,
    "axes.labelcolor": C_INK2,
    "xtick.color": C_INK,
    "ytick.color": C_INK2,
    "savefig.facecolor": C_BG,
    "axes.unicode_minus": False,
})


def fmt_int(v: float) -> str:
    return f"{int(round(v)):,}".replace(",", " ")


def fmt_k(v: float) -> str:
    if abs(v) >= 1000:
        return f"{int(round(v / 1000.0)):,}к".replace(",", " ")
    return str(int(round(v)))


def style_ax(ax, grid_axis: str = "y"):
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(C_BORDER)
    ax.spines["bottom"].set_color(C_BORDER)
    if grid_axis:
        ax.grid(axis=grid_axis, color=C_GRID, linestyle="-", linewidth=1.1, alpha=0.95, zorder=0)
    ax.set_axisbelow(True)


# ---------------------------------------------------------------------------
# 1. Сезонность и старт 30 ноября 2026
# ---------------------------------------------------------------------------
def chart1_seasonality():
    months = ["Дек 26", "Янв 27", "Фев 27", "Мар 27", "Апр 27", "Май 27"]
    mau = [480, 850, 1420, 1950, 2380, 2600]
    ai_start = [25, 60, 115, 175, 240, 290]
    tutors = [18, 44, 78, 120, 160, 184]

    x = np.arange(len(months))
    fig, ax1 = plt.subplots(figsize=(14.4, 6.7), dpi=DPI)
    fig.subplots_adjust(left=0.095, right=0.905, top=0.86, bottom=0.12)

    style_ax(ax1, "y")
    ax1.axvspan(3.55, 5.48, color="#FFFBEB", alpha=0.9, zorder=0)
    ax1.axvline(0.0, color=C_GOLD, linestyle=":", linewidth=1.8, alpha=0.9, zorder=1)

    bars = ax1.bar(
        x, mau, width=0.52,
        color=C_BLUE_SOFT, edgecolor=C_BLUE, linewidth=2.0,
        label="MAU тренажёра и пробников (чел.)", zorder=2,
    )
    ax1.set_ylim(0, 3550)
    ax1.set_ylabel("MAU тренажёра (чел.)", fontsize=15.5, fontweight="bold", color=C_BLUE, labelpad=10)
    ax1.tick_params(axis="y", colors=C_BLUE, labelsize=14)
    ax1.yaxis.set_major_formatter(mtick.FuncFormatter(lambda v, _: fmt_int(v)))
    ax1.set_xticks(x)
    ax1.set_xticklabels(months, fontsize=16, fontweight="bold", color=C_INK)

    for idx, (b, v) in enumerate(zip(bars, mau)):
        y_off = 90 if idx < 4 else 110
        ax1.text(
            b.get_x() + b.get_width() / 2, v + y_off, fmt_int(v),
            ha="center", va="bottom", fontsize=15.5, fontweight="bold", color=C_BLUE, zorder=5,
        )

    ax2 = ax1.twinx()
    ax2.spines["top"].set_visible(False)
    ax2.spines["left"].set_visible(False)
    ax2.spines["right"].set_color(C_BORDER)
    ax2.set_ylim(0, 445)
    ax2.set_ylabel("Активные платные подписки (уч.)", fontsize=15.5, fontweight="bold", color=C_GREEN, labelpad=10)
    ax2.tick_params(axis="y", colors=C_GREEN, labelsize=14)

    l_ai = ax2.plot(
        x, ai_start, color=C_PURPLE, linewidth=3.8, marker="s", markersize=10,
        markerfacecolor="#FFFFFF", markeredgewidth=2.6,
        label="Подписчики «ИИ-Старт» (390 ₽/мес)", zorder=6,
    )
    l_tut = ax2.plot(
        x, tutors, color=C_GREEN, linewidth=4.0, marker="o", markersize=10.5,
        markerfacecolor="#FFFFFF", markeredgewidth=2.8,
        label="Ученики с репетитором (1-на-1 + группы)", zorder=7,
    )

    for xi, yi in zip(x, ai_start):
        dy = 17 if xi < 5 else -19
        va = "bottom" if xi < 5 else "top"
        dx = -0.15 if xi == 0 else (0.14 if xi == 5 else 0.0)
        if xi == 5:
            dy = -16
            va = "top"
            dx = 0.0
        ax2.text(
            xi + dx, yi + dy, fmt_int(yi),
            ha="center", va=va, fontsize=14, fontweight="bold", color=C_PURPLE,
            bbox=dict(boxstyle="round,pad=0.20", facecolor=C_PURPLE_SOFT, edgecolor=C_PURPLE, lw=1.0),
            zorder=8,
        )
    for xi, yi in zip(x, tutors):
        dy = -22
        dx = 0.16 if xi == 0 else 0.0
        ax2.text(
            xi + dx, yi + dy, fmt_int(yi),
            ha="center", va="top", fontsize=14, fontweight="bold", color=C_GREEN,
            bbox=dict(boxstyle="round,pad=0.20", facecolor=C_GREEN_SOFT, edgecolor=C_GREEN, lw=1.0),
            zorder=8,
        )

    ax1.annotate(
        "Итоговое сочинение\n(старт 30 нояб.)",
        xy=(0.0, 580), xytext=(0.45, 2100),
        ha="left", va="center", fontsize=14, fontweight="bold", color=C_GOLD_INK,
        bbox=dict(boxstyle="round,pad=0.35", facecolor=C_GOLD_SOFT, edgecolor=C_GOLD, lw=1.4),
        arrowprops=dict(arrowstyle="->", color=C_GOLD_INK, lw=2.0),
        zorder=9,
    )
    ax1.annotate(
        "1 фев: дедлайн выбора\nпредметов ЕГЭ",
        xy=(2.0, 1520), xytext=(2.0, 2860),
        ha="center", va="center", fontsize=14, fontweight="bold", color="#C2410C",
        bbox=dict(boxstyle="round,pad=0.35", facecolor=C_ORANGE_SOFT, edgecolor=C_ORANGE, lw=1.4),
        arrowprops=dict(arrowstyle="->", color=C_ORANGE, lw=2.0),
        zorder=9,
    )
    ax1.text(
        4.5, 3230,
        "Финальный спринт\n474 платные подписки",
        ha="center", va="center", fontsize=14.5, fontweight="bold", color=C_INK,
        bbox=dict(boxstyle="round,pad=0.36", facecolor="#FFFFFF", edgecolor=C_GOLD, lw=1.6),
        zorder=9,
    )

    lines = [bars] + l_ai + l_tut
    labels = [l.get_label() for l in lines]
    fig.legend(
        lines, labels, loc="upper center", bbox_to_anchor=(0.5, 0.985),
        ncol=3, frameon=True, facecolor="#FFFFFF", edgecolor=C_BORDER, fontsize=13.5,
    )

    out = OUT_DIR / "c1_seasonality.png"
    fig.savefig(out, dpi=DPI, bbox_inches="tight", pad_inches=0.14)
    plt.close(fig)
    print("Saved", out)


# ---------------------------------------------------------------------------
# 2. Конверсия 5 тарифов против порога 5 000 ₽
# ---------------------------------------------------------------------------
def chart2_conversion():
    labels = [
        "Барьер 5 000 ₽ сразу\n(старый холодный вход)",
        "Мини-группа Саха\n(2 190 ₽ · 4 урока)",
        "Пробный урок 60 мин\n(990 ₽ · СБП-эскроу)",
        "Массовый ИИ-Старт ЕГЭ\n(390 ₽/мес · тренажёр)",
    ]
    vals = [0.6, 1.9, 2.2, 8.5]
    notes = ["0,6%  (база)", "1,9%  (×3,2 выше барьера)", "2,2%  (×3,7 выше барьера)", "8,5%  (×14,2 выше!)"]
    colors = [C_RED, C_GREEN, C_BLUE, C_PURPLE]

    y = np.arange(len(labels))
    fig, ax = plt.subplots(figsize=(14.4, 6.4), dpi=DPI)
    fig.subplots_adjust(left=0.255, right=0.96, top=0.94, bottom=0.14)

    style_ax(ax, "x")
    bars = ax.barh(y, vals, height=0.56, color=colors, edgecolor="#FFFFFF", linewidth=1.5, zorder=3)
    ax.set_xlim(0, 12.6)
    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=16, fontweight="bold", color=C_INK)
    ax.set_xlabel("Конверсия из бесплатного школьника в первую оплату по СБП (%)", fontsize=15.5, fontweight="bold", labelpad=10)
    ax.tick_params(axis="x", labelsize=14.5)
    ax.xaxis.set_major_formatter(mtick.PercentFormatter(decimals=0))

    for bar, v, note, c in zip(bars, vals, notes, colors):
        ax.text(
            v + 0.25, bar.get_y() + bar.get_height() / 2, note,
            va="center", ha="left", fontsize=16, fontweight="bold", color=c,
            bbox=dict(boxstyle="round,pad=0.25", facecolor="#FFFFFF", edgecolor=c, lw=1.2),
            zorder=5,
        )

    out = OUT_DIR / "c2_conversion.png"
    fig.savefig(out, dpi=DPI, bbox_inches="tight", pad_inches=0.14)
    plt.close(fig)
    print("Saved", out)


# ---------------------------------------------------------------------------
# 3. Удержание пар с 1-го по 32-й урок
# ---------------------------------------------------------------------------
def chart3_retention():
    lessons = np.array([1, 2, 4, 8, 12, 16, 20, 24, 28, 32])
    no_prot = np.array([100, 38, 22, 16, 13, 12, 11, 10, 9, 9])
    high_fee = np.array([100, 92, 65, 42, 34, 29, 26, 24, 23, 22])
    vektor_v2 = np.array([100, 97, 94, 90, 82, 76, 70, 65, 61, 58])

    fig, ax = plt.subplots(figsize=(14.4, 6.7), dpi=DPI)
    fig.subplots_adjust(left=0.085, right=0.96, top=0.86, bottom=0.13)

    style_ax(ax, "both")
    ax.axvspan(4, 32, color=C_GREEN_SOFT, alpha=0.35, zorder=0)
    ax.axvline(4, color=C_BLUE, linestyle=":", linewidth=2.0, zorder=1)

    l1 = ax.plot(lessons, vektor_v2, color=C_GREEN, lw=4.5, marker="o", ms=11,
                 markerfacecolor="#FFFFFF", markeredgewidth=3.0,
                 label="Вектор ЕГЭ 2.0 (СБП-эскроу + 6–8% + 5-слойный антифрод)", zorder=6)
    l2 = ax.plot(lessons, high_fee, color=C_ORANGE, lw=3.4, ls="-.", marker="^", ms=9.5,
                 label="Депозит без защиты и/или комиссия 15–20%", zorder=5)
    l3 = ax.plot(lessons, no_prot, color=C_RED, lw=3.2, ls="--", marker="s", ms=9,
                 label="Обычные доски / 15-мин созвоны (увод после 1-го урока)", zorder=4)

    for xi in [4, 8, 16, 24, 32]:
        idx = int(np.where(lessons == xi)[0][0])
        yv = vektor_v2[idx]
        ax.text(
            xi, yv + 4.8, f"{yv}%", ha="center", va="bottom",
            fontsize=15.5, fontweight="bold", color=C_GREEN,
            bbox=dict(boxstyle="round,pad=0.22", facecolor="#FFFFFF", edgecolor=C_GREEN, lw=1.2),
            zorder=8,
        )

    ax.text(28, 30, "22% (увод ради\nэкономии 15–20%)", ha="center", va="bottom",
            fontsize=14, fontweight="bold", color=C_ORANGE,
            bbox=dict(boxstyle="round,pad=0.22", facecolor=C_ORANGE_SOFT, edgecolor=C_ORANGE, lw=1.0))
    ax.text(23, 2.5, "9% без защиты контактов", ha="center", va="bottom",
            fontsize=14, fontweight="bold", color=C_RED,
            bbox=dict(boxstyle="round,pad=0.22", facecolor=C_RED_SOFT, edgecolor=C_RED, lw=1.0))
    ax.annotate(
        "Урок 4: конец\n1-го пакета (4 590 ₽)",
        xy=(4, 94), xytext=(6.8, 52),
        fontsize=14.5, fontweight="bold", color=C_BLUE,
        bbox=dict(boxstyle="round,pad=0.3", facecolor=C_BLUE_SOFT, edgecolor=C_BLUE, lw=1.3),
        arrowprops=dict(arrowstyle="->", color=C_BLUE, lw=2.0),
        zorder=8,
    )

    ax.set_xlim(0.5, 33.2)
    ax.set_ylim(0, 114)
    ax.set_xticks(lessons)
    ax.set_xticklabels([str(n) for n in lessons], fontsize=15, fontweight="bold")
    ax.tick_params(axis="y", labelsize=14.5)
    ax.yaxis.set_major_formatter(mtick.PercentFormatter(decimals=0))
    ax.set_xlabel("Номер оплаченного урока внутри платформы (до самого ЕГЭ)", fontsize=15.5, fontweight="bold", labelpad=10)
    ax.set_ylabel("Активные пары (%)", fontsize=15.5, fontweight="bold", labelpad=10)

    fig.legend(
        l1 + l2 + l3, [x.get_label() for x in (l1 + l2 + l3)],
        loc="upper center", bbox_to_anchor=(0.5, 0.985),
        ncol=2, frameon=True, facecolor="#FFFFFF", edgecolor=C_BORDER, fontsize=13.5,
    )

    out = OUT_DIR / "c3_retention.png"
    fig.savefig(out, dpi=DPI, bbox_inches="tight", pad_inches=0.14)
    plt.close(fig)
    print("Saved", out)


# ---------------------------------------------------------------------------
# 4. Юнит-экономика (LTV vs CAC)
# ---------------------------------------------------------------------------
def chart4_ltv_cac():
    cats = [
        "ИИ-Старт ЕГЭ\n(390 ₽/мес)",
        "Абонемент 1-на-1\n(4 590 / 8 900 ₽)",
        "Мини-группа\n(с 1 ученика)",
        "Мини-группа\n(группа 4 чел.)",
    ]
    cac = [450, 1200, 1150, 2900]
    ltv = [1580, 3140, 1790, 7160]
    ratios = ["3,5×", "2,6×", "1,6×", "2,5×"]

    x = np.arange(len(cats))
    w = 0.34
    fig, ax = plt.subplots(figsize=(14.4, 6.7), dpi=DPI)
    fig.subplots_adjust(left=0.105, right=0.96, top=0.88, bottom=0.14)

    style_ax(ax, "y")
    b1 = ax.bar(x - w / 2, cac, width=w, color=C_RED_SOFT, edgecolor=C_RED, lw=2.0, label="CAC (стоимость привлечения, ₽)", zorder=3)
    b2 = ax.bar(x + w / 2, ltv, width=w, color=C_GREEN_SOFT, edgecolor=C_GREEN, lw=2.2, label="LTV за 6 мес. (валовый доход платформы, ₽)", zorder=3)

    for b, v in zip(b1, cac):
        ax.text(b.get_x() + b.get_width() / 2, v + 140, f"{fmt_int(v)} ₽",
                ha="center", va="bottom", fontsize=15, fontweight="bold", color=C_RED)
    for b, v, r in zip(b2, ltv, ratios):
        ax.text(b.get_x() + b.get_width() / 2, v + 140, f"{fmt_int(v)} ₽\n({r})",
                ha="center", va="bottom", fontsize=15.5, fontweight="bold", color=C_GREEN)

    ax.set_ylim(0, 8650)
    ax.set_xticks(x)
    ax.set_xticklabels(cats, fontsize=15.5, fontweight="bold", color=C_INK)
    ax.tick_params(axis="y", labelsize=14.5)
    ax.yaxis.set_major_formatter(mtick.FuncFormatter(lambda v, _: fmt_int(v) + " ₽"))
    ax.set_ylabel("Рублей на юнит (сезон Дек–Май)", fontsize=15.5, fontweight="bold", labelpad=10)

    fig.legend(
        [b1, b2], [b1.get_label(), b2.get_label()],
        loc="upper center", bbox_to_anchor=(0.5, 0.985),
        ncol=2, frameon=True, facecolor="#FFFFFF", edgecolor=C_BORDER, fontsize=14.5,
    )

    out = OUT_DIR / "c4_unit_ltv_cac.png"
    fig.savefig(out, dpi=DPI, bbox_inches="tight", pad_inches=0.14)
    plt.close(fig)
    print("Saved", out)


# ---------------------------------------------------------------------------
# 5. Помесячный P&L и выход в плюс в марте 2027
# ---------------------------------------------------------------------------
def chart5_monthly_pnl():
    months = ["Дек 26", "Янв 27", "Фев 27", "Мар 27", "Апр 27", "Май 27"]
    rev = np.array([25885, 66677, 113655, 161850, 205655, 225968])
    cost = np.array([128000, 68000, 52000, 40000, 30000, 24000])
    cum_cf = np.array([-102115, -103438, -41783, 80067, 255722, 457690])

    x = np.arange(len(months))
    w = 0.34
    fig, ax1 = plt.subplots(figsize=(14.4, 6.7), dpi=DPI)
    fig.subplots_adjust(left=0.115, right=0.885, top=0.86, bottom=0.12)

    style_ax(ax1, "y")
    b_rev = ax1.bar(x - w / 2, rev, width=w, color=C_BLUE_SOFT, edgecolor=C_BLUE, lw=2.0, label="Чистая выручка месяца (₽)", zorder=3)
    b_cost = ax1.bar(x + w / 2, cost, width=w, color=C_RED_SOFT, edgecolor=C_RED, lw=1.8, label="Затраты месяца (маркетинг + старт, ₽)", zorder=3)

    for idx, (b, v) in enumerate(zip(b_rev, rev)):
        if idx == 5:
            ax1.text(b.get_x() + b.get_width() / 2, v * 0.58, fmt_k(v),
                     ha="center", va="center", fontsize=14.5, fontweight="bold", color=C_BLUE, zorder=7)
        else:
            ax1.text(b.get_x() + b.get_width() / 2, v + 5000, fmt_k(v),
                     ha="center", va="bottom", fontsize=14.5, fontweight="bold", color=C_BLUE)
    for idx, (b, v) in enumerate(zip(b_cost, cost)):
        if idx == 2:
            ax1.text(b.get_x() + b.get_width() / 2, v + 14000, fmt_k(v),
                     ha="center", va="bottom", fontsize=14.5, fontweight="bold", color=C_RED, zorder=7)
        else:
            ax1.text(b.get_x() + b.get_width() / 2, v + 5000, fmt_k(v),
                     ha="center", va="bottom", fontsize=14.5, fontweight="bold", color=C_RED)

    ax1.set_ylim(0, 290000)
    ax1.set_xticks(x)
    ax1.set_xticklabels(months, fontsize=16, fontweight="bold", color=C_INK)
    ax1.tick_params(axis="y", labelsize=14, colors=C_INK2)
    ax1.yaxis.set_major_formatter(mtick.FuncFormatter(lambda v, _: fmt_int(v) + " ₽"))
    ax1.set_ylabel("Выручка / затраты месяца (₽)", fontsize=15, fontweight="bold", labelpad=10)

    ax2 = ax1.twinx()
    ax2.spines["top"].set_visible(False)
    ax2.spines["left"].set_visible(False)
    ax2.spines["right"].set_color(C_BORDER)
    ax2.axhline(0, color=C_MUTED, lw=1.4, ls="--", zorder=2)
    ax2.set_ylim(-185000, 610000)
    ax2.tick_params(axis="y", labelsize=14, colors=C_GREEN)
    ax2.yaxis.set_major_formatter(mtick.FuncFormatter(lambda v, _: fmt_int(v) + " ₽"))
    ax2.set_ylabel("Накопленный Cash Flow (₽)", fontsize=15, fontweight="bold", color=C_GREEN, labelpad=10)

    l_cf = ax2.plot(x, cum_cf, color=C_GREEN, lw=4.2, marker="D", ms=10.5,
                    markerfacecolor="#FFFFFF", markeredgewidth=2.8,
                    label="Накопленный итог (Cash Flow, ₽)", zorder=6)

    for xi, yi in zip(x, cum_cf):
        sign = "+" if yi > 0 else ""
        lbl = f"{sign}{fmt_k(yi)} ₽"
        dy = 26000 if yi >= 0 else -28000
        va = "bottom" if yi >= 0 else "top"
        c = C_GREEN if yi >= 0 else C_RED
        bg = C_GREEN_SOFT if yi >= 0 else C_RED_SOFT
        ax2.text(xi, yi + dy, lbl, ha="center", va=va, fontsize=15, fontweight="bold", color=c,
                 bbox=dict(boxstyle="round,pad=0.25", facecolor=bg, edgecolor=c, lw=1.2), zorder=8)

    fig.legend(
        [b_rev, b_cost] + l_cf, [b_rev.get_label(), b_cost.get_label(), l_cf[0].get_label()],
        loc="upper center", bbox_to_anchor=(0.5, 0.985),
        ncol=3, frameon=True, facecolor="#FFFFFF", edgecolor=C_BORDER, fontsize=13.5,
    )

    out = OUT_DIR / "c5_monthly_pnl.png"
    fig.savefig(out, dpi=DPI, bbox_inches="tight", pad_inches=0.14)
    plt.close(fig)
    print("Saved", out)


# ---------------------------------------------------------------------------
# 6. Маржинальность (Net Margin %) и рост капитала / ROE
# ---------------------------------------------------------------------------
def chart6_margin_roe():
    stages = ["Старт\n30 ноя", "Дек 26", "Янв 27", "Фев 27", "Мар 27", "Апр 27", "Май 27"]
    capital = np.array([300000, 197885, 196562, 258217, 380067, 555722, 757690])
    x_m = np.array([3, 4, 5, 6])
    net_margin = np.array([54.2, 75.3, 85.4, 89.4])

    x = np.arange(len(stages))
    fig, ax1 = plt.subplots(figsize=(14.4, 6.7), dpi=DPI)
    fig.subplots_adjust(left=0.115, right=0.885, top=0.86, bottom=0.14)

    style_ax(ax1, "y")
    bar_colors = [C_GOLD_SOFT, C_RED_SOFT, C_RED_SOFT, C_BLUE_SOFT, C_GREEN_SOFT, C_GREEN_SOFT, "#BBF7D0"]
    bar_edges = [C_GOLD, C_RED, C_RED, C_BLUE, C_GREEN, C_GREEN, C_GREEN]
    bars = ax1.bar(x, capital, width=0.55, color=bar_colors, edgecolor=bar_edges, lw=2.2,
                   label="Совокупный капитал (300к ₽ + Cash Flow)", zorder=3)
    line_base = ax1.axhline(300000, color=C_GOLD_INK, ls="--", lw=2.0, label="Стартовый капитал инвестора (300 000 ₽)", zorder=4)

    for idx, (b, v, ec) in enumerate(zip(bars, capital, bar_edges)):
        roe_pct = ((v - 300000) / 300000) * 100
        sub = f" (+{roe_pct:.0f}%)" if v > 300000 else (" (база)" if v == 300000 else f" ({roe_pct:.0f}%)")
        lbl = f"{fmt_k(v)}\n{sub.strip()}"
        txt_c = ec if ec != C_GOLD else C_GOLD_INK
        if idx in (1, 2, 3):
            ax1.text(b.get_x() + b.get_width() / 2, v - 16000, lbl,
                     ha="center", va="top", fontsize=13.5, fontweight="bold", color=txt_c, zorder=6)
        elif idx == 6:
            ax1.text(b.get_x() + b.get_width() / 2, v * 0.62, lbl,
                     ha="center", va="center", fontsize=14, fontweight="bold", color=txt_c, zorder=6)
        else:
            ax1.text(b.get_x() + b.get_width() / 2, v + 14000, lbl,
                     ha="center", va="bottom", fontsize=14, fontweight="bold", color=txt_c, zorder=6)

    ax1.set_ylim(0, 960000)
    ax1.set_xticks(x)
    ax1.set_xticklabels(stages, fontsize=15.5, fontweight="bold", color=C_INK)
    ax1.tick_params(axis="y", labelsize=14, colors=C_INK2)
    ax1.yaxis.set_major_formatter(mtick.FuncFormatter(lambda v, _: fmt_int(v) + " ₽"))
    ax1.set_ylabel("Капитал проекта с прибылью (₽)", fontsize=15, fontweight="bold", labelpad=10)

    ax2 = ax1.twinx()
    ax2.spines["top"].set_visible(False)
    ax2.spines["left"].set_visible(False)
    ax2.spines["right"].set_color(C_BORDER)
    ax2.set_ylim(0, 112)
    ax2.tick_params(axis="y", labelsize=14, colors=C_PURPLE)
    ax2.yaxis.set_major_formatter(mtick.PercentFormatter(decimals=0))
    ax2.set_ylabel("Чистая маржа месяца (Net Margin, %)", fontsize=15, fontweight="bold", color=C_PURPLE, labelpad=10)

    l_m = ax2.plot(x_m, net_margin, color=C_PURPLE, lw=4.2, marker="o", ms=11,
                   markerfacecolor="#FFFFFF", markeredgewidth=3.0,
                   label="Чистая маржа выручки (Фев–Май, %)", zorder=7)

    for xi, yi in zip(x_m, net_margin):
        ax2.text(xi, yi + 5.2, f"{yi:.1f}%".replace(".", ","),
                 ha="center", va="bottom", fontsize=15, fontweight="bold", color=C_PURPLE,
                 bbox=dict(boxstyle="round,pad=0.22", facecolor=C_PURPLE_SOFT, edgecolor=C_PURPLE, lw=1.2),
                 zorder=8)

    fig.legend(
        [bars[4], line_base] + l_m,
        ["Капитал проекта с прибылью (до 757,7к ₽ = ROE +152,6%)", "Стартовый капитал 300 000 ₽", "Чистая маржа выручки (Фев–Май, %)"],
        loc="upper center", bbox_to_anchor=(0.5, 0.985),
        ncol=2, frameon=True, facecolor="#FFFFFF", edgecolor=C_BORDER, fontsize=13.5,
    )

    out = OUT_DIR / "c6_margin_roe.png"
    fig.savefig(out, dpi=DPI, bbox_inches="tight", pad_inches=0.14)
    plt.close(fig)
    print("Saved", out)


if __name__ == "__main__":
    chart1_seasonality()
    chart2_conversion()
    chart3_retention()
    chart4_ltv_cac()
    chart5_monthly_pnl()
    chart6_margin_roe()
    print("ALL_6_CHARTS_OK")

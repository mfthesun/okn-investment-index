"""Генерация 6 публикационных карт и графиков НИР 3 (300 DPI PNG).

Запуск:
    /home/mfthesun/Projects/primorsk/.venv-urbanomy/bin/python scripts/generate_nir3_figures.py

Карты (fig01, fig02) используют реальную подложку CartoDB Positron (с локальным
кэшированием тайлов в data/cache/tiles/), метрическую проекцию EPSG:3857 для
корректного масштаба и реальные пешеходные маршруты OSM из walkability.json.
"""

from __future__ import annotations

import csv
import io
import json
import math
import urllib.request
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.gridspec import GridSpec
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
FIG_DIR = RESULTS / "figures"
TILE_CACHE = ROOT / "data" / "cache" / "tiles"

# Спокойная научная палитра (хорошая различимость, в т.ч. при дальтонизме)
NAVY = "#1F364D"
TEAL = "#1B7F79"
BLUE = "#2B6CB0"
AMBER = "#C97A10"
CORAL = "#C0392B"
SLATE = "#5F6B7A"
LIGHT_GRAY = "#E6EBF0"
GRID_GRAY = "#D5DCE3"
BG_WHITE = "#FFFFFF"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 9.5,
    "axes.titlesize": 11,
    "axes.labelsize": 9.5,
    "axes.edgecolor": "#AAB4BE",
    "axes.linewidth": 0.7,
    "xtick.color": "#334155",
    "ytick.color": "#334155",
    "text.color": "#1E293B",
    "figure.facecolor": BG_WHITE,
    "axes.facecolor": BG_WHITE,
    "savefig.facecolor": BG_WHITE,
})


def lonlat_to_merc(lon: float, lat: float) -> tuple[float, float]:
    r = 6_378_137.0
    x = r * math.radians(lon)
    y = r * math.log(math.tan(math.pi / 4.0 + math.radians(lat) / 2.0))
    return x, y


def deg2num(lat_deg: float, lon_deg: float, zoom: int) -> tuple[int, int]:
    lat_rad = math.radians(lat_deg)
    n = 2.0 ** zoom
    xtile = int((lon_deg + 180.0) / 360.0 * n)
    ytile = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)
    return xtile, ytile


def num2deg(xtile: int, ytile: int, zoom: int) -> tuple[float, float]:
    n = 2.0 ** zoom
    lon_deg = xtile / n * 360.0 - 180.0
    lat_rad = math.atan(math.sinh(math.pi * (1 - 2 * ytile / n)))
    lat_deg = math.degrees(lat_rad)
    return lat_deg, lon_deg


def fetch_basemap(
    lat_min: float,
    lon_min: float,
    lat_max: float,
    lon_max: float,
    zoom: int,
    provider: str = "esri_lightgray",
) -> tuple[np.ndarray, list[float]]:
    """Скачивает и склеивает тайлы подложки (кэширует в data/cache/tiles)."""
    TILE_CACHE.mkdir(parents=True, exist_ok=True)
    x0, y0 = deg2num(lat_max, lon_min, zoom)
    x1, y1 = deg2num(lat_min, lon_max, zoom)
    cols = x1 - x0 + 1
    rows = y1 - y0 + 1
    mosaic = Image.new("RGB", (cols * 256, rows * 256), (242, 244, 247))
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            cache_file = TILE_CACHE / f"{provider}_{zoom}_{x}_{y}.png"
            if not cache_file.exists():
                if provider == "osm":
                    url = f"https://tile.openstreetmap.org/{zoom}/{x}/{y}.png"
                else:
                    url = f"https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{zoom}/{y}/{x}"
                req = urllib.request.Request(url, headers={"User-Agent": "nir3-okn-research/1.0 (ITMO academic)"})
                try:
                    with urllib.request.urlopen(req, timeout=12) as resp:
                        cache_file.write_bytes(resp.read())
                except Exception:
                    continue
            try:
                tile = Image.open(cache_file).convert("RGB")
                mosaic.paste(tile, ((x - x0) * 256, (y - y0) * 256))
            except Exception:
                continue
    nw_lat, nw_lon = num2deg(x0, y0, zoom)
    se_lat, se_lon = num2deg(x1 + 1, y1 + 1, zoom)
    x_min, y_max = lonlat_to_merc(nw_lon, nw_lat)
    x_max, y_min = lonlat_to_merc(se_lon, se_lat)
    return np.array(mosaic), [x_min, x_max, y_min, y_max]


def add_scale_bar(ax, xmin: float, xmax: float, ymin: float, ymax: float, length_km: float, loc: str = "lower left", cos_lat: float = 0.501) -> None:
    """Масштабная линейка с поправкой на искажение Web Mercator (1/cos(lat))."""
    merc_len = length_km * 1000.0 / cos_lat
    dx = xmax - xmin
    dy = ymax - ymin
    if loc == "lower left":
        x0 = xmin + 0.04 * dx
        y0 = ymin + 0.055 * dy
    else:
        x0 = xmax - 0.04 * dx - merc_len
        y0 = ymin + 0.055 * dy
    h = 0.012 * dy
    ax.add_patch(mpatches.Rectangle((x0, y0), merc_len / 2, h, facecolor=NAVY, edgecolor=NAVY, lw=0.7, zorder=20))
    ax.add_patch(mpatches.Rectangle((x0 + merc_len / 2, y0), merc_len / 2, h, facecolor="white", edgecolor=NAVY, lw=0.7, zorder=20))
    label = f"{int(length_km)} км" if length_km >= 1 else f"{int(length_km * 1000)} м"
    ax.text(x0, y0 + h * 1.45, "0", fontsize=7.5, color=NAVY, ha="center", va="bottom", zorder=21,
            bbox=dict(boxstyle="square,pad=0.05", facecolor="white", alpha=0.8, edgecolor="none"))
    ax.text(x0 + merc_len, y0 + h * 1.45, label, fontsize=7.5, color=NAVY, ha="center", va="bottom", zorder=21,
            bbox=dict(boxstyle="square,pad=0.05", facecolor="white", alpha=0.8, edgecolor="none"))


def add_north_arrow(ax, xmin: float, xmax: float, ymin: float, ymax: float) -> None:
    dx = xmax - xmin
    dy = ymax - ymin
    x = xmax - 0.055 * dx
    y_bot = ymax - 0.145 * dy
    y_top = ymax - 0.055 * dy
    ax.annotate("", xy=(x, y_top), xytext=(x, y_bot),
                arrowprops=dict(arrowstyle="-|>", color=NAVY, lw=1.4, mutation_scale=12), zorder=21)
    ax.text(x, y_top + 0.01 * dy, "С", fontsize=8.5, fontweight="bold", color=NAVY, ha="center", va="bottom", zorder=21,
            bbox=dict(boxstyle="square,pad=0.05", facecolor="white", alpha=0.8, edgecolor="none"))


def read_csv_semicolon(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh, delimiter=";"))


# ---------------------------------------------------------------------------
# FIG 1: Карта пространственного распределения неудов СПб (НИР 2 → дек. 2026) + топ-10 районов
# ---------------------------------------------------------------------------
def make_fig01() -> Path:
    p173 = RESULTS / "nir3_spb_173_classified.csv"
    d26 = RESULTS / "nir3_spb_district_stats_2026.csv"
    use_2026 = p173.exists() and d26.exists()

    items = read_csv_semicolon(p173 if use_2026 else (RESULTS / "nir3_spb_156_classified.csv"))
    dist_rows = read_csv_semicolon(d26 if use_2026 else (RESULTS / "nir3_spb_district_stats.csv"))
    n_total = len(items)

    z_counts = {
        "historic_center": sum(1 for r in items if r["urban_zone"] == "historic_center"),
        "city_middle": sum(1 for r in items if r["urban_zone"] == "city_middle"),
        "suburb_periphery": sum(1 for r in items if r["urban_zone"] == "suburb_periphery"),
    }
    metro_far = sum(1 for r in items if r.get("metro_straight_km") not in (None, "") and float(r["metro_straight_km"]) > 3.0)
    added_pts = [r for r in items if "новый" in r.get("cohort", "")] if use_2026 else []

    fig = plt.figure(figsize=(12.4, 6.3))
    gs = GridSpec(1, 2, width_ratios=[1.82, 1.05], wspace=0.14)
    ax_map = fig.add_subplot(gs[0])
    ax_bar = fig.add_subplot(gs[1])

    lat_min, lat_max = 59.66, 60.22
    lon_min, lon_max = 29.55, 30.72
    img, ext = fetch_basemap(lat_min, lon_min, lat_max, lon_max, zoom=10, provider="esri_lightgray")
    xmin, ymin = lonlat_to_merc(lon_min, lat_min)
    xmax, ymax = lonlat_to_merc(lon_max, lat_max)
    ax_map.imshow(img, extent=ext, aspect="equal", zorder=0)
    ax_map.set_xlim(xmin, xmax)
    ax_map.set_ylim(ymin, ymax)

    zone_meta = {
        "historic_center": (f"Исторический центр (n = {z_counts['historic_center']})", CORAL, "o"),
        "city_middle": (f"Срединный пояс (n = {z_counts['city_middle']})", AMBER, "s"),
        "suburb_periphery": (f"Пригороды и периферия (n = {z_counts['suburb_periphery']})", BLUE, "^"),
    }
    for zkey, (zlabel, zcolor, zmarker) in zone_meta.items():
        pts = [
            lonlat_to_merc(float(r["lon"]), float(r["lat"]))
            for r in items
            if r["urban_zone"] == zkey and r["is_pilot"] != "да" and "новый" not in r.get("cohort", "")
        ]
        if pts:
            xs, ys = zip(*pts)
            ax_map.scatter(xs, ys, s=36, c=zcolor, marker=zmarker, alpha=0.82, edgecolor="white", linewidth=0.6, label=zlabel, zorder=4)

    # +18 новых объектов авг–дек 2026 (отдельный контрастный маркер с тёмной обводкой)
    if added_pts:
        apts = [lonlat_to_merc(float(r["lon"]), float(r["lat"])) for r in added_pts if r["is_pilot"] != "да"]
        if apts:
            axs, ays = zip(*apts)
            ax_map.scatter(
                axs, ays, s=56, c="#10B981", marker="D", alpha=0.92,
                edgecolor=NAVY, linewidth=0.9,
                label=f"Новые акты авг–дек 2026 (n = {len(added_pts)})", zorder=7,
            )

    # Пилоты — крупные звёзды с аккуратными выносками (все строго внутри рамки)
    pilot_offsets = {
        "490": (-16000, -14500, "490: Дом Челищева\n(центр, 7 352 м²)"),
        "1574": (-31000, 6200, "1574: Особняк Мессонье\n(В.О., 431 м²)"),
        "2110": (7000, 5000, "2110: Дача Фаберже\n(Песочный, 2 143 м²)"),
        "2200": (9000, 4000, "2200: Детский сад\n(Выборгский р-н,\n654 м²)"),
    }
    pilot_pts = [r for r in items if r["is_pilot"] == "да"]
    for i, r in enumerate(pilot_pts):
        px, py = lonlat_to_merc(float(r["lon"]), float(r["lat"]))
        ax_map.scatter([px], [py], s=195, c="#FED141", marker="*", edgecolor=NAVY, linewidth=0.9,
                       label="Пилотные объекты НИР 3 (n = 4)" if i == 0 else None, zorder=10)
        dx, dy, txt = pilot_offsets[r["kgiop_id"]]
        ax_map.annotate(
            txt, xy=(px, py), xytext=(px + dx, py + dy),
            fontsize=7.1, fontweight="bold", color=NAVY,
            bbox=dict(boxstyle="round,pad=0.25", facecolor="white", edgecolor=NAVY, lw=0.7, alpha=0.95),
            arrowprops=dict(arrowstyle="-", color=NAVY, lw=0.8, shrinkA=0, shrinkB=4),
            zorder=11,
        )

    ax_map.set_xticks([])
    ax_map.set_yticks([])
    for sp in ax_map.spines.values():
        sp.set_edgecolor("#94A3B8")
    ax_map.legend(
        loc="lower left", bbox_to_anchor=(0.015, 0.115),
        frameon=True, facecolor="white", edgecolor="#CBD5E1", framealpha=0.96, fontsize=7.2,
    )
    add_scale_bar(ax_map, xmin, xmax, ymin, ymax, 10, loc="lower left")
    add_north_arrow(ax_map, xmin, xmax, ymin, ymax)

    # Правая панель: распределение по топ-10 районам СПб (стек по зонам + дельта к НИР 2)
    top = dist_rows[:10][::-1]
    labels = [r["Район СПб"] for r in top]
    hist = np.array([int(r["Истор. центр"]) for r in top])
    mid = np.array([int(r["Срединный пояс"]) for r in top])
    per = np.array([int(r["Пригород"]) for r in top])
    deltas = [int(r["Дельта"]) for r in top] if use_2026 else [0] * len(top)
    y = np.arange(len(labels))

    ax_bar.barh(y, hist, color=CORAL, label="Истор. центр", height=0.68)
    ax_bar.barh(y, mid, left=hist, color=AMBER, label="Срединный пояс", height=0.68)
    ax_bar.barh(y, per, left=hist + mid, color=BLUE, label="Пригород", height=0.68)
    totals = hist + mid + per
    for yi, tot, dlt in zip(y, totals, deltas):
        d_txt = f", {dlt:+d}" if (use_2026 and dlt != 0) else ""
        ax_bar.text(tot + 0.65, yi, f"{tot} ({tot * 100 / n_total:.1f}%{d_txt})", va="center", fontsize=7.7, color=NAVY)
    ax_bar.set_yticks(y)
    ax_bar.set_yticklabels(labels, fontsize=8.5)
    ax_bar.set_xlim(0, max(totals) * 1.40)
    ax_bar.set_xlabel("Число ОКН в неудовлетворительном состоянии, ед.")
    ax_bar.grid(axis="x", color=GRID_GRAY, linestyle="--", linewidth=0.6)
    ax_bar.set_axisbelow(True)
    ax_bar.spines["top"].set_visible(False)
    ax_bar.spines["right"].set_visible(False)
    ax_bar.set_title(
        f"Топ-10 районов (n = {n_total}" + (", Δ к НИР 2)" if use_2026 else ")"),
        fontsize=10, fontweight="bold", pad=8, color=NAVY,
    )
    ax_bar.text(
        0.98, 0.04,
        f"Вне пешей зоны метро\n(> 3 км): {metro_far} из {n_total} ({metro_far * 100 / n_total:.1f}%)".replace(".", ","),
        transform=ax_bar.transAxes, ha="right", va="bottom", fontsize=7.7,
        bbox=dict(boxstyle="round,pad=0.3", facecolor="#F8FAFC", edgecolor="#CBD5E1"),
    )

    fig.subplots_adjust(left=0.02, right=0.98, top=0.865, bottom=0.135)
    if use_2026:
        fig.suptitle(
            "Пространственное распределение ОКН СПб в неудовлетворительном состоянии: НИР 2 (n = 156) → декабрь 2026 (n = 173)",
            fontsize=11.9, fontweight="bold", color=NAVY, y=0.955,
        )
        fig.text(
            0.02, 0.02,
            "Преемственность срезов: 155 общих объектов (99,4%), +18 новых актов авг–дек 2026 (вкл. 8 корпусов Апраксина двора и Мариинского рынка), −1 переведён в удовл. (1741 Особняк Бремме).\n"
            "Источники: КГИОП/ЕГРОКН (dataset.xlsx + ОКН_неуд.xlsx от 23.12.2026); подложка © Esri World Light Gray Base / OSM; проекция EPSG:3857 (масштаб с поправкой cos 59,94°).",
            fontsize=7.0, color=SLATE,
        )
    else:
        fig.suptitle(
            "Пространственное распределение 156 ОКН СПб в неудовлетворительном состоянии и 4 пилотных объектов",
            fontsize=12.5, fontweight="bold", color=NAVY, y=0.96,
        )
        fig.text(
            0.02, 0.02,
            "Источники: реестровая выгрузка КГИОП/ЕГРОКН (dataset.xlsx, лист «Неуды», n = 156); подложка © Esri World Light Gray Base / OpenStreetMap contributors;\nпроекция EPSG:3857 (масштабная линейка рассчитана с поправкой cos 59,94°).",
            fontsize=7.1, color=SLATE,
        )

    out = FIG_DIR / "fig01_spb_okn_spatial_map.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out


# ---------------------------------------------------------------------------
# FIG 2: 4-панельная карта пешей доступности пилотов по уличному графу OSM
# ---------------------------------------------------------------------------
def make_fig02() -> Path:
    walk = json.loads((ROOT / "data" / "reference" / "walkability.json").read_text(encoding="utf-8"))
    pilots = {p["kgiop_id"]: p for p in json.loads((ROOT / "data" / "reference" / "pilot_objects.json").read_text(encoding="utf-8"))["objects"]}

    fig, axes = plt.subplots(2, 2, figsize=(11.8, 9.6))
    fig.subplots_adjust(left=0.025, right=0.975, top=0.845, bottom=0.075, wspace=0.08, hspace=0.18)

    order = [
        ("490", 15, "490: Дом Ф. Н. Челищева"),
        ("1574", 14, "1574: Особняк Г. К. Мессонье"),
        ("2200", 15, "2200: Детский сад (Батенинский ж/м)"),
        ("2110", 14, "2110: Дача Фаберже (Песочный)"),
    ]
    for ax, (oid, zoom, short_title) in zip(axes.ravel(), order):
        rec = walk["objects"][oid]
        p_lat, p_lon = rec["lat"], rec["lon"]
        rapid = rec.get("nearest_rapid_transit")
        surf = rec.get("nearest_surface_stop")
        manual_min = pilots[oid]["indicators"]["4.2"]

        lats = [p_lat]
        lons = [p_lon]
        if rapid:
            lats.append(rapid["lat"])
            lons.append(rapid["lon"])
        if surf:
            lats.append(surf["lat"])
            lons.append(surf["lon"])

        # Делаем примерно квадратный метрический охват (на 60° lon в 2× шире lat)
        lat_mid = (min(lats) + max(lats)) / 2.0
        lon_mid = (min(lons) + max(lons)) / 2.0
        half_lat = max(0.0052, (max(lats) - min(lats)) * 0.72)
        half_lon = max(0.0145, (max(lons) - min(lons)) * 0.72)
        # Подгоняем соотношение ~1.25:1 под ширину панели
        if half_lon / half_lat < 2.2:
            half_lon = half_lat * 2.2
        else:
            half_lat = half_lon / 2.2
        lat_min, lat_max = lat_mid - half_lat, lat_mid + half_lat
        lon_min, lon_max = lon_mid - half_lon, lon_mid + half_lon

        img, ext = fetch_basemap(lat_min, lon_min, lat_max, lon_max, zoom=zoom, provider="osm")
        xmin, ymin = lonlat_to_merc(lon_min, lat_min)
        xmax, ymax = lonlat_to_merc(lon_max, lat_max)
        ax.imshow(img, extent=ext, aspect="equal", alpha=0.58, zorder=0)
        ax.set_xlim(xmin, xmax)
        ax.set_ylim(ymin, ymax)

        px, py = lonlat_to_merc(p_lon, p_lat)
        if rapid:
            rc = rapid.get("route_coords") or [[p_lat, p_lon], [rapid["lat"], rapid["lon"]]]
            rxy = [lonlat_to_merc(lon, lat) for lat, lon in rc]
            xs, ys = zip(*rxy)
            ax.plot(xs, ys, color=BLUE, lw=3.0, alpha=0.92, zorder=5, label="Маршрут до метро (OSM)")
            rx, ry = lonlat_to_merc(rapid["lon"], rapid["lat"])
            ax.scatter([rx], [ry], s=110, c=BLUE, marker="s", edgecolor="white", lw=1.1, zorder=8)
            ax.annotate(f"{'ж/д' if 'ж/д' in rapid['name'] else 'Метро'} «{rapid['name'].replace(' (ж/д)', '')}»\n{rapid['minutes']} мин ({int(round(rapid['route_m']))} м)",
                        xy=(rx, ry), xytext=(12, 16) if oid == "2110" else ((8, -26) if oid == "1574" else (8, 8)), textcoords="offset points",
                        ha="left" if oid != "1574" else "center",
                        fontsize=7.3, color=BLUE, fontweight="bold",
                        bbox=dict(boxstyle="round,pad=0.22", facecolor="white", edgecolor=BLUE, lw=0.75, alpha=0.96), zorder=10)

        if surf:
            sc_pts = surf.get("route_coords") or [[p_lat, p_lon], [surf["lat"], surf["lon"]]]
            sxy = [lonlat_to_merc(lon, lat) for lat, lon in sc_pts]
            xs, ys = zip(*sxy)
            ax.plot(xs, ys, color=AMBER, lw=2.3, ls="--", alpha=0.95, zorder=6, label="Маршрут до наземной ост.")
            sx, sy = lonlat_to_merc(surf["lon"], surf["lat"])
            ax.scatter([sx], [sy], s=70, c=AMBER, marker="o", edgecolor="white", lw=0.9, zorder=8)

        ax.scatter([px], [py], s=180, c="#FED141", marker="*", edgecolor=NAVY, lw=1.0, zorder=9, label="Пилотный ОКН")

        if rapid:
            info = f"НИР 2 вручную: {manual_min} мин  →  OSM: {rapid['minutes']} мин"
            if oid == "1574":
                info += "\n(открыта ст. «Горный институт», 2024)"
        else:
            info = f"Метро/ж/д в 3,5 км нет (в расчёте {manual_min} мин)\nНаземная ост. «{surf['name']}»: {surf['minutes']} мин"
        ax.text(0.03, 0.96, info, transform=ax.transAxes, ha="left", va="top", fontsize=7.5, color=NAVY,
                bbox=dict(boxstyle="round,pad=0.28", facecolor="white", edgecolor="#CBD5E1", lw=0.7, alpha=0.96), zorder=12)

        ax.set_title(short_title, fontsize=10.2, fontweight="bold", color=NAVY, pad=5)
        ax.set_xticks([])
        ax.set_yticks([])
        for sp in ax.spines.values():
            sp.set_edgecolor("#94A3B8")
        bar_km = 0.5 if oid in ("1574", "2110") else 0.2
        add_scale_bar(ax, xmin, xmax, ymin, ymax, bar_km, loc="lower left")
        add_north_arrow(ax, xmin, xmax, ymin, ymax)

    handles = [
        plt.Line2D([0], [0], marker="*", color="w", markerfacecolor="#FED141", markeredgecolor=NAVY, markersize=12, label="Пилотный ОКН"),
        plt.Line2D([0], [0], color=BLUE, lw=3.0, label="Пеший путь до метро/ж/д (OSM)"),
        plt.Line2D([0], [0], marker="s", color="w", markerfacecolor=BLUE, markersize=8, label="Ближайший рельсовый узел"),
        plt.Line2D([0], [0], color=AMBER, lw=2.3, ls="--", label="Путь до наземной остановки"),
    ]
    fig.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, 0.922), ncol=4,
               frameon=True, facecolor="white", edgecolor="#CBD5E1", fontsize=8.3)
    fig.suptitle("Пешая доступность пилотных ОКН по уличному графу OpenStreetMap (скорость 4,5 км/ч)",
                 fontsize=12.4, fontweight="bold", color=NAVY, y=0.968)
    fig.text(0.025, 0.022, "Источники: дистанции и время — граф OSM (Overpass API, алгоритм Дейкстры); линии маршрутов — routing.openstreetmap.de (routed-foot);\nподложка © OpenStreetMap contributors (высветлена для читаемости маршрутов).",
             fontsize=7.2, color=SLATE)

    out = FIG_DIR / "fig02_pilots_walkability_osm.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out


# ---------------------------------------------------------------------------
# FIG 3: Эмпирическая калибровка стоимости реставрации СПб (n = 12)
# ---------------------------------------------------------------------------
def make_fig03() -> Path:
    contracts = json.loads((ROOT / "data" / "reference" / "procurement_contracts.json").read_text(encoding="utf-8"))
    items = sorted(contracts["full_restoration_and_adaptation_2023_2026"], key=lambda x: x["unit_cost_2026_thousand_rub"])
    ds = contracts["derived_summary"]
    cards = json.loads((RESULTS / "nir3_human_cards.json").read_text(encoding="utf-8"))

    fig, ax = plt.subplots(figsize=(11.2, 6.4))
    y = np.arange(len(items))

    # Полоса IQR для 10 реализованных/законтрактованных проектов
    q1 = ds["realized_q1_thousand_rub"]
    med = ds["realized_median_thousand_rub"]
    q3 = ds["realized_q3_thousand_rub"]
    ax.axvspan(q1, q3, color="#E0F2FE", alpha=0.85, zorder=0, label=f"IQR (n = 10 без плановых мегапроектов): {q1:.0f}–{q3:.0f} тыс. ₽/м²")
    ax.axvline(med, color=BLUE, ls="--", lw=1.6, zorder=1, label=f"Медиана (n = 10 и n = 8 <10 тыс. м²): {med:.1f} тыс. ₽/м²")

    group_colors = {
        "completed": TEAL,
        "funded": BLUE,
        "in_progress": "#4C8CBF",
        "state_contract": AMBER,
        "planned_budget": "#94A3B8",
    }
    group_labels = {
        "completed": "Завершён",
        "funded": "Кредит ДОМ.РФ (в работе)",
        "in_progress": "В работе (проект/СМР)",
        "state_contract": "Госконтракт (НМЦК)",
        "planned_budget": "Заявленный бюджет мегапроекта",
    }

    seen_g = set()
    for yi, c in zip(y, items):
        g = c["status_group"]
        col = group_colors.get(g, SLATE)
        lbl = group_labels[g] if g not in seen_g else None
        seen_g.add(g)
        val = c["unit_cost_2026_thousand_rub"]
        ax.barh(yi, val, color=col, height=0.66, zorder=3, label=lbl)
        area_lbl = f"{c['area_sqm']:,.0f}".replace(",", " ")
        ax.text(val + 6, yi, f"{val:.1f} тыс.  ({c['year']}, {area_lbl} м²)", va="center", fontsize=8.0, color=NAVY)

    # Отметки расчётного CAPEX 4 пилотов
    pilot_units = [(c["id"], c["restoration_capex_mln"] * 1000.0 / c["area_sqm"]) for c in cards]
    p_min = min(v for _, v in pilot_units)
    p_max = max(v for _, v in pilot_units)
    ax.axvline(p_min, color=CORAL, ls=":", lw=1.3, zorder=2)
    ax.axvline(p_max, color=CORAL, ls=":", lw=1.3, zorder=2)
    ax.text((p_min + p_max) / 2, len(items) - 0.15, f"Расчётный CAPEX 4 пилотов (5–6 крит.):\n{p_min:.0f}–{p_max:.0f} тыс. ₽/м²",
            ha="center", va="bottom", fontsize=7.8, color=CORAL, fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.22", facecolor="#FFF5F5", edgecolor=CORAL, lw=0.7))

    ax.set_yticks(y)
    ax.set_yticklabels([c["name"] for c in items], fontsize=8.6)
    ax.set_xlim(0, 650)
    ax.set_ylim(-0.7, len(items) + 0.7)
    ax.set_xlabel("Удельная стоимость реставрации и приспособления, тыс. руб./м² (в ценах ноября 2026 г.)")
    ax.grid(axis="x", color=GRID_GRAY, ls="--", lw=0.6)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.legend(
        handles=ax.get_legend_handles_labels()[0],
        labels=ax.get_legend_handles_labels()[1],
        loc="upper center", bbox_to_anchor=(0.55, 0.918), ncol=3,
        frameon=True, facecolor="white", edgecolor="#CBD5E1", fontsize=7.5,
    )

    fig.subplots_adjust(left=0.30, right=0.97, top=0.80, bottom=0.145)
    fig.suptitle("Калибровка удельной стоимости полной реставрации ОКН Санкт-Петербурга (2020–2026 гг., n = 12)",
                 fontsize=11.8, fontweight="bold", color=NAVY, y=0.965)
    fig.text(0.03, 0.02, "Источники: открытые проекты реставрации СПб (procurement_contracts.json v2.0); индексация к ноябрю 2026 г. — годовой ИПЦ Росстата (2020–2025)\nи Банка России (7,29%, ноябрь 2026 г.). Частичные контракты (фасады) и цена покупки лотов на торгах исключены из выборки.",
             fontsize=7.2, color=SLATE)

    out = FIG_DIR / "fig03_procurement_cost_calibration.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out


# ---------------------------------------------------------------------------
# FIG 4: Тепловая карта 4 × 8 сценариев + NPV сравнение
# ---------------------------------------------------------------------------
def make_fig04() -> Path:
    rows = read_csv_semicolon(RESULTS / "nir3_scenarios_matrix.csv")
    pilots_order = ["490", "1574", "2200", "2110"]
    pilot_labels = [
        "490: Дом Челищева\n(7 352 м², центр)",
        "1574: Особняк Мессонье\n(431 м², В.О.)",
        "2200: Детский сад\n(654 м², Выборгский)",
        "2110: Дача Фаберже\n(2 143 м², Песочный)",
    ]
    sc_order = ["museum", "gallery", "headquarters", "boutique_hotel", "gastro_event", "creative_cluster", "education_campus", "wellness_retreat"]
    sc_labels = ["Частный\nмузей\n(9%)", "Галерея\n(9%)", "Штаб-\nквартира\n(9%)", "Бутик-\nотель\n(6%)", "Рестор.\nдом\n(9%)", "Креат.\nкластер\n(9%)", "Частная\nшкола\n(9%)", "Спа-\nретрит\n(6%)"]

    lookup = {(r["ID КГИОП"], r["Код сценария"]): r for r in rows}
    mat = np.zeros((len(pilots_order), len(sc_order)))
    notes_flag = np.empty((len(pilots_order), len(sc_order)), dtype=object)

    for i, oid in enumerate(pilots_order):
        for j, sid in enumerate(sc_order):
            rec = lookup[(oid, sid)]
            mat[i, j] = float(rec["Оценка 0–100"])
            flags = []
            if rec["Совпадение ВРИ"] == "change_needed":
                flags.append("ВРИ")
            if "31.12.2030" in rec["Замечания простым языком"]:
                flags.append("срок")
            notes_flag[i, j] = "/".join(flags)

    fig = plt.figure(figsize=(13.2, 6.2))
    gs = GridSpec(1, 2, width_ratios=[1.50, 1.0], wspace=0.46)
    ax_hm = fig.add_subplot(gs[0])
    ax_npv = fig.add_subplot(gs[1])

    cmap = LinearSegmentedColormap.from_list("nir3_seq", ["#F1F5F9", "#BFDBFE", "#2B6CB0", "#1B7F79"])
    im = ax_hm.imshow(mat, cmap=cmap, vmin=30, vmax=80, aspect="auto")
    for i in range(mat.shape[0]):
        for j in range(mat.shape[1]):
            val = mat[i, j]
            tc = "white" if val >= 60 else NAVY
            fl = notes_flag[i, j]
            if fl:
                ax_hm.text(j, i - 0.08, f"{val:.1f}", ha="center", va="center", fontsize=8.0, fontweight="bold", color=tc)
                ax_hm.text(j, i + 0.16, fl, ha="center", va="center", fontsize=6.2, color=tc, alpha=0.92)
            else:
                ax_hm.text(j, i, f"{val:.1f}", ha="center", va="center", fontsize=8.0, fontweight="bold", color=tc)

    ax_hm.set_xticks(np.arange(len(sc_order)))
    ax_hm.set_xticklabels(sc_labels, fontsize=7.5)
    ax_hm.set_yticks(np.arange(len(pilots_order)))
    ax_hm.set_yticklabels(pilot_labels, fontsize=8.2)
    ax_hm.set_title("Матрица пригодности (0–100 баллов)", fontsize=10.1, fontweight="bold", color=NAVY, pad=8)
    cbar = fig.colorbar(im, ax=ax_hm, fraction=0.032, pad=0.025)
    cbar.set_label("Интегральный балл, 0–100", fontsize=7.8)

    # Правая панель: лучший финансовый сценарий — рынок 18% vs ПП 175 без TV vs ПП 175 с TV (на 1 м², тыс. ₽/м²)
    best_sc_for_npv = {
        "490": ("gastro_event", "ресторан / отель"),
        "1574": ("boutique_hotel", "бутик-отель"),
        "2200": ("boutique_hotel", "бутик-отель"),
        "2110": ("wellness_retreat", "спа-ретрит"),
    }
    areas = {"490": 7352.2, "1574": 431.3, "2200": 654.1, "2110": 2142.5}
    y = np.arange(len(pilots_order))
    h = 0.25
    mkt_vals, pref_vals, tv_vals = [], [], []
    for oid in pilots_order:
        sid = best_sc_for_npv[oid][0]
        r = lookup[(oid, sid)]
        a = areas[oid]
        mkt_vals.append(float(r["NPV по рынку (18%), млн руб."]) * 1000.0 / a)
        pref_vals.append(float(r["NPV без TV, млн руб."]) * 1000.0 / a)
        tv_vals.append(float(r["NPV с TV, млн руб."]) * 1000.0 / a)

    ax_npv.barh(y - h, mkt_vals, height=h, color=CORAL, label="Рыночный кредит (18%, без TV)")
    ax_npv.barh(y, pref_vals, height=h, color=BLUE, label="Льгота ПП № 175 (без TV)")
    ax_npv.barh(y + h, tv_vals, height=h, color=TEAL, label="Льгота ПП № 175 (с TV на 15 г.)")
    ax_npv.axvline(0, color=NAVY, lw=1.0)
    for yi, mv, tv in zip(y, mkt_vals, tv_vals):
        ax_npv.text(mv - 4, yi - h, f"{mv:.0f}", va="center", ha="right", fontsize=7.1, color=CORAL)
        ax_npv.text(tv - 4, yi + h, f"{tv:.0f}", va="center", ha="right", fontsize=7.1, color=TEAL)

    ax_npv.set_yticks(y)
    ax_npv.set_yticklabels([f"{oid}\n({best_sc_for_npv[oid][1]})" for oid in pilots_order], fontsize=8.0)
    ax_npv.set_xlim(min(mkt_vals) * 1.28, 18)
    ax_npv.invert_yaxis()
    ax_npv.set_xlabel("Удельный NPV, тыс. руб./м² общей площади")
    ax_npv.grid(axis="x", color=GRID_GRAY, ls="--", lw=0.6)
    ax_npv.set_axisbelow(True)
    ax_npv.spines["top"].set_visible(False)
    ax_npv.spines["right"].set_visible(False)
    ax_npv.legend(loc="upper left", bbox_to_anchor=(0.0, -0.17), ncol=1, frameon=True, facecolor="white", edgecolor="#CBD5E1", fontsize=7.4)
    ax_npv.set_title("NPV (лучший фин. сценарий)", fontsize=10.1, fontweight="bold", color=NAVY, pad=8)

    fig.subplots_adjust(left=0.145, right=0.975, top=0.86, bottom=0.25)
    fig.suptitle("Сравнение 8 сценариев приспособления на 4 пилотных объектах (ставки СПб 2026 г., горизонт 15 лет)",
                 fontsize=12.0, fontweight="bold", color=NAVY, y=0.955)
    fig.text(0.02, 0.02, "Источник: расчёт в src/nir3.py (матрица nir3_scenarios_matrix.csv). Отметка «ВРИ» — требуется смена назначения участка; «срок» — цикл работ выходит за 31.12.2030.\nРыночные ставки выручки и OPEX — по обзорам NF Group, Nikoliers, Hotel Advisors 2025–2026 гг.",
             fontsize=7.2, color=SLATE)

    out = FIG_DIR / "fig04_scenarios_suitability_matrix.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out


# ---------------------------------------------------------------------------
# FIG 5: Пороговый эффект критериев состояния ст. 50.1 73-ФЗ
# ---------------------------------------------------------------------------
def make_fig05() -> Path:
    rows = read_csv_semicolon(RESULTS / "nir3_criteria_threshold.csv")
    labels = [r["Случай"].replace(" (в перечне)", "\n(перечень\nМВРГ)").replace("критич. 7–9", "Критич.\nпп. 7–9") for r in rows]
    # Переупорядочим так, чтобы «2 крит. (перечень)» стояло сразу после «2 крит.»
    ordered = [r for r in rows if r["Случай"] in ("0 крит.", "1 крит.", "2 крит.")] + \
              [r for r in rows if r["Случай"] == "2 крит. (в перечне)"] + \
              [r for r in rows if r["Случай"] in ("3 крит.", "4 крит.", "5 крит.", "6 крит.", "критич. 7–9")]

    x_labels = [
        "0\nкрит.", "1\nкрит.", "2 крит.\n(без перечня)", "2 крит.\n(в перечне\nМВРГ)",
        "3\nкрит.", "4\nкрит.", "5\nкрит.", "6\nкрит.", "Критич.\nпп. 7–9",
    ]
    capex = np.array([float(r["Реставрация, млн руб."]) for r in ordered])
    gain = np.array([float(r["Выигрыш от льготы, млн руб."]) for r in ordered])
    elig = [r["Льгота доступна"] == "да" for r in ordered]
    x = np.arange(len(ordered))

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10.6, 6.4), sharex=True, gridspec_kw={"height_ratios": [1.0, 1.05], "hspace": 0.16})

    bar_cols = [TEAL if e else "#94A3B8" for e in elig]
    ax1.bar(x, gain, color=bar_cols, width=0.62, zorder=3)
    for xi, g in zip(x, gain):
        ax1.text(xi, g + 1.4, f"+{g:.1f}" if g > 0 else "0,0", ha="center", va="bottom", fontsize=8.0, fontweight="bold", color=TEAL if g > 0 else SLATE)
    ax1.axvline(2.5, color=CORAL, ls="--", lw=1.4, zorder=4)
    ax1.text(2.55, max(gain) * 0.96, "Порог допуска\nк кредиту 6% (ПП № 175)", fontsize=7.8, color=CORAL, va="top", fontweight="bold")
    ax1.set_ylabel("Выигрыш к NPV,\nмлн руб.")
    ax1.set_ylim(0, max(gain) * 1.24)
    ax1.grid(axis="y", color=GRID_GRAY, ls="--", lw=0.6)
    ax1.set_axisbelow(True)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    ax1.legend(handles=[
        mpatches.Patch(color="#94A3B8", label="Льготный кредит недоступен (ставка рынка 18%)"),
        mpatches.Patch(color=TEAL, label="Льготный кредит 6% (бутик-отель 2★+, ПП № 175)"),
    ], loc="upper left", frameon=True, facecolor="white", edgecolor="#CBD5E1", fontsize=7.8)

    ax2.plot(x, capex, color=NAVY, lw=2.3, marker="o", markersize=7, zorder=4, label="Стоимость реставрации, млн руб.")
    for xi, c in zip(x, capex):
        ax2.text(xi, c + 4.5, f"{c:.1f}", ha="center", va="bottom", fontsize=7.9, color=NAVY)
    ax2.axvline(2.5, color=CORAL, ls="--", lw=1.4, zorder=3)
    ax2.text(0.02, 0.96, "Налог на им.: 0% для фед. ОКН,\n0% на 3–5 лет по ЗСПб № 81-11\nНалог на прибыль: 25%\nПотолок риска 1,60 снят",
             transform=ax2.transAxes, ha="left", va="top", fontsize=7.5, color=NAVY,
             bbox=dict(boxstyle="round,pad=0.28", facecolor="#F8FAFC", edgecolor="#CBD5E1"), zorder=5)
    ax2.set_ylabel("Оценка реставрации,\nмлн руб.")
    ax2.set_ylim(0, max(capex) * 1.22)
    ax2.set_xticks(x)
    ax2.set_xticklabels(x_labels, fontsize=8.3)
    ax2.grid(axis="y", color=GRID_GRAY, ls="--", lw=0.6)
    ax2.set_axisbelow(True)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)

    fig.subplots_adjust(left=0.10, right=0.97, top=0.88, bottom=0.16)
    fig.suptitle("Пороговый эффект критериев состояния ст. 50.1 73-ФЗ (объект 1574, бутик-отель 6%)",
                 fontsize=11.6, fontweight="bold", color=NAVY, y=0.955)
    fig.text(0.03, 0.02, "Источник: эксперимент nir3_criteria_threshold.csv; ПП РФ от 21.02.2026 № 175 и Решение Минкультуры РФ от 24.08.2026 № 24-67441-01986-Р (ред. 16.11.2026).\nОдин критерий состояния права на льготный кредит не даёт.",
             fontsize=7.2, color=SLATE)

    out = FIG_DIR / "fig05_criteria_threshold_subsidy.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out


# ---------------------------------------------------------------------------
# FIG 6: Кросс-валидация с неагентной библиотекой Urbanomy и СЭЭ
# ---------------------------------------------------------------------------
def make_fig06() -> Path | None:
    ur_path = RESULTS / "nir3_urbanomy_summary.json"
    if not ur_path.exists():
        print("SKIP: fig06 (нет results/nir3_urbanomy_summary.json)", flush=True)
        return None
    ur = json.loads(ur_path.read_text(encoding="utf-8"))
    recs = ur["pilots_comparison"]
    ser = ur["ser_4_pilots"]

    fig = plt.figure(figsize=(12.8, 6.0))
    gs = GridSpec(1, 2, width_ratios=[1.35, 1.0], wspace=0.40)
    ax1 = fig.add_subplot(gs[0])
    ax2 = fig.add_subplot(gs[1])

    labels = [f"{r['kgiop_id']}\n({r['urbanomy_land_use']})" for r in recs]
    areas = {r["kgiop_id"]: {"490": 7352.2, "1574": 431.3, "2110": 2142.5, "2200": 654.1}[r["kgiop_id"]] for r in recs}

    demo_u = [r["urbanomy_demo"]["npv_mln"] * 1000.0 / areas[r["kgiop_id"]] for r in recs]
    okn_ur_u = [r["urbanomy_okn_calibrated"]["npv_mln"] * 1000.0 / areas[r["kgiop_id"]] for r in recs]
    nir3_tv_u = [r["nir3_levered_pp175"]["npv_with_tv_mln"] * 1000.0 / areas[r["kgiop_id"]] for r in recs]

    x = np.arange(len(recs))
    w = 0.26
    ax1.bar(x - w, demo_u, width=w, color="#94A3B8", label="Urbanomy (типовые демо-бенчмарки СПб, unlevered)", zorder=3)
    ax1.bar(x, okn_ur_u, width=w, color=CORAL, label="Urbanomy (реальные сметы ОКН, без льгот, unlevered)", zorder=3)
    ax1.bar(x + w, nir3_tv_u, width=w, color=TEAL, label="НИР 3 v2.2 (кредит + налоги + TV 15 г., levered)", zorder=3)
    ax1.axhline(0, color=NAVY, lw=0.9)

    for xi, dv, ov, nv in zip(x, demo_u, okn_ur_u, nir3_tv_u):
        ax1.text(xi - w, dv + (8 if dv >= 0 else -10), f"{dv:+.0f}", ha="center", va="bottom" if dv >= 0 else "top", fontsize=7.0, color=SLATE)
        ax1.text(xi, ov - 10, f"{ov:.0f}", ha="center", va="top", fontsize=7.0, color=CORAL, fontweight="bold")
        ax1.text(xi + w, nv - 10, f"{nv:.0f}", ha="center", va="top", fontsize=7.0, color=TEAL, fontweight="bold")

    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontsize=8.3)
    ax1.set_ylim(min(min(okn_ur_u), min(nir3_tv_u)) * 1.22, max(demo_u) * 1.38)
    ax1.set_ylabel("Удельный NPV, тыс. руб./м² общей площади")
    ax1.grid(axis="y", color=GRID_GRAY, ls="--", lw=0.6)
    ax1.set_axisbelow(True)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    fig.legend(
        handles=ax1.get_legend_handles_labels()[0],
        labels=ax1.get_legend_handles_labels()[1],
        loc="upper center", bbox_to_anchor=(0.33, 0.915), ncol=1,
        frameon=True, facecolor="white", edgecolor="#CBD5E1", fontsize=7.3,
    )
    ax1.set_title("Сравнение NPV: демо vs ОКН-модель (базы unlevered/levered)", fontsize=9.5, fontweight="bold", color=NAVY, pad=8)

    # Правая панель: рабочие места по SEREstimator (Urbanomy, офисная норма 18 м²/чел.)
    jmap = ser["jobs_by_pilot"]
    j_names = ["490: Челищева\n(7 352 м², BUSINESS)", "2110: Фаберже\n(2 143 м², BUSINESS)", "2200: Детский сад\n(654 м², BUSINESS)", "1574: Мессонье\n(431 м², BUSINESS)"]
    j_ids = ["490", "2110", "2200", "1574"]
    j_vals = [jmap.get(oid, 0) for oid in j_ids]
    y = np.arange(len(j_ids))[::-1]
    ax2.barh(y, j_vals, color=[BLUE, BLUE, BLUE, BLUE], height=0.62, zorder=3)
    for yi, v in zip(y, j_vals):
        lbl = f"{int(v)} раб. мест" if v > 0 else "0 (норма Urbanomy)"
        ax2.text(v + 8, yi, lbl, va="center", fontsize=8.1, color=NAVY)
    ax2.set_yticks(y)
    ax2.set_yticklabels(j_names, fontsize=8.0)
    ax2.set_xlim(0, max(j_vals) * 1.32)
    ax2.set_xlabel("Оценка постоянных рабочих мест, чел. (верхняя граница)")
    ax2.grid(axis="x", color=GRID_GRAY, ls="--", lw=0.6)
    ax2.set_axisbelow(True)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.set_title(f"Оценка мест (18 м²/чел., итого {int(ser['estimated_permanent_jobs'])})", fontsize=9.6, fontweight="bold", color=NAVY, pad=8)
    ax2.text(0.98, 0.05, f"Суммарные вложения\n(4 пилота): {ser['total_investment_need_mln']:,.0f} млн ₽\nОбщая площадь: {ser['total_built_area_sqm']:,.0f} м²".replace(",", " "),
             transform=ax2.transAxes, ha="right", va="bottom", fontsize=7.6,
             bbox=dict(boxstyle="round,pad=0.3", facecolor="#F8FAFC", edgecolor="#CBD5E1"))

    fig.subplots_adjust(left=0.075, right=0.975, top=0.77, bottom=0.17)
    fig.suptitle("Кросс-валидация алгоритма НИР 3 v2.2 с библиотекой Urbanomy (ИДУ ИТМО)",
                 fontsize=11.8, fontweight="bold", color=NAVY, y=0.96)
    fig.text(0.025, 0.02, "Источник: неагентные модули Urbanomy (InvestmentAttractivenessAnalyzer, SEREstimator; scripts/run_urbanomy_nir3.py), данные Петростата 2025 г.\nНИР 3 v2.2: физич. k_risk, проценты на стройку, перенос убытков (ст. 283 НК), порог 500 м² (ЗСПб № 684-96), ставка диск. 20%, индексация 4%/год.",
             fontsize=7.1, color=SLATE)

    out = FIG_DIR / "fig06_urbanomy_crosscheck_ser.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out


def main() -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    makers = [make_fig01, make_fig02, make_fig03, make_fig04, make_fig05, make_fig06]
    for fn in makers:
        out = fn()
        if out is not None:
            print(f"OK: {out.relative_to(ROOT)} ({out.stat().st_size // 1024} КБ)", flush=True)


if __name__ == "__main__":
    main()

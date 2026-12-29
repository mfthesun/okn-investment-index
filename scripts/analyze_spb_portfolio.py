"""Пространственная и статистическая диагностика портфеля ОКН СПб.

Поддерживает два преемственных среза (НИР 2 → НИР 3):
1) Базовый срез НИР 2 — data/raw/dataset.xlsx:
   - «Неуды» (156 ОКН СПб в неудовлетворительном состоянии);
   - «Наследие Дом РФ» (186 ОКН СПб на витрине).
2) Актуализированный срез НИР 3 (при наличии локальных файлов под .gitignore):
   - data/raw/nir3_kgiop_2026_12.xlsx («Неуды»: 173 ОКН, 106 колонок;
     лист «Переведены в Удовлетворительное»);
   - data/raw/nir3_domrf_2026_12.xlsx (198 ОКН, листы «Лист1» и «Документы»).

Поиск колонок выполняется по заголовкам, чтобы смещение индексов в 106-колоночной
форме КГИОП не искажало площади, кадастровые стоимости и собственность.
Персональные данные правообладателей и инвесторов в выходные файлы не пишутся.

Выход в results/ (пересчитываемые файлы под .gitignore):
- nir3_spb_156_classified.csv
- nir3_spb_district_stats.csv
- nir3_spb_173_classified.csv (при наличии среза 2026)
- nir3_spb_district_stats_2026.csv (при наличии среза 2026)
- nir3_spb_cohort_bridge.csv (мост преемственности НИР 2 → НИР 3)
- nir3_spb_portfolio_summary.json

Обезличенная компактная сводка для git и CI:
- data/reference/spb_portfolio_evolution.json
"""

from __future__ import annotations

import csv
import json
import math
import os
import re
from collections import Counter
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "data" / "raw" / "dataset.xlsx"
KGIOP_2026 = ROOT / "data" / "raw" / "nir3_kgiop_2026_12.xlsx"
DOMRF_2026 = ROOT / "data" / "raw" / "nir3_domrf_2026_12.xlsx"
EVOLUTION_JSON = ROOT / "data" / "reference" / "spb_portfolio_evolution.json"
DISTRICTS_JSON = ROOT / "data" / "reference" / "spb_districts_osm.json"
_env_arch = os.environ.get("NIR3_ARCHIVE_STATS_PATH", "")
ARCHIVE_STATS_PATH = Path(_env_arch) if _env_arch else Path("/home/mfthesun/Workspace/nir3_gdrive_2026-12-29/archive_toc_stats.json")
RESULTS = ROOT / "results"
PILOT_IDS = {"490", "1574", "2110", "2200"}
PILOT_EGROKN = {
    "490": "791410028760005",
    "1574": "781410071140005",
    "2110": "781711006530016",
    "2200": "782011329160125",
}

# Дворцовая площадь (ядро исторического центра СПб)
CENTER_LAT, CENTER_LON = 59.9390, 30.3159

# Справочник станций метро Санкт-Петербурга (основные вестибюли, WGS84; 73 станции, вкл. Горный институт 2024)
SPB_METRO = [
    ("Девяткино", 60.0502, 30.4430), ("Гражданский проспект", 60.0349, 30.4182),
    ("Академическая", 60.0128, 30.3960), ("Политехническая", 60.0089, 30.3709),
    ("Площадь Мужества", 59.9998, 30.3662), ("Лесная", 59.9849, 30.3442),
    ("Выборгская", 59.9709, 30.3474), ("Площадь Ленина", 59.9556, 30.3561),
    ("Чернышевская", 59.9445, 30.3599), ("Площадь Восстания", 59.9303, 30.3611),
    ("Владимирская", 59.9277, 30.3479), ("Пушкинская", 59.9207, 30.3296),
    ("Технологический институт", 59.9165, 30.3186), ("Балтийская", 59.9072, 30.2996),
    ("Нарвская", 59.9012, 30.2749), ("Кировский завод", 59.8797, 30.2619),
    ("Автово", 59.8673, 30.2613), ("Ленинский проспект", 59.8512, 30.2684),
    ("Проспект Ветеранов", 59.8421, 30.2506),
    ("Парнас", 60.0670, 30.3338), ("Проспект Просвещения", 60.0515, 30.3325),
    ("Озерки", 60.0371, 30.3215), ("Удельная", 60.0167, 30.3156),
    ("Пионерская", 60.0025, 30.2968), ("Чёрная речка", 59.9855, 30.3008),
    ("Петроградская", 59.9664, 30.3113), ("Горьковская", 59.9561, 30.3189),
    ("Невский проспект", 59.9354, 30.3271), ("Сенная площадь", 59.9271, 30.3203),
    ("Фрунзенская", 59.9063, 30.3175), ("Московские ворота", 59.8918, 30.3179),
    ("Электросила", 59.8792, 30.3187), ("Парк Победы", 59.8663, 30.3218),
    ("Московская", 59.8489, 30.3215), ("Звёздная", 59.8332, 30.3494),
    ("Купчино", 59.8298, 30.3757),
    ("Беговая", 59.9872, 30.2025), ("Зенит", 59.9722, 30.2116),
    ("Приморская", 59.9485, 30.2345), ("Василеостровская", 59.9426, 30.2783),
    ("Гостиный двор", 59.9340, 30.3334), ("Маяковская", 59.9314, 30.3547),
    ("Площадь Александра Невского", 59.9244, 30.3851), ("Елизаровская", 59.8967, 30.4237),
    ("Ломоносовская", 59.8773, 30.4417), ("Пролетарская", 59.8652, 30.4703),
    ("Обухово", 59.8487, 30.4577), ("Рыбацкое", 59.8310, 30.5013),
    ("Горный институт", 59.9324, 30.2610), ("Спасская", 59.9269, 30.3198),
    ("Достоевская", 59.9282, 30.3461), ("Лиговский проспект", 59.9208, 30.3551),
    ("Новочеркасская", 59.9291, 30.4119), ("Ладожская", 59.9324, 30.4393),
    ("Проспект Большевиков", 59.9198, 30.4668), ("Улица Дыбенко", 59.9074, 30.4833),
    ("Комендантский проспект", 60.0086, 30.2587), ("Старая Деревня", 59.9895, 30.2552),
    ("Крестовский остров", 59.9718, 30.2594), ("Чкаловская", 59.9610, 30.2920),
    ("Спортивная", 59.9520, 30.2907), ("Адмиралтейская", 59.9359, 30.3150),
    ("Садовая", 59.9267, 30.3173), ("Звенигородская", 59.9208, 30.3296),
    ("Обводный канал", 59.9147, 30.3482), ("Волковская", 59.8960, 30.3575),
    ("Бухарестская", 59.8838, 30.3688), ("Международная", 59.8702, 30.3793),
    ("Проспект Славы", 59.8569, 30.3955), ("Дунайская", 59.8398, 30.4109),
    ("Шушары", 59.8201, 30.4328),
]

SUBURB_TOKENS = [
    ("Кронштадтский", ["кронштадт"]),
    ("Курортный", ["сестрорецк", "зеленогорск", "белоостров", "солнечн", "репино", "комарово", "смолячково", "молодежн", "ушково", "серово", "дибуны"]),
    ("Пушкинский", ["г. пушкин", "г.пушкин", "пушкин,", "пушкин ", "г. павловск", "павловск,", "тярлево", "шушары"]),
    ("Петродворцовый", ["петергоф", "ломоносов", "стрельн"]),
    ("Колпинский", ["колпино", "металлострой", "понтонн", "саперн", "усть-ижора"]),
    ("Красносельский", ["красное село", "горелово", "дудергоф", "можайск", "скачки", "володарск"]),
]


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * r * math.asin(math.sqrt(a))


def parse_float(val) -> float | None:
    if val is None:
        return None
    s = str(val).strip().replace(" ", "").replace(",", ".")
    if not s or s.lower() in {"-", "—", "нет", "none", "н/д"}:
        return None
    try:
        v = float(s)
        return v if math.isfinite(v) else None
    except ValueError:
        m = re.search(r"-?\d+(?:\.\d+)?", s)
        return float(m.group(0)) if m else None


def parse_year(val) -> int | None:
    if val is None:
        return None
    m = re.search(r"\b(1[6-9]\d{2}|20[0-2]\d)\b", str(val))
    return int(m.group(1)) if m else None


def infer_epoch(year: int | None) -> str:
    if year is None:
        return "не указано"
    if year < 1800:
        return "XVIII в. и ранее"
    if year < 1850:
        return "1800–1849"
    if year < 1900:
        return "1850–1899"
    if year < 1918:
        return "1900–1917"
    if year < 1955:
        return "1918–1954"
    return "1955 и позднее"


_DISTRICTS_CACHE: list[tuple[str, list[tuple[tuple[float, float, float, float], list[list[list[float]]]]]]] | None = None


def _load_districts() -> list[tuple[str, list[tuple[tuple[float, float, float, float], list[list[list[float]]]]]]]:
    global _DISTRICTS_CACHE
    if _DISTRICTS_CACHE is not None:
        return _DISTRICTS_CACHE
    if not DISTRICTS_JSON.exists():
        _DISTRICTS_CACHE = []
        return _DISTRICTS_CACHE
    raw = json.loads(DISTRICTS_JSON.read_text(encoding="utf-8"))
    loaded = []
    for d in raw.get("districts", []):
        polys = []
        for rings in d.get("polygons", []):
            outer = rings[0]
            xs = [pt[0] for pt in outer]
            ys = [pt[1] for pt in outer]
            bbox = (min(xs), min(ys), max(xs), max(ys))
            polys.append((bbox, rings))
        loaded.append((d["name"], polys))
    _DISTRICTS_CACHE = loaded
    return _DISTRICTS_CACHE


def _point_in_ring(lon: float, lat: float, ring: list[list[float]]) -> bool:
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if ((yi > lat) != (yj > lat)) and (lon < (xj - xi) * (lat - yi) / (yj - yi) + xi):
            inside = not inside
        j = i
    return inside


def _point_in_district_polygons(lon: float, lat: float) -> str:
    for name, polys in _load_districts():
        for (minx, miny, maxx, maxy), rings in polys:
            if not (minx <= lon <= maxx and miny <= lat <= maxy):
                continue
            if _point_in_ring(lon, lat, rings[0]):
                if not any(_point_in_ring(lon, lat, hole) for hole in rings[1:]):
                    return name
    return ""


def _nearest_district_within_km(lon: float, lat: float, max_km: float = 0.3) -> str:
    best_name, best_d = "", max_km
    for name, polys in _load_districts():
        for (minx, miny, maxx, maxy), rings in polys:
            if lon < minx - 0.01 or lon > maxx + 0.01 or lat < miny - 0.005 or lat > maxy + 0.005:
                continue
            for vx, vy in rings[0]:
                d = haversine_km(lat, lon, vy, vx)
                if d < best_d:
                    best_d = d
                    best_name = name
    return best_name


def infer_district(address: str, lat: float | None, lon: float | None, name: str = "") -> str:
    # 1. Точный point-in-polygon по 18 полигонам районов СПб (OpenStreetMap admin_level=5)
    if lat is not None and lon is not None:
        exact = _point_in_district_polygons(lon, lat)
        if exact:
            return exact
        # 2. Ближайший полигон в радиусе 300 м (набережные/опоры/прибрежные участки)
        near = _nearest_district_within_km(lon, lat, max_km=0.3)
        if near:
            return near

    # 3. Адресный fallback (для морских фортов вне береговой линии или отсутствующих координат)
    low = f"{address} {name}".lower()
    for dist_name, tokens in SUBURB_TOKENS:
        if any(t in low for t in tokens):
            return dist_name
    if any(t in low for t in ["левашово", "парголово", "шувалово", "озерки", "большой сампсониевск", "лесной пр", "сампсониевск"]):
        return "Выборгский"
    if any(t in low for t in ["лисий нос", "лахта", "ольгино"]):
        return "Приморский"
    if any(t in low for t in ["апраксин двор", "мариинского рынка", "конюшенн", "литейный", "невский", "шпалерная", "евгеньевская", "садовая улица, дом 28-30"]):
        return "Центральный"
    if any(t in low for t in ["арсенальная наб"]):
        return "Калининский"
    if any(t in low for t in ["каменный остров", "елагин", "крестовский", "петроградск", "каменноостровск", "красного курсанта", "петровский пр"]):
        return "Петроградский"
    if any(t in low for t in ["в.о.", "васильевск", "кожевенная", "лейтенанта шмидта", "университетск"]):
        return "Василеостровский"
    if any(t in low for t in ["вознесенск", "англииск", "английск", "галерн", "якубовича", "обводного наб. канала, 116"]):
        return "Адмиралтейский"
    return "не определён"


def infer_zone(lat: float | None, lon: float | None, district: str) -> str:
    if district in {"Кронштадтский", "Курортный", "Пушкинский", "Петродворцовый", "Колпинский", "Красносельский"}:
        return "suburb_periphery"
    if lat is None or lon is None:
        return "unknown"
    d_center = haversine_km(lat, lon, CENTER_LAT, CENTER_LON)
    if d_center <= 3.5 and district in {"Центральный", "Адмиралтейский", "Петроградский", "Василеостровский"}:
        return "historic_center"
    if d_center <= 12.0:
        return "city_middle"
    return "suburb_periphery"


def nearest_metro(lat: float, lon: float) -> tuple[str, float]:
    best_name, best_d = "", math.inf
    for mname, mlat, mlon in SPB_METRO:
        d = haversine_km(lat, lon, mlat, mlon)
        if d < best_d:
            best_name, best_d = mname, d
    return best_name, round(best_d, 2)


def norm_text(v) -> str:
    if v is None:
        return ""
    return re.sub(r"\s+", " ", str(v).strip())


def find_col(hdr: list[str], *substrings: str, exact: bool = False, exclude: tuple[str, ...] = ()) -> int | None:
    """Находит индекс колонки по заголовку (без чувствительности к регистру и переносам)."""
    low_hdr = [norm_text(h).lower() for h in hdr]
    for sub in substrings:
        sub_low = sub.lower()
        for i, h in enumerate(low_hdr):
            if not h:
                continue
            if exclude and any(ex.lower() in h for ex in exclude):
                continue
            if exact and h == sub_low:
                return i
            if not exact and sub_low in h:
                return i
    return None


def safe_get(row: tuple, idx: int | None):
    if idx is None or idx >= len(row):
        return None
    return row[idx]


def format_date_str(v) -> str:
    if v is None:
        return ""
    if hasattr(v, "strftime"):
        return v.strftime("%Y-%m-%d")
    s = norm_text(v)
    if re.match(r"^\d{4}-\d{2}-\d{2}", s):
        return s[:10]
    if re.match(r"^\d{2}\.\d{2}\.\d{4}", s):
        return s[:10]
    return s


def is_filled(v) -> bool:
    if v is None:
        return False
    s = str(v).strip().lower()
    return s not in {"", "-", "—", "none", "н/д", "нет данных", "отсутствует"}


def analyze_neudy(ws, cohort_map: dict[str, str] | None = None, base_ids: set[str] | None = None, base_headers: set[str] | None = None) -> tuple[list[dict], dict]:
    rows = list(ws.iter_rows(values_only=True))
    hdr = [norm_text(h) for h in rows[0]]

    i_num = find_col(hdr, "№ п/п")
    i_egr = find_col(hdr, "егрокн")
    i_kid = find_col(hdr, "уникальный номер окн")
    i_name = find_col(hdr, "наименование окн")
    i_lat = find_col(hdr, "широта")
    i_lon = find_col(hdr, "долгота")
    i_addr_npa = find_col(hdr, "адрес нпа")
    i_addr_kzr = find_col(hdr, "адрес кзр")
    i_cat = find_col(hdr, "категория", exact=True)
    i_kind = find_col(hdr, "вид объекта", exact=True)
    i_year = find_col(hdr, "дата создания окн")
    i_cond = find_col(hdr, "состояние окн")
    i_ats = find_col(hdr, "дата составления акта технического состояния")
    i_neud_dt = find_col(hdr, "дата решения (акта) об отнесении")
    i_po = find_col(hdr, "наличие утвержденного предмета охраны")
    i_pg = find_col(hdr, "наличие утвержденных границ территории")
    i_oo = find_col(hdr, "наличие охранного обязательства")
    i_own = find_col(hdr, "вид собственности")
    i_cad_bld = find_col(hdr, "кадастровая стоимость здания")
    i_area_bld = find_col(hdr, "площадь (кв.м)", exact=True)
    if i_area_bld is None:
        i_area_bld = find_col(hdr, "площадь (кв.м)", exclude=("зу", "увеличение"))
    i_plot_sqm = find_col(hdr, "площадь зу")
    i_cad_plot = find_col(hdr, "кадастровая стоимость земельного участка")
    i_vri = find_col(hdr, "ври зу", exact=True)
    i_hist = find_col(hdr, "исторического поселения")

    valid_rows: list[tuple] = []
    for r in rows[1:]:
        if not r:
            continue
        kid = norm_text(safe_get(r, i_kid))
        cond = norm_text(safe_get(r, i_cond)).lower()
        if not kid and cond != "неуд":
            continue
        if base_ids is not None and not kid:
            continue
        if i_num is not None and not kid and safe_get(r, i_num) is None:
            continue
        valid_rows.append(r)

    items: list[dict] = []
    cat_counter = Counter()
    kind_counter = Counter()
    epoch_counter = Counter()
    zone_counter = Counter()
    dist_counter = Counter()
    own_counter = Counter()
    metro_dist_buckets = Counter()
    hist_settlement_counter = Counter()

    for r in valid_rows:
        kgiop_id = norm_text(safe_get(r, i_kid))
        egrokn = norm_text(safe_get(r, i_egr))
        name = norm_text(safe_get(r, i_name))
        lat = parse_float(safe_get(r, i_lat))
        lon = parse_float(safe_get(r, i_lon))
        addr = norm_text(safe_get(r, i_addr_npa) or safe_get(r, i_addr_kzr))
        cat_raw = norm_text(safe_get(r, i_cat)).lower()
        if "федерал" in cat_raw:
            cat = "Федеральный"
        elif "регионал" in cat_raw:
            cat = "Региональный"
        elif "муницип" in cat_raw:
            cat = "Муниципальный"
        elif "выявлен" in cat_raw:
            cat = "Выявленный"
        else:
            cat = "Не указана"
        kind = norm_text(safe_get(r, i_kind)) or "Не указан"
        year = parse_year(safe_get(r, i_year))
        epoch = infer_epoch(year)
        district = infer_district(addr, lat, lon, name)
        zone = infer_zone(lat, lon, district)
        hist_flag = norm_text(safe_get(r, i_hist)).lower() or "не указано"

        own_raw = norm_text(safe_get(r, i_own)).lower()
        if "частн" in own_raw:
            own = "Частная"
        elif "федерал" in own_raw:
            own = "Федеральная"
        elif "регионал" in own_raw or "субъект" in own_raw or "санкт-петербург" in own_raw or "город" in own_raw:
            own = "Региональная (СПб)"
        elif "муницип" in own_raw:
            own = "Муниципальная"
        elif "долев" in own_raw or "смешан" in own_raw:
            own = "Долевая / смешанная"
        elif not own_raw:
            own = "Не указана"
        else:
            own = "Иная"

        metro_name, metro_km = ("", None)
        if lat is not None and lon is not None:
            metro_name, metro_km = nearest_metro(lat, lon)
            if metro_km <= 0.8:
                metro_dist_buckets["≤ 0,8 км (~10 мин)"] += 1
            elif metro_km <= 1.5:
                metro_dist_buckets["0,8–1,5 км (~10–20 мин)"] += 1
            elif metro_km <= 3.0:
                metro_dist_buckets["1,5–3,0 км (~20–40 мин)"] += 1
            else:
                metro_dist_buckets["> 3,0 км (вне пешей зоны)"] += 1

        area_sqm = parse_float(safe_get(r, i_area_bld))
        plot_sqm = parse_float(safe_get(r, i_plot_sqm))
        cad_bld = parse_float(safe_get(r, i_cad_bld))
        cad_plot = parse_float(safe_get(r, i_cad_plot))
        neud_date = format_date_str(safe_get(r, i_neud_dt))

        cohort = "база НИР 2"
        if base_ids is not None:
            cohort = "НИР 2 → НИР 3" if kgiop_id in base_ids else "новый (авг–дек 2026)"
        elif cohort_map and kgiop_id in cohort_map:
            cohort = cohort_map[kgiop_id]

        cat_counter[cat] += 1
        kind_counter[kind] += 1
        epoch_counter[epoch] += 1
        zone_counter[zone] += 1
        dist_counter[district] += 1
        own_counter[own] += 1
        hist_settlement_counter[hist_flag] += 1

        item = {
            "kgiop_id": kgiop_id,
            "egrokn": egrokn,
            "name": name,
            "address": addr,
            "district": district,
            "urban_zone": zone,
            "category": cat,
            "kind": kind,
            "year_created": year if year is not None else "",
            "epoch": epoch,
            "ownership": own,
            "lat": round(lat, 6) if lat is not None else "",
            "lon": round(lon, 6) if lon is not None else "",
            "nearest_metro": metro_name,
            "metro_straight_km": metro_km if metro_km is not None else "",
            "area_sqm": area_sqm if area_sqm is not None else "",
            "plot_sqm": plot_sqm if plot_sqm is not None else "",
            "cadastral_building_rub": cad_bld if cad_bld is not None else "",
            "cadastral_plot_rub": cad_plot if cad_plot is not None else "",
            "is_pilot": "да" if kgiop_id in PILOT_IDS else "нет",
            "in_hist_settlement": hist_flag,
        }
        if base_ids is not None:
            item["neud_date"] = neud_date
            item["cohort"] = cohort
        items.append(item)

    n = len(items)
    key_fields = [
        ("Координаты", lambda r: parse_float(safe_get(r, i_lat)) is not None and parse_float(safe_get(r, i_lon)) is not None),
        ("Акт тех. состояния (дата)", lambda r: is_filled(safe_get(r, i_ats))),
        ("Акт отнесения к неуд. (дата)", lambda r: is_filled(safe_get(r, i_neud_dt))),
        ("Предмет охраны", lambda r: is_filled(safe_get(r, i_po))),
        ("Границы территории", lambda r: is_filled(safe_get(r, i_pg))),
        ("Охранное обязательство", lambda r: is_filled(safe_get(r, i_oo))),
        ("Вид собственности", lambda r: is_filled(safe_get(r, i_own))),
        ("Площадь здания (ЕГРН)", lambda r: parse_float(safe_get(r, i_area_bld)) is not None),
        ("Кадастровая стоимость здания", lambda r: parse_float(safe_get(r, i_cad_bld)) is not None),
        ("Площадь ЗУ (ЕГРН)", lambda r: parse_float(safe_get(r, i_plot_sqm)) is not None),
        ("Кадастровая стоимость ЗУ", lambda r: parse_float(safe_get(r, i_cad_plot)) is not None),
        ("ВРИ ЗУ", lambda r: is_filled(safe_get(r, i_vri))),
    ]
    completeness = {}
    for label, fn in key_fields:
        cnt = sum(1 for r in valid_rows if fn(r))
        completeness[label] = {"filled": cnt, "total": n, "pct": round(cnt * 100.0 / n, 1)}

    # Проверка новых аналитических/инфраструктурных/рыночных колонок строго по заголовкам относительно НИР 2
    empty_template_cols = 0
    new_cols_checked = 0
    if base_headers is not None:
        for idx, h in enumerate(hdr):
            if not h or h.lower() in base_headers:
                continue
            new_cols_checked += 1
            if not any(is_filled(safe_get(r, idx)) for r in valid_rows):
                empty_template_cols += 1

    summary = {
        "total_objects": n,
        "columns_total": len(hdr),
        "with_coordinates": sum(1 for x in items if x["lat"] != ""),
        "by_category": dict(cat_counter.most_common()),
        "by_kind": dict(kind_counter.most_common()),
        "by_epoch": dict(epoch_counter.most_common()),
        "by_zone": dict(zone_counter.most_common()),
        "by_district": dict(dist_counter.most_common()),
        "by_ownership": dict(own_counter.most_common()),
        "by_metro_distance_bucket": dict(metro_dist_buckets),
        "in_historical_settlement_raw": dict(hist_settlement_counter.most_common()),
        "completeness": completeness,
    }
    if new_cols_checked:
        summary["new_template_columns_audit"] = {
            "checked": new_cols_checked,
            "completely_empty": empty_template_cols,
            "fill_rate_pct": round((new_cols_checked - empty_template_cols) * 100.0 / new_cols_checked, 1),
        }
    return items, summary


def analyze_domrf(ws) -> dict:
    rows = list(ws.iter_rows(values_only=True))
    hdr = rows[0]
    valid = [r for r in rows[1:] if r and r[0] is not None]
    n = len(valid)
    idx_map = {str(h).strip(): i for i, h in enumerate(hdr) if h is not None}

    def filled_pct(col_name: str) -> dict:
        i = idx_map.get(col_name)
        if i is None:
            return {"filled": 0, "total": n, "pct": 0.0}
        cnt = sum(1 for r in valid if i < len(r) and is_filled(r[i]))
        return {"filled": cnt, "total": n, "pct": round(cnt * 100.0 / n, 1)}

    check_cols = [
        "ЕГРОКН", "Неуд", "Фотофиксация", "Акт неуд", "Акт тех состояния",
        "Историческая справка", "Предмет Охраны", "Охр. Обязат.",
        "Паспорт объекта", "План границ", "Координаты: широта",
        "Общая площадь ОКН", "Назначение объекта", "Правообладатель",
        "Статус реализации", "Фактическое использование",
    ]
    comp = {c: filled_pct(c) for c in check_cols}

    def dist(col_name: str) -> dict:
        i = idx_map.get(col_name)
        if i is None:
            return {}
        cnt = Counter(str(r[i]).strip() if (i < len(r) and is_filled(r[i])) else "не указано" for r in valid)
        return dict(cnt.most_common())

    return {
        "total_objects": n,
        "columns_total": len(hdr),
        "completeness": comp,
        "by_portal_status": dist("Статус"),
        "by_realization_status": dist("Статус реализации"),
        "by_neud_flag": dist("Неуд"),
        "by_category": dist("Категория объекта"),
    }


def analyze_domrf_2026(wb) -> tuple[dict, dict]:
    """Разбор выгрузки ЛК наследие.дом.рф от 29.12.2026 (листы Лист1 и Документы).
    Строго без сохранения/вывода ФИО, ИНН, КПП, телефонов и email инвесторов."""
    ws = wb["Лист1"]
    rows = list(ws.iter_rows(values_only=True))
    hdr = [norm_text(h) for h in rows[0]]
    data = [r for r in rows[2:] if r and r[0] is not None and norm_text(r[0]) != ""]
    n = len(data)

    def dist_idx(idx: int | None) -> dict:
        if idx is None:
            return {}
        cnt = Counter(norm_text(safe_get(r, idx)) if is_filled(safe_get(r, idx)) else "пусто" for r in data)
        return dict(cnt.most_common())

    def filled_idx(idx: int | None) -> dict:
        if idx is None:
            return {"filled": 0, "total": n, "pct": 0.0}
        cnt = sum(1 for r in data if is_filled(safe_get(r, idx)))
        return {"filled": cnt, "total": n, "pct": round(cnt * 100.0 / n, 1)}

    i_id = 0
    i_status = find_col(hdr, "статус", exact=True)
    i_egr = find_col(hdr, "егрокн")
    i_name = find_col(hdr, "название объекта")
    i_cat = find_col(hdr, "категория объекта")
    i_real = find_col(hdr, "статус реализации")
    i_agent = find_col(hdr, "в агентировании")
    i_area = find_col(hdr, "общая площадь окн")
    i_own = find_col(hdr, "вид собственности")
    i_rest_st = find_col(hdr, "статус восстановления")
    i_pd_due = find_col(hdr, "срок разработки пд")
    i_work_due = find_col(hdr, "срок проведения работ")
    i_1000 = find_col(hdr, "программа 1000 окн")
    i_pref = find_col(hdr, "льготным кредитованием")

    # Подзаголовки торгов (row 1): не читаем ФИО/ИНН/телефон/email!
    sub = [norm_text(h) for h in rows[1]]
    i_form = find_col(sub, "форма торгов")
    i_start_price = find_col(sub, "начальная цена")
    i_torgi_date = find_col(sub, "дата проведения торгов")
    i_torgi_status = find_col(sub, "статус торгов")
    i_inv_status = find_col(sub, "статус инвестора")
    i_inv_pd_due = find_col(sub, "максимальный срок разработки пд")
    i_inv_work_due = find_col(sub, "максимальный срок восстановления")
    i_final_price = find_col(sub, "итоговая цена")

    # Инженерные коммуникации
    utilities = {}
    for col_name in ("Электроснабжение", "Водоснабжение", "Водоотведение", "Отопление", "Газоснабжение"):
        idx = find_col(hdr, col_name, exact=True)
        utilities[col_name] = dist_idx(idx)

    # Обезличенная сводка итоговых цен торгов (тыс. руб./м²)
    final_prices_rub_per_sqm_k = []
    final_low = []
    final_market = []
    for r in data:
        p = parse_float(safe_get(r, i_final_price))
        s = parse_float(safe_get(r, i_area))
        if p is not None and s is not None and s > 0:
            ppm = round(p / s / 1000.0, 2)
            final_prices_rub_per_sqm_k.append(ppm)
            if ppm < 10.0:
                final_low.append(ppm)
            else:
                final_market.append(ppm)

    # Объекты на льготном кредитовании (только ID, ЕГРОКН, название, площадь, сроки)
    pref_credit_objs = []
    for r in data:
        if norm_text(safe_get(r, i_pref)).lower() == "да":
            pref_credit_objs.append({
                "domrf_id": norm_text(safe_get(r, i_id)).removesuffix(".0"),
                "egrokn": norm_text(safe_get(r, i_egr)),
                "name": norm_text(safe_get(r, i_name)),
                "area_sqm": parse_float(safe_get(r, i_area)),
                "program_1000_okn": norm_text(safe_get(r, i_1000)),
                "restoration_status": norm_text(safe_get(r, i_rest_st)),
            })

    # Документы (лист «Документы»)
    docs_completeness = {}
    if "Документы" in wb.sheetnames:
        drows = list(wb["Документы"].iter_rows(values_only=True))
        dhdr = [norm_text(h) for h in drows[0]]
        ddata = [r for r in drows[1:] if r and r[0] is not None]
        for idx in range(9, len(dhdr)):
            if not dhdr[idx]:
                continue
            yes = sum(1 for r in ddata if norm_text(safe_get(r, idx)).lower() == "да")
            docs_completeness[dhdr[idx]] = {
                "filled": yes,
                "total": len(ddata),
                "pct": round(yes * 100.0 / len(ddata), 1),
            }

    # Ретроспективный рыночный статус 4 пилотов (СТРОГО без ФИО/ИНН/контактов инвестора)
    egr_to_pilot = {egr: pid for pid, egr in PILOT_EGROKN.items()}
    pilots_market = {}
    for r in data:
        egr = norm_text(safe_get(r, i_egr))
        if egr in egr_to_pilot:
            pid = egr_to_pilot[egr]
            pilots_market[pid] = {
                "kgiop_id": pid,
                "domrf_id": norm_text(safe_get(r, i_id)).removesuffix(".0"),
                "egrokn": egr,
                "name": norm_text(safe_get(r, i_name)),
                "portal_status": norm_text(safe_get(r, i_status)),
                "realization_status": norm_text(safe_get(r, i_real)),
                "restoration_status": norm_text(safe_get(r, i_rest_st)),
                "in_domrf_agency": norm_text(safe_get(r, i_agent)),
                "program_1000_okn": norm_text(safe_get(r, i_1000)),
                "preferential_credit": norm_text(safe_get(r, i_pref)),
                "ownership": norm_text(safe_get(r, i_own)),
                "auction_form": norm_text(safe_get(r, i_form)) or None,
                "auction_date": format_date_str(safe_get(r, i_torgi_date)) or None,
                "auction_status": norm_text(safe_get(r, i_torgi_status)) or None,
                "start_price_rub": parse_float(safe_get(r, i_start_price)),
                "final_price_rub": parse_float(safe_get(r, i_final_price)),
                "investor_role": norm_text(safe_get(r, i_inv_status)) or None,
            }

    domrf_summary = {
        "total_objects": n,
        "columns_total": len(hdr),
        "by_portal_status": dist_idx(i_status),
        "by_realization_status": dist_idx(i_real),
        "by_restoration_status": dist_idx(i_rest_st),
        "by_category": dist_idx(i_cat),
        "by_agency": dist_idx(i_agent),
        "by_program_1000_okn": dist_idx(i_1000),
        "by_preferential_credit": dist_idx(i_pref),
        "preferential_credit_objects": pref_credit_objs,
        "by_auction_form": dist_idx(i_form),
        "by_auction_status": dist_idx(i_torgi_status),
        "by_investor_role": dist_idx(i_inv_status),
        "fields_completeness": {
            "Общая площадь ОКН": filled_idx(i_area),
            "Начальная цена торгов": filled_idx(i_start_price),
            "Итоговая цена торгов": filled_idx(i_final_price),
            "Дата торгов": filled_idx(i_torgi_date),
            "Макс. срок разработки ПД (блок Инвестор)": filled_idx(i_inv_pd_due),
            "Макс. срок восстановления (блок Инвестор)": filled_idx(i_inv_work_due),
            "Срок разработки ПД (общ. колонка)": filled_idx(i_pd_due),
            "Срок проведения работ (общ. колонка)": filled_idx(i_work_due),
        },
        "utilities": utilities,
        "final_auction_prices_summary": {
            "count": len(final_prices_rub_per_sqm_k),
            "concessional_under_10k_count": len(final_low),
            "concessional_range_k_rub_sqm": [min(final_low), max(final_low)] if final_low else [],
            "market_10k_plus_count": len(final_market),
            "market_range_k_rub_sqm": [min(final_market), max(final_market)] if final_market else [],
        },
        "documents_completeness": docs_completeness,
    }
    return domrf_summary, pilots_market


def write_district_stats(path: Path, items: list[dict], summary: dict, base_by_district: dict[str, int] | None = None) -> list[dict]:
    rows_out = []
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh, delimiter=";")
        if base_by_district is None:
            w.writerow(["Район СПб", "Всего неудов", "Доля, %", "Федеральные", "Региональные", "Истор. центр", "Срединный пояс", "Пригород"])
        else:
            w.writerow(["Район СПб", "Всего НИР 2", "Всего дек. 2026", "Дельта", "Доля, %", "Федеральные", "Региональные", "Истор. центр", "Срединный пояс", "Пригород"])
        for dist_name, count in summary["by_district"].items():
            sub = [x for x in items if x["district"] == dist_name]
            fed = sum(1 for x in sub if x["category"] == "Федеральный")
            reg = sum(1 for x in sub if x["category"] == "Региональный")
            hist = sum(1 for x in sub if x["urban_zone"] == "historic_center")
            mid = sum(1 for x in sub if x["urban_zone"] == "city_middle")
            per = sum(1 for x in sub if x["urban_zone"] == "suburb_periphery")
            pct = round(count * 100.0 / summary["total_objects"], 1)
            if base_by_district is None:
                w.writerow([dist_name, count, pct, fed, reg, hist, mid, per])
            else:
                b_cnt = base_by_district.get(dist_name, 0)
                delta = count - b_cnt
                w.writerow([dist_name, b_cnt, count, delta, pct, fed, reg, hist, mid, per])
                rows_out.append({
                    "district": dist_name,
                    "nir2_count": b_cnt,
                    "nir3_2026_count": count,
                    "delta": delta,
                    "share_pct": pct,
                })
    return rows_out


def main() -> None:
    RESULTS.mkdir(exist_ok=True)
    wb_base = openpyxl.load_workbook(DATASET, read_only=True, data_only=True)
    neudy_items, neudy_summary = analyze_neudy(wb_base["Неуды"])
    domrf_summary = analyze_domrf(wb_base["Наследие Дом РФ"])

    # CSV всех 156 объектов (базовый срез НИР 2)
    with open(RESULTS / "nir3_spb_156_classified.csv", "w", encoding="utf-8-sig", newline="") as fh:
        cols = list(neudy_items[0].keys())
        w = csv.DictWriter(fh, fieldnames=cols, delimiter=";")
        w.writeheader()
        w.writerows(neudy_items)

    write_district_stats(RESULTS / "nir3_spb_district_stats.csv", neudy_items, neudy_summary)

    summary: dict = {
        "source": "data/raw/dataset.xlsx (листы «Неуды» и «Наследие Дом РФ»)",
        "neudy_156": neudy_summary,
        "domrf_186": domrf_summary,
    }

    print(f"[НИР 2] Неуды: {neudy_summary['total_objects']} объектов, с координатами: {neudy_summary['with_coordinates']}")
    print("  По зонам:", neudy_summary["by_zone"])
    print(f"[НИР 2] Наследие Дом РФ: {domrf_summary['total_objects']} объектов")

    # Актуализированный срез НИР 3 (29.12.2026), если локальные файлы присутствуют
    if KGIOP_2026.exists() and DOMRF_2026.exists():
        base_by_id = {x["kgiop_id"]: x for x in neudy_items if x["kgiop_id"]}
        base_ids = set(base_by_id)

        wb_k26 = openpyxl.load_workbook(KGIOP_2026, read_only=True, data_only=True)
        base_hdr_set = {
            norm_text(h).lower()
            for h in next(wb_base["Неуды"].iter_rows(values_only=True))
            if norm_text(h)
        }
        neudy26_items, neudy26_summary = analyze_neudy(
            wb_k26["Неуды"], base_ids=base_ids, base_headers=base_hdr_set
        )
        new_by_id = {x["kgiop_id"]: x for x in neudy26_items if x["kgiop_id"]}
        new_ids = set(new_by_id)

        # Проверка листа «Переведены в Удовлетворительное»
        moved_to_sat = []
        if "Переведены в Удовлетворительное" in wb_k26.sheetnames:
            srows = list(wb_k26["Переведены в Удовлетворительное"].iter_rows(values_only=True))
            shdr = [norm_text(h) for h in srows[0]]
            skid = find_col(shdr, "уникальный номер окн")
            sname = find_col(shdr, "наименование окн")
            saddr = find_col(shdr, "адрес нпа")
            for r in srows[1:]:
                if r and norm_text(safe_get(r, skid)):
                    moved_to_sat.append({
                        "kgiop_id": norm_text(safe_get(r, skid)),
                        "name": norm_text(safe_get(r, sname)),
                        "address": norm_text(safe_get(r, saddr)),
                        "was_in_nir2": norm_text(safe_get(r, skid)) in base_ids,
                    })

        common_ids = sorted(base_ids & new_ids)
        added_ids = sorted(new_ids - base_ids)
        removed_ids = sorted(base_ids - new_ids)

        # Сохранение 173 классифицированных объектов (без ПДн)
        with open(RESULTS / "nir3_spb_173_classified.csv", "w", encoding="utf-8-sig", newline="") as fh:
            cols = list(neudy26_items[0].keys())
            w = csv.DictWriter(fh, fieldnames=cols, delimiter=";")
            w.writeheader()
            w.writerows(neudy26_items)

        district_evolution = write_district_stats(
            RESULTS / "nir3_spb_district_stats_2026.csv",
            neudy26_items,
            neudy26_summary,
            base_by_district=neudy_summary["by_district"],
        )

        # Мост преемственности НИР 2 → НИР 3
        bridge_rows = []
        for kid in common_ids:
            it = new_by_id[kid]
            bridge_rows.append({"kgiop_id": kid, "status": "common", "name": it["name"], "district": it["district"], "neud_date": it["neud_date"], "note": "НИР 2 → НИР 3"})
        for kid in added_ids:
            it = new_by_id[kid]
            bridge_rows.append({"kgiop_id": kid, "status": "added_2026", "name": it["name"], "district": it["district"], "neud_date": it["neud_date"], "note": "новый акт авг–дек 2026"})
        for kid in removed_ids:
            it = base_by_id[kid]
            moved_flag = any(m["kgiop_id"] == kid for m in moved_to_sat)
            bridge_rows.append({
                "kgiop_id": kid,
                "status": "removed_2026",
                "name": it["name"],
                "district": it["district"],
                "neud_date": "",
                "note": "переведён в удовлетворительное" if moved_flag else "выбыл из реестра неудов",
            })

        with open(RESULTS / "nir3_spb_cohort_bridge.csv", "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=["kgiop_id", "status", "name", "district", "neud_date", "note"], delimiter=";")
            w.writeheader()
            w.writerows(bridge_rows)

        cohort_bridge = {
            "nir2_total": len(base_ids),
            "nir3_2026_total": len(new_ids),
            "common_count": len(common_ids),
            "retention_pct": round(len(common_ids) * 100.0 / len(base_ids), 1),
            "added_count": len(added_ids),
            "removed_count": len(removed_ids),
            "added_ids": added_ids,
            "removed_objects": [
                {"kgiop_id": k, "name": base_by_id[k]["name"], "district": base_by_id[k]["district"]}
                for k in removed_ids
            ],
            "moved_to_satisfactory_sheet": moved_to_sat,
        }

        wb_d26 = openpyxl.load_workbook(DOMRF_2026, read_only=True, data_only=True)
        domrf26_summary, pilots_market_2026 = analyze_domrf_2026(wb_d26)

        archive_audit = None
        if ARCHIVE_STATS_PATH.exists():
            raw_arch = json.loads(ARCHIVE_STATS_PATH.read_text(encoding="utf-8"))
            archive_audit = {
                "archive_name": raw_arch["archive_name"],
                "neudy_folders_total": raw_arch["neudy_folders_total"],
                "inye_folders_total": raw_arch["inye_folders_total"],
                "completeness": raw_arch["completeness"],
            }
            if "pilots_pdf_text_layer_chars" in raw_arch:
                archive_audit["pilots_pdf_text_layer_chars"] = raw_arch["pilots_pdf_text_layer_chars"]
        elif EVOLUTION_JSON.exists():
            # Не затираем ранее сохранённый внешний аудит при запуске на другой машине
            prev_evo = json.loads(EVOLUTION_JSON.read_text(encoding="utf-8"))
            archive_audit = prev_evo.get("archive_audit_2026")

        summary["neudy_173_2026"] = neudy26_summary
        summary["domrf_198_2026"] = domrf26_summary
        summary["cohort_bridge"] = cohort_bridge
        summary["pilots_market_2026"] = pilots_market_2026
        if archive_audit:
            summary["archive_audit_2026"] = archive_audit

        # Обезличенная компактная сводка для git и CI (без ПДн!)
        evolution = {
            "schema_version": "1.0",
            "cutoff_nir2": "data/raw/dataset.xlsx (срез НИР 2)",
            "cutoff_nir3": "2026-12-29 (КГИОП 23.12.2026 + ЛК наследие.дом.рф 29.12.2026)",
            "kgiop_continuity": cohort_bridge,
            "kgiop_nir2": {
                "total": neudy_summary["total_objects"],
                "columns_total": neudy_summary["columns_total"],
                "by_category": neudy_summary["by_category"],
                "by_zone": neudy_summary["by_zone"],
                "by_metro_distance_bucket": neudy_summary["by_metro_distance_bucket"],
            },
            "kgiop_nir3_2026": {
                "total": neudy26_summary["total_objects"],
                "columns_total": neudy26_summary["columns_total"],
                "by_category": neudy26_summary["by_category"],
                "by_zone": neudy26_summary["by_zone"],
                "by_metro_distance_bucket": neudy26_summary["by_metro_distance_bucket"],
                "new_template_columns_audit": neudy26_summary.get("new_template_columns_audit"),
                "completeness": neudy26_summary["completeness"],
            },
            "district_evolution": district_evolution,
            "domrf_nir2": {
                "total": domrf_summary["total_objects"],
                "published": domrf_summary["by_portal_status"].get("Опубликован", 0),
                "investor_found": domrf_summary["by_realization_status"].get("Инвестор найден", 0),
                "passport_filled_pct": domrf_summary["completeness"]["Паспорт объекта"]["pct"],
            },
            "domrf_nir3_2026": {
                "total": domrf26_summary["total_objects"],
                "by_portal_status": domrf26_summary["by_portal_status"],
                "by_realization_status": domrf26_summary["by_realization_status"],
                "by_restoration_status": domrf26_summary["by_restoration_status"],
                "by_program_1000_okn": domrf26_summary["by_program_1000_okn"],
                "by_preferential_credit": domrf26_summary["by_preferential_credit"],
                "preferential_credit_objects": domrf26_summary["preferential_credit_objects"],
                "fields_completeness": domrf26_summary["fields_completeness"],
                "documents_completeness": domrf26_summary["documents_completeness"],
                "final_auction_prices_summary": domrf26_summary["final_auction_prices_summary"],
            },
            "pilots_market_2026": pilots_market_2026,
            "archive_audit_2026": archive_audit,
        }
        EVOLUTION_JSON.parent.mkdir(parents=True, exist_ok=True)
        EVOLUTION_JSON.write_text(json.dumps(evolution, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        print(f"\n[НИР 3 / дек. 2026] КГИОП Неуды: {neudy26_summary['total_objects']} (общих {len(common_ids)}, +{len(added_ids)}, -{len(removed_ids)})")
        print("  По зонам 2026:", neudy26_summary["by_zone"])
        print("  Дистанция до метро 2026:", neudy26_summary["by_metro_distance_bucket"])
        print("  Новые пустые колонки:", neudy26_summary.get("new_template_columns_audit"))
        print(f"[НИР 3 / дек. 2026] Наследие Дом РФ: {domrf26_summary['total_objects']} объектов")
        print("  Статус публикации:", domrf26_summary["by_portal_status"])
        print("  Статус реализации:", domrf26_summary["by_realization_status"])
        print("  Льготное кредитование:", domrf26_summary["by_preferential_credit"])
        print(f"  Сводка сохранена: {EVOLUTION_JSON.relative_to(ROOT)}")

    (RESULTS / "nir3_spb_portfolio_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()

"""Пространственная и статистическая диагностика портфеля ОКН СПб (dataset.xlsx).

Анализирует два листа исходной выгрузки data/raw/dataset.xlsx:
1) «Неуды» (156 ОКН СПб в неудовлетворительном состоянии):
   - распределение по категориям значения, видам ОКН, эпохам, районам и 3 зонам СПб;
   - расстояние до ближайшей станции метрополитена СПб (включая «Горный институт»);
   - заполненность ключевых реестровых и кадастровых полей.
2) «Наследие Дом РФ» (186 ОКН СПб на витрине):
   - аудит полноты карточек (флаги Неуд, Акт неуд, АТС, Предмет охраны,
     Охранное обязательство, Паспорт объекта, План границ, Площадь, Правообладатель);
   - доли статусов реализации и пригодности для автоматического скрининга.

Выход в results/:
- nir3_spb_156_classified.csv
- nir3_spb_district_stats.csv
- nir3_spb_portfolio_summary.json
"""

from __future__ import annotations

import csv
import json
import math
import re
from collections import Counter
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "data" / "raw" / "dataset.xlsx"
RESULTS = ROOT / "results"
PILOT_IDS = {"490", "1574", "2110", "2200"}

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
    ("Курортный", ["сестрорецк", "зеленогорск", "песочн", "белоостров", "солнечн", "репино", "комарово", "смолячково", "молодежн", "ушково", "серово", "дибуны"]),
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


def infer_district(address: str, lat: float | None, lon: float | None, name: str = "") -> str:
    low = f"{address} {name}".lower()
    for dist_name, tokens in SUBURB_TOKENS:
        if any(t in low for t in tokens):
            return dist_name
    if any(t in low for t in ["лисий нос", "лахта", "ольгино", "парголово", "шувалово", "озерки"]):
        if "парголово" in low or "шувалово" in low or "озерки" in low:
            return "Выборгский"
        return "Приморский"
    if any(t in low for t in ["левашово"]):
        return "Выборгский"
    if any(t in low for t in ["каменный остров", "елагин", "крестовский", "петроградск", "большой пр. п.с", "большая зеленина", "большая пушкарская", "каменноостровск", "малая посадская", "льва толстого"]):
        return "Петроградский"
    if any(t in low for t in ["в.о.", "васильевск", "линия ", "кожевенная", "кадетск", "набережная макарова", "средний пр", "большой пр. в.о", "шмидта", "университетск"]):
        return "Василеостровский"
    if any(t in low for t in ["вознесенск", "англииск", "английск", "галерн", "садовая", "якубовича", "обводного", "фонтанк", "мойк", "пряжк", "канонер", "старо-калинкин", "рижск", "измайловск", "загородн", "лермонтовск", "декабрист"]):
        if lon is not None and lon < 30.335 and (lat is None or lat < 59.942):
            return "Адмиралтейский"
    if any(t in low for t in ["невский", "литейный", "шпалерная", "таврическ", "суворовск", "кирочн", "моховая", "итальянск", "миллионная", "дворцов", "гороховая", "конюшен", "восстания", "владимирск", "лиговск", "рублей", "рубинштейна", "марат", "достоевск", "разъезж", "чернышевск"]):
        if lon is not None and lon >= 30.325:
            return "Центральный"
    if any(t in low for t in ["варваринск", "лесной", "выборгск", "пироговск", "сампсониевск", "кантемировск", "чугунн", "энгельса", "полюстровск", "свердловск"]):
        return "Выборгский"
    if any(t in low for t in ["расстанн", "тамбовск", "бухарест", "волковск", "салов", "фучик"]):
        return "Фрунзенский"
    if any(t in low for t in ["окраинн", "ириновск", "среднеохтинск", "большеохтинск", "малоохтинск", "химиков", "пороховых", "революции", "заневск", "новочеркасск", "ржевск"]):
        return "Красногвардейский"
    if any(t in low for t in ["обуховск", "шлиссельбург", "рыбацк", "бабушкин", "седов", "октябрьск"]):
        return "Невский"
    if any(t in low for t in ["стачек", "нарвск", "петергофское", "автов", "промышленная", "балтийск", "городецк", "кировск"]):
        return "Кировский"
    if any(t in low for t in ["московск", "варшавск", "пулковск", "благодатн", "лиговск", "кубинск"]):
        if lat is not None and lat < 59.90:
            return "Московский"
    if lat is None or lon is None:
        return "не определён"
    # Геофоллбек по координатам СПб
    if lat > 60.05 and lon < 30.05:
        return "Курортный"
    if lat > 59.98 and lon < 29.85:
        return "Кронштадтский"
    if lat < 59.86 and lon < 29.98:
        return "Петродворцовый"
    if lat < 59.78 and lon > 30.35:
        return "Пушкинский"
    if lat < 59.80 and lon > 30.52:
        return "Колпинский"
    if lat < 59.85 and lon < 30.22:
        return "Красносельский"
    if 59.922 <= lat <= 59.953 and 30.22 <= lon <= 30.305:
        return "Василеостровский"
    if 59.950 <= lat <= 59.982 and 30.24 <= lon <= 30.335:
        return "Петроградский"
    if 59.910 <= lat <= 59.940 and 30.27 <= lon <= 30.332:
        return "Адмиралтейский"
    if 59.915 <= lat <= 59.955 and 30.332 <= lon <= 30.405:
        return "Центральный"
    if lat >= 59.955 and 30.32 <= lon <= 30.41:
        return "Выборгский"
    if 59.90 <= lat <= 59.98 and lon > 30.40:
        return "Красногвардейский"
    if lat < 59.90 and lon > 30.41:
        return "Невский"
    if lat < 59.90 and 30.30 <= lon <= 30.38:
        return "Московский"
    if lat < 59.90 and 30.22 <= lon < 30.30:
        return "Кировский"
    if lat >= 59.97 and lon < 30.29:
        return "Приморский"
    return "прочие районы"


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


def is_filled(v) -> bool:
    if v is None:
        return False
    s = str(v).strip().lower()
    return s not in {"", "-", "—", "none", "н/д", "нет данных", "отсутствует"}


def analyze_neudy(ws) -> tuple[list[dict], dict]:
    rows = list(ws.iter_rows(values_only=True))
    hdr = rows[0]
    items: list[dict] = []
    cat_counter = Counter()
    kind_counter = Counter()
    epoch_counter = Counter()
    zone_counter = Counter()
    dist_counter = Counter()
    own_counter = Counter()
    metro_dist_buckets = Counter()
    hist_settlement_counter = Counter()

    for r in rows[1:]:
        if not r or r[0] is None:
            continue
        kgiop_id = str(r[2]).strip() if r[2] is not None else ""
        egrokn = str(r[1]).strip() if r[1] is not None else ""
        name = str(r[4]).strip() if r[4] is not None else ""
        lat = parse_float(r[5])
        lon = parse_float(r[6])
        addr = str(r[7] or r[8] or "").strip()
        cat_raw = str(r[9] or "").strip().lower()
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
        kind = str(r[10] or "Не указан").strip()
        year = parse_year(r[11])
        epoch = infer_epoch(year)
        district = infer_district(addr, lat, lon, name)
        zone = infer_zone(lat, lon, district)
        hist_flag = str(r[49] or "не указано").strip().lower()

        own_raw = str(r[30] or "").strip().lower()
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

        area_sqm = parse_float(r[41])
        plot_sqm = parse_float(r[43])
        cad_bld = parse_float(r[37])
        cad_plot = parse_float(r[44])

        cat_counter[cat] += 1
        kind_counter[kind] += 1
        epoch_counter[epoch] += 1
        zone_counter[zone] += 1
        dist_counter[district] += 1
        own_counter[own] += 1
        hist_settlement_counter[hist_flag] += 1

        items.append(
            {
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
        )

    n = len(items)
    key_fields = [
        ("Координаты", lambda r: parse_float(r[5]) is not None and parse_float(r[6]) is not None),
        ("Акт тех. состояния (дата)", lambda r: is_filled(r[13])),
        ("Акт отнесения к неуд. (дата)", lambda r: is_filled(r[14])),
        ("Предмет охраны", lambda r: is_filled(r[16])),
        ("Границы территории", lambda r: is_filled(r[17])),
        ("Охранное обязательство", lambda r: is_filled(r[18])),
        ("Вид собственности", lambda r: is_filled(r[30])),
        ("Площадь здания (ЕГРН)", lambda r: parse_float(r[41]) is not None),
        ("Кадастровая стоимость здания", lambda r: parse_float(r[37]) is not None),
        ("Площадь ЗУ (ЕГРН)", lambda r: parse_float(r[43]) is not None),
        ("Кадастровая стоимость ЗУ", lambda r: parse_float(r[44]) is not None),
        ("ВРИ ЗУ", lambda r: is_filled(r[45])),
    ]
    completeness = {}
    valid_rows = [r for r in rows[1:] if r and r[0] is not None]
    for label, fn in key_fields:
        cnt = sum(1 for r in valid_rows if fn(r))
        completeness[label] = {"filled": cnt, "total": n, "pct": round(cnt * 100.0 / n, 1)}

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


def main() -> None:
    RESULTS.mkdir(exist_ok=True)
    wb = openpyxl.load_workbook(DATASET, read_only=True, data_only=True)
    neudy_items, neudy_summary = analyze_neudy(wb["Неуды"])
    domrf_summary = analyze_domrf(wb["Наследие Дом РФ"])

    # CSV всех 156 объектов
    with open(RESULTS / "nir3_spb_156_classified.csv", "w", encoding="utf-8-sig", newline="") as fh:
        cols = list(neudy_items[0].keys())
        w = csv.DictWriter(fh, fieldnames=cols, delimiter=";")
        w.writeheader()
        w.writerows(neudy_items)

    # CSV сводки по районам
    dist_rows = []
    for dist_name, count in neudy_summary["by_district"].items():
        sub = [x for x in neudy_items if x["district"] == dist_name]
        fed = sum(1 for x in sub if x["category"] == "Федеральный")
        reg = sum(1 for x in sub if x["category"] == "Региональный")
        hist = sum(1 for x in sub if x["urban_zone"] == "historic_center")
        mid = sum(1 for x in sub if x["urban_zone"] == "city_middle")
        per = sum(1 for x in sub if x["urban_zone"] == "suburb_periphery")
        dist_rows.append([dist_name, count, round(count * 100.0 / neudy_summary["total_objects"], 1), fed, reg, hist, mid, per])

    with open(RESULTS / "nir3_spb_district_stats.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["Район СПб", "Всего неудов", "Доля, %", "Федеральные", "Региональные", "Истор. центр", "Срединный пояс", "Пригород"])
        w.writerows(dist_rows)

    summary = {
        "source": "data/raw/dataset.xlsx (листы «Неуды» и «Наследие Дом РФ»)",
        "neudy_156": neudy_summary,
        "domrf_186": domrf_summary,
    }
    (RESULTS / "nir3_spb_portfolio_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Неуды: {neudy_summary['total_objects']} объектов, с координатами: {neudy_summary['with_coordinates']}")
    print("По зонам:", neudy_summary["by_zone"])
    print("Топ-8 районов:", list(neudy_summary["by_district"].items())[:8])
    print("Дистанция до метро:", neudy_summary["by_metro_distance_bucket"])
    print(f"Наследие Дом РФ: {domrf_summary['total_objects']} объектов")
    for k in ["Акт неуд", "Акт тех состояния", "Предмет Охраны", "Охр. Обязат.", "Паспорт объекта", "Общая площадь ОКН"]:
        v = domrf_summary["completeness"][k]
        print(f"  {k}: {v['filled']}/{v['total']} ({v['pct']}%)")


if __name__ == "__main__":
    main()

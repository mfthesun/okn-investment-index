"""Расчёт пешеходной доступности до узлов общественного транспорта по графу OSM.

Работает только на стандартной библиотеке Python (без osmnx и geopandas).
Запрашивает уличный граф и остановки через Overpass API, строит кратчайшие
пешеходные маршруты алгоритмом Дейкстры и сохраняет кэш в
data/reference/walkability.json для полностью офлайнового воспроизведения.

Запуск:
    python scripts/calc_walkability.py
"""

from __future__ import annotations

import hashlib
import heapq
import json
import math
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COORDS_PATH = ROOT / "data" / "reference" / "coordinates.json"
OUT_PATH = ROOT / "data" / "reference" / "walkability.json"

OVERPASS_MIRRORS = (
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://lz4.overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)

WALK_SPEED_M_PER_MIN = 75.0  # 4,5 км/ч — стандартная скорость пешего шага
SEARCH_RADIUS_M = 3500
MAX_SNAP_DIST_M = 250.0


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Расстояние по дуге большого круга между двумя точками WGS84 в метрах."""
    r = 6_371_000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dl / 2) ** 2
    return 2.0 * r * math.asin(math.sqrt(a))


def fetch_overpass(query: str, timeout: int = 35) -> dict:
    """Отправляет Overpass QL запрос по списку зеркал и возвращает JSON."""
    payload = urllib.parse.urlencode({"data": query}).encode("utf-8")
    last_err: Exception | None = None
    for url in OVERPASS_MIRRORS:
        req = urllib.request.Request(
            url,
            data=payload,
            headers={
                "User-Agent": "nir3-okn-walkability/1.0 (ITMO research)",
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError) as exc:
            print(f"  [зеркало пропущено: {url} -> {exc}]", flush=True)
            last_err = exc
    raise RuntimeError(f"Все зеркала Overpass API недоступны: {last_err}")


def build_stops_query(lat: float, lon: float, radius_m: int) -> str:
    """Лёгкий запрос остановок и станций метро/ж/д вокруг точки объекта."""
    return f"""
[out:json][timeout:25];
(
  node["railway"~"^(station|halt|subway_entrance)$"](around:{radius_m},{lat},{lon});
  node["station"="subway"](around:{radius_m},{lat},{lon});
  node["highway"="bus_stop"](around:{radius_m},{lat},{lon});
  node["railway"="tram_stop"](around:{radius_m},{lat},{lon});
);
out body;
""".strip()


def build_bbox_graph_query(south: float, west: float, north: float, east: float) -> str:
    """Компактный запрос пешеходной уличной сети внутри заданного прямоугольника."""
    return f"""
[out:json][timeout:30];
way["highway"~"^(footway|pedestrian|path|steps|living_street|residential|unclassified|tertiary|secondary|primary|secondary_link|tertiary_link|primary_link)$"]["access"!~"^(private|no)$"]({south:.5f},{west:.5f},{north:.5f},{east:.5f});
(._;>;);
out skel qt;
""".strip()


def classify_stop(tags: dict) -> str | None:
    """Классифицирует транспортный узел: rapid (метро/ж/д) или surface (наземный)."""
    if tags.get("railway") == "subway_entrance" or tags.get("station") == "subway":
        return "rapid"
    if tags.get("railway") in ("station", "halt"):
        return "rapid"
    if tags.get("highway") == "bus_stop" or tags.get("railway") == "tram_stop":
        return "surface"
    if tags.get("public_transport") in ("platform", "stop_position"):
        if tags.get("subway") == "yes" or tags.get("train") == "yes":
            return "rapid"
        return "surface"
    return None


def compute_nearest(lat: float, lon: float, stops_data: dict, graph_data: dict) -> dict:
    """Строит пешеходный граф из ответа Overpass и ищет ближайшие узлы транспорта."""
    nodes: dict[int, tuple[float, float]] = {}
    stops: dict[str, list[tuple[int, str, str]]] = {"rapid": [], "surface": []}

    for el in graph_data.get("elements", []):
        if el.get("type") == "node":
            nodes[el["id"]] = (el["lat"], el["lon"])

    for el in stops_data.get("elements", []):
        if el.get("type") == "node":
            nid = el["id"]
            nodes[nid] = (el["lat"], el["lon"])
            tags = el.get("tags") or {}
            kind = classify_stop(tags)
            if kind:
                name = tags.get("name") or tags.get("ref") or "без названия"
                subtype = (
                    tags.get("railway")
                    or tags.get("station")
                    or tags.get("highway")
                    or tags.get("public_transport")
                    or "stop"
                )
                stops[kind].append((nid, name, subtype))

    adj: dict[int, list[tuple[int, float]]] = {}
    graph_nodes: set[int] = set()
    ways_count = 0
    for el in graph_data.get("elements", []):
        if el.get("type") != "way":
            continue
        nds = el.get("nodes") or []
        ways_count += 1
        for a, b in zip(nds, nds[1:]):
            if a not in nodes or b not in nodes:
                continue
            d = haversine_m(nodes[a][0], nodes[a][1], nodes[b][0], nodes[b][1])
            adj.setdefault(a, []).append((b, d))
            adj.setdefault(b, []).append((a, d))
            graph_nodes.add(a)
            graph_nodes.add(b)

    if not graph_nodes:
        raise ValueError("Граф пешеходных путей пуст")

    # Привязываем исходную точку к ближайшему узлу уличного графа
    origin_node, origin_snap = min(
        ((nid, haversine_m(lat, lon, nodes[nid][0], nodes[nid][1])) for nid in graph_nodes),
        key=lambda item: item[1],
    )

    # Дейкстра из точки объекта по всему локальному графу с сохранением предков
    dist: dict[int, float] = {origin_node: origin_snap}
    prev: dict[int, int] = {}
    heap: list[tuple[float, int]] = [(origin_snap, origin_node)]
    while heap:
        cur_d, u = heapq.heappop(heap)
        if cur_d > dist.get(u, math.inf):
            continue
        for v, w in adj.get(u, ()):
            nd = cur_d + w
            if nd < dist.get(v, math.inf):
                dist[v] = nd
                prev[v] = u
                heapq.heappush(heap, (nd, v))

    def reconstruct_route(target_node: int, slat: float, slon: float) -> list[list[float]]:
        chain: list[int] = [target_node]
        cur = target_node
        while cur in prev:
            cur = prev[cur]
            chain.append(cur)
        chain.reverse()
        coords = [[round(lat, 6), round(lon, 6)]]
        for nid in chain:
            nlat, nlon = nodes[nid]
            coords.append([round(nlat, 6), round(nlon, 6)])
        coords.append([round(slat, 6), round(slon, 6)])
        return coords

    # Число уникальных остановок в радиусе 800 м по прямой
    stops_800m = 0
    seen_800m: set[tuple[str, str]] = set()
    for kind in ("rapid", "surface"):
        for sid, name, _subtype in stops[kind]:
            slat, slon = nodes[sid]
            if haversine_m(lat, lon, slat, slon) <= 800.0:
                key = (kind, name)
                if key not in seen_800m:
                    seen_800m.add(key)
                    stops_800m += 1

    # Предрасчитываем список узлов графа для привязки остановок (внутри 250 м)
    def best_for_kind(kind: str) -> dict | None:
        best = None
        for sid, name, subtype in stops[kind]:
            slat, slon = nodes[sid]
            target_node = None
            if sid in dist:
                total_d = dist[sid]
                snap_d = 0.0
                target_node = sid
            else:
                # Ищем ближайший достигнутый узел графа в пределах разумного подхода
                nearest_dist = math.inf
                snap_d = math.inf
                for gn in graph_nodes:
                    if gn not in dist:
                        continue
                    glat, glon = nodes[gn]
                    # Быстрый прямоугольный фильтр (~250 м)
                    if abs(glat - slat) > 0.0025 or abs(glon - slon) > 0.005:
                        continue
                    sd = haversine_m(slat, slon, glat, glon)
                    if sd <= MAX_SNAP_DIST_M and dist[gn] + sd < nearest_dist:
                        nearest_dist = dist[gn] + sd
                        snap_d = sd
                        target_node = gn
                if not math.isfinite(nearest_dist) or target_node is None:
                    continue
                total_d = nearest_dist
            straight_d = haversine_m(lat, lon, slat, slon)
            item = {
                "name": name,
                "type": subtype,
                "route_m": round(total_d, 1),
                "straight_m": round(straight_d, 1),
                "minutes": round(total_d / WALK_SPEED_M_PER_MIN, 1),
                "detour_ratio": round(total_d / straight_d, 2) if straight_d > 1 else 1.0,
                "snap_to_graph_m": round(snap_d, 1),
                "lat": round(slat, 6),
                "lon": round(slon, 6),
                "route_coords": reconstruct_route(target_node, slat, slon),
            }
            if best is None or item["route_m"] < best["route_m"]:
                best = item
        return best

    # Сохраняем компактный фрагмент дорожной сети для отрисовки карт без повторных запросов
    road_edges = []
    for el in graph_data.get("elements", []):
        if el.get("type") != "way":
            continue
        nds = el.get("nodes") or []
        line = [[round(nodes[n][0], 5), round(nodes[n][1], 5)] for n in nds if n in nodes]
        if len(line) >= 2:
            road_edges.append(line)

    return {
        "graph_nodes": len(graph_nodes),
        "graph_ways": ways_count,
        "origin_snap_m": round(origin_snap, 1),
        "stops_within_800m": stops_800m,
        "nearest_rapid_transit": best_for_kind("rapid"),
        "nearest_surface_stop": best_for_kind("surface"),
        "road_sample_count": len(road_edges),
    }


def main() -> int:
    coords_raw = COORDS_PATH.read_bytes()
    coords = json.loads(coords_raw.decode("utf-8"))
    results = {}
    for oid, pt in sorted(coords["points"].items(), key=lambda kv: int(kv[0])):
        lat, lon = pt["lat"], pt["lon"]
        print(f"Расчёт пешей доступности для объекта {oid} ({lat:.5f}, {lon:.5f})...", flush=True)
        stops_data = fetch_overpass(build_stops_query(lat, lon, SEARCH_RADIUS_M))
        # Подбираем компактный bbox, покрывающий объект и 3 ближайших метро/ж/д + 3 наземные остановки
        cand_lats = [lat]
        cand_lons = [lon]
        for kind in ("rapid", "surface"):
            pts_k = []
            for el in stops_data.get("elements", []):
                if el.get("type") == "node" and classify_stop(el.get("tags") or {}) == kind:
                    d = haversine_m(lat, lon, el["lat"], el["lon"])
                    pts_k.append((d, el["lat"], el["lon"]))
            pts_k.sort(key=lambda x: x[0])
            for _, slat, slon in pts_k[:3]:
                cand_lats.append(slat)
                cand_lons.append(slon)
        pad_lat = 0.0032  # ~355 м
        pad_lon = 0.0064  # ~355 м на широте 60°
        graph_data = fetch_overpass(
            build_bbox_graph_query(
                min(cand_lats) - pad_lat,
                min(cand_lons) - pad_lon,
                max(cand_lats) + pad_lat,
                max(cand_lons) + pad_lon,
            )
        )
        metrics = compute_nearest(lat, lon, stops_data, graph_data)
        results[oid] = {
            "egrokn": pt["egrokn"],
            "lat": pt["lat"],
            "lon": pt["lon"],
            **metrics,
        }
        rapid = metrics["nearest_rapid_transit"]
        surf = metrics["nearest_surface_stop"]
        r_txt = (
            f"{rapid['name']} — {rapid['minutes']} мин ({rapid['route_m']} м)"
            if rapid
            else f"не найден в радиусе {SEARCH_RADIUS_M / 1000:.1f} км"
        )
        s_txt = f"{surf['name']} — {surf['minutes']} мин ({surf['route_m']} м)" if surf else "не найдена"
        print(f"  метро/ж/д: {r_txt} | наземный: {s_txt}", flush=True)

    payload = {
        "source": "OpenStreetMap (Overpass API), расчёт кратчайшего пути Дейкстрой",
        "calculated_at_utc": datetime.now(timezone.utc).isoformat(),
        "coordinates_sha256": hashlib.sha256(coords_raw).hexdigest(),
        "parameters": {
            "search_radius_m": SEARCH_RADIUS_M,
            "walk_speed_m_per_min": WALK_SPEED_M_PER_MIN,
            "walk_speed_kmh": 4.5,
            "max_snap_dist_m": MAX_SNAP_DIST_M,
        },
        "objects": results,
    }
    OUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Сохранено: {OUT_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

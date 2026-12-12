#!/usr/bin/env python3
"""Recalcula les dades públiques de la volta a partir dels GPX."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import shutil
import statistics
import tempfile
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

if __package__:
    from .youtube_chapters import update_catalog
else:
    from youtube_chapters import update_catalog


REPO_ZIP = "https://github.com/Ercoman2/GPX-LVM/archive/refs/heads/main.zip"
SOURCE_URL = "https://github.com/Ercoman2/GPX-LVM"
TIMEZONES = {
    "Catalunya": "Europe/Madrid",
    "Espanya": "Europe/Madrid",
    "França": "Europe/Paris",
    "Itàlia": "Europe/Rome",
    "Croàcia": "Europe/Zagreb",
    "Montenegro": "Europe/Podgorica",
    "Albània": "Europe/Tirane",
    "Grècia": "Europe/Athens",
    "Turquia": "Europe/Istanbul",
    "Geòrgia": "Asia/Tbilisi",
}
# Catalunya és sempre un territori estadístic independent d'Espanya.
# Els àlies només normalitzen la llengua del nom i mai no fusionen tots dos territoris.
TERRITORY_ALIASES = {
    "Catalonia": "Catalunya",
    "Cataluña": "Catalunya",
    "Spain": "Espanya",
    "España": "Espanya",
}
MONTHS_CA = [
    "gen.", "febr.", "març", "abr.", "maig", "juny",
    "jul.", "ag.", "set.", "oct.", "nov.", "des.",
]
ELEVATION_RESAMPLE_METERS = 10.0
ELEVATION_CLIMB_THRESHOLD_METERS = 3.0
ROUTE_SAMPLE_METERS = 10_000.0
ROUTE_DETAIL_SAMPLE_METERS = 200.0
ROUTE_GAP_METERS = 50.0
CITY_ROUTE_MAX_DISTANCE_METERS = 15_000.0
CITY_GRID_DEGREES = 0.25
AEROBIC_WINDOW_SECONDS = 300
AEROBIC_MAX_WINDOW_SECONDS = 360
AEROBIC_MIN_SPEED_KMH = 2.5
AEROBIC_MAX_SPEED_KMH = 7.0
AEROBIC_MIN_HEART_RATE = 60
AEROBIC_MAX_HEART_RATE = 220
AEROBIC_ROLLING_DAYS = 28
AEROBIC_STEP_DAYS = 7
AEROBIC_MIN_WINDOWS = 24
AEROBIC_BASELINE_START = date(2025, 12, 1)
JOURNEY_START = date(2025, 11, 30)
MILESTONE_TIMEZONES = {
    **TIMEZONES,
    "Oʻzbekiston": "Asia/Tashkent",
    "Tadjikistan": "Asia/Dushanbe",
    "Xina": "Asia/Shanghai",
    "Pakistan": "Asia/Karachi",
}
CITY_NAME_ALIASES = {
    "Alexandroupoli": "Alexandrúpoli",
    "Durres": "Durrës",
    "Genoa": "Gènova",
    "Ioanina": "Ioànnina",
    "Karabuk": "Karabük",
    "Marseille": "Marsella",
    "Mataro": "Mataró",
    "Nice": "Niça",
    "Monaco": "Mònaco",
    "Samarkand": "Samarcanda",
    "Samarqand": "Samarcanda",
    "Shkoder": "Shkodër",
    "Thessaloniki": "Tessalònica",
    "Tbilisi": "Tbilissi",
    "Trabzon": "Trebisonda",
    "Venice": "Venècia",
}


def normalize_territory(value: str) -> str:
    """Normalitza el nom sense agrupar Catalunya sota Espanya."""
    territory = value.strip()
    return TERRITORY_ALIASES.get(territory, territory)


def haversine(a: tuple[float, float], b: tuple[float, float]) -> float:
    radius = 6_371_000.0
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * radius * math.asin(min(1, math.sqrt(h)))


def elevation_gain_from_points(points: list[dict]) -> float:
    """Calcula l'ascens sobre pujades confirmades d'un perfil regularitzat."""
    profile = [point for point in points if point.get("ele") is not None]
    if len(profile) < 2:
        return 0.0

    elevations = [profile[0]["ele"]]
    cumulative_distance = 0.0
    next_sample_distance = ELEVATION_RESAMPLE_METERS
    last_sample_distance = 0.0

    for previous, point in zip(profile, profile[1:]):
        segment_distance = haversine(
            (previous["lat"], previous["lon"]),
            (point["lat"], point["lon"]),
        )
        if segment_distance <= 0:
            continue
        while cumulative_distance + segment_distance >= next_sample_distance:
            fraction = (next_sample_distance - cumulative_distance) / segment_distance
            elevations.append(previous["ele"] + (point["ele"] - previous["ele"]) * fraction)
            last_sample_distance = next_sample_distance
            next_sample_distance += ELEVATION_RESAMPLE_METERS
        cumulative_distance += segment_distance

    if cumulative_distance - last_sample_distance >= ELEVATION_RESAMPLE_METERS / 2:
        elevations.append(profile[-1]["ele"])

    gain = 0.0
    valley = elevations[0]
    peak = elevations[0]
    climbing = False

    for elevation in elevations[1:]:
        if not climbing:
            if elevation < valley:
                valley = elevation
            elif elevation - valley >= ELEVATION_CLIMB_THRESHOLD_METERS:
                climbing = True
                peak = elevation
        elif elevation > peak:
            peak = elevation
        elif peak - elevation >= ELEVATION_CLIMB_THRESHOLD_METERS:
            gain += peak - valley
            climbing = False
            valley = elevation

    if climbing:
        gain += peak - valley

    return gain


def walking_energy_cost(grade: float) -> float:
    """Cost metabòlic de caminar en J/(kg·m) segons Minetti et al. (2002)."""
    grade = max(-0.45, min(0.45, grade))
    return (
        280.5 * grade ** 5
        - 58.7 * grade ** 4
        - 76.8 * grade ** 3
        + 51.9 * grade ** 2
        + 19.6 * grade
        + 2.5
    )


def aerobic_windows_from_points(points: list[dict], row: dict) -> list[dict]:
    """Resumeix esforços continus de cinc minuts amb càrrega i resposta cardíaca."""
    sequences: list[list[dict]] = []
    current: list[dict] = []
    track_start_time = next((point.get("time") for point in points if point.get("time")), None)

    for point in points:
        heart = point.get("hr")
        valid_point = (
            point.get("time") is not None
            and point.get("ele") is not None
            and heart is not None
            and AEROBIC_MIN_HEART_RATE <= heart <= AEROBIC_MAX_HEART_RATE
            and point.get("cad", 0) > 0
        )
        if not valid_point:
            if len(current) > 1:
                sequences.append(current)
            current = []
            continue

        if current:
            previous = current[-1]
            seconds = (point["time"] - previous["time"]).total_seconds()
            distance = haversine((previous["lat"], previous["lon"]), (point["lat"], point["lon"]))
            instant_speed = distance / seconds * 3.6 if seconds > 0 else math.inf
            if not (0 < seconds <= 60 and instant_speed <= 12):
                if len(current) > 1:
                    sequences.append(current)
                current = []
        current.append(point)

    if len(current) > 1:
        sequences.append(current)

    windows = []
    for sequence in sequences:
        left = 0
        while left < len(sequence) - 1:
            right = left + 1
            while right < len(sequence) and (
                sequence[right]["time"] - sequence[left]["time"]
            ).total_seconds() < AEROBIC_WINDOW_SECONDS:
                right += 1
            if right >= len(sequence):
                break

            window = sequence[left:right + 1]
            seconds = (window[-1]["time"] - window[0]["time"]).total_seconds()
            if seconds > AEROBIC_MAX_WINDOW_SECONDS:
                left += 1
                continue

            distances = [
                haversine((previous["lat"], previous["lon"]), (point["lat"], point["lon"]))
                for previous, point in zip(window, window[1:])
            ]
            distance = sum(distances)
            speed_kmh = distance / seconds * 3.6 if seconds else 0
            if not AEROBIC_MIN_SPEED_KMH <= speed_kmh <= AEROBIC_MAX_SPEED_KMH:
                left = right
                continue

            edge_count = max(3, len(window) // 10)
            start_elevation = statistics.median(point["ele"] for point in window[:edge_count])
            end_elevation = statistics.median(point["ele"] for point in window[-edge_count:])
            grade = (end_elevation - start_elevation) / distance if distance else 0
            heart_rate = statistics.fmean(point["hr"] for point in window)
            altitude = statistics.fmean(point["ele"] for point in window)
            speed_ms = distance / seconds
            elapsed_minutes = (
                (window[0]["time"] - track_start_time).total_seconds() / 60
                if track_start_time else 0
            )
            windows.append({
                "date": row["date"],
                "heart_rate": heart_rate,
                "metabolic_power": walking_energy_cost(grade) * speed_ms,
                "altitude_km": altitude / 1000,
                "elapsed_hours": elapsed_minutes / 60,
                "speed_kmh": speed_kmh,
                "grade": grade,
            })
            left = right

    return windows


def solve_linear_system(matrix: list[list[float]], vector: list[float]) -> list[float] | None:
    """Resol un sistema petit per eliminació gaussiana amb pivotatge."""
    size = len(vector)
    augmented = [row[:] + [value] for row, value in zip(matrix, vector)]
    for column in range(size):
        pivot = max(range(column, size), key=lambda row: abs(augmented[row][column]))
        if abs(augmented[pivot][column]) < 1e-9:
            return None
        augmented[column], augmented[pivot] = augmented[pivot], augmented[column]
        divisor = augmented[column][column]
        augmented[column] = [value / divisor for value in augmented[column]]
        for row in range(size):
            if row == column:
                continue
            factor = augmented[row][column]
            augmented[row] = [
                value - factor * pivot_value
                for value, pivot_value in zip(augmented[row], augmented[column])
            ]
    return [augmented[row][-1] for row in range(size)]


def fit_aerobic_model(windows: list[dict], references: tuple[float, float, float]) -> list[float] | None:
    rows = [
        [
            1.0,
            item["metabolic_power"] - references[0],
            item["altitude_km"] - references[1],
            item["elapsed_hours"] - references[2],
        ]
        for item in windows
    ]
    matrix = [[sum(row[left] * row[right] for row in rows) for right in range(4)] for left in range(4)]
    vector = [sum(row[column] * item["heart_rate"] for row, item in zip(rows, windows)) for column in range(4)]
    return solve_linear_system(matrix, vector)


def build_aerobic_evolution(windows: list[dict], first_day: date, last_day: date) -> dict | None:
    """Crea un índex longitudinal, no clínic, de resposta cardíaca a esforç comparable."""
    if len(windows) < AEROBIC_MIN_WINDOWS:
        return None

    references = (
        statistics.median(item["metabolic_power"] for item in windows),
        statistics.median(item["altitude_km"] for item in windows),
        statistics.median(item["elapsed_hours"] for item in windows),
    )
    coefficients = fit_aerobic_model(windows, references)
    if coefficients is None:
        return None

    residuals = []
    for item in windows:
        predicted = (
            coefficients[0]
            + coefficients[1] * (item["metabolic_power"] - references[0])
            + coefficients[2] * (item["altitude_km"] - references[1])
            + coefficients[3] * (item["elapsed_hours"] - references[2])
        )
        residuals.append(item["heart_rate"] - predicted)
    residual_median = statistics.median(residuals)
    mad = statistics.median(abs(value - residual_median) for value in residuals)
    if mad:
        filtered = [
            item for item, residual in zip(windows, residuals)
            if abs(residual - residual_median) <= 3 * 1.4826 * mad
        ]
        if len(filtered) >= AEROBIC_MIN_WINDOWS:
            windows = filtered
            coefficients = fit_aerobic_model(windows, references) or coefficients

    for item in windows:
        item["adjusted_heart_rate"] = (
            item["heart_rate"]
            - coefficients[1] * (item["metabolic_power"] - references[0])
            - coefficients[2] * (item["altitude_km"] - references[1])
            - coefficients[3] * (item["elapsed_hours"] - references[2])
        )

    period_ends = []
    baseline_start = max(first_day, AEROBIC_BASELINE_START)
    period_end = baseline_start + timedelta(days=AEROBIC_ROLLING_DAYS - 1)
    while period_end <= last_day:
        period_ends.append(period_end)
        period_end += timedelta(days=AEROBIC_STEP_DAYS)
    if not period_ends or period_ends[-1] != last_day:
        period_ends.append(last_day)

    raw_series = []
    for period_end in period_ends:
        period_start = period_end - timedelta(days=AEROBIC_ROLLING_DAYS - 1)
        period_windows = [item for item in windows if period_start <= item["date"] <= period_end]
        if len(period_windows) < AEROBIC_MIN_WINDOWS:
            continue
        adjusted_values = [item["adjusted_heart_rate"] for item in period_windows]
        raw_series.append({
            "date": period_end.isoformat(),
            "period_start": period_start.isoformat(),
            "adjusted_heart_rate": statistics.median(adjusted_values),
            "windows": len(period_windows),
            "hours": len(period_windows) * AEROBIC_WINDOW_SECONDS / 3600,
        })

    if not raw_series:
        return None
    baseline_heart_rate = raw_series[0]["adjusted_heart_rate"]
    series = [{
        "date": item["date"],
        "period_start": item["period_start"],
        "index": round(baseline_heart_rate / item["adjusted_heart_rate"] * 100, 1),
        "adjusted_heart_rate_bpm": round(item["adjusted_heart_rate"], 1),
        "windows": item["windows"],
        "hours": round(item["hours"], 1),
    } for item in raw_series]

    return {
        "baseline": {
            "start": series[0]["period_start"],
            "end": series[0]["date"],
            "adjusted_heart_rate_bpm": series[0]["adjusted_heart_rate_bpm"],
        },
        "current": series[-1],
        "series": series,
        "coverage": {
            "valid_windows": len(windows),
            "valid_hours": round(len(windows) * AEROBIC_WINDOW_SECONDS / 3600, 1),
        },
        "reference": {
            "metabolic_power_w_kg": round(references[0], 2),
            "altitude_m": round(references[1] * 1000),
            "elapsed_minutes": round(references[2] * 60),
        },
        "method": {
            "window_minutes": AEROBIC_WINDOW_SECONDS // 60,
            "rolling_days": AEROBIC_ROLLING_DAYS,
            "minimum_speed_kmh": AEROBIC_MIN_SPEED_KMH,
            "maximum_speed_kmh": AEROBIC_MAX_SPEED_KMH,
        },
    }


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def read_rows(source: Path) -> list[dict]:
    rows = []
    with (source / "routes.csv").open(encoding="utf-8-sig", newline="") as handle:
        for raw in csv.reader(handle):
            if len(raw) < 7:
                continue
            rows.append({
                "stage": raw[0].strip(),
                "day": int(raw[1]),
                "date": date.fromisoformat(raw[2].strip()),
                "km": float(raw[3]),
                "file": raw[4].strip(),
                "activity": raw[5].strip(),
                "country": normalize_territory(raw[6]),
            })
    if not rows:
        raise RuntimeError("routes.csv no conté cap etapa")
    return rows


def read_track(path: Path) -> list[dict]:
    points = []
    segment_point_index = 0
    for event, element in ET.iterparse(path, events=("start", "end")):
        name = local_name(element.tag)
        if event == "start" and name == "trkseg":
            segment_point_index = 0
            continue
        if event != "end" or name != "trkpt":
            continue
        values = {
            "lat": float(element.attrib["lat"]),
            "lon": float(element.attrib["lon"]),
            "segment_start": segment_point_index == 0,
        }
        for child in element.iter():
            name = local_name(child.tag)
            if name == "time":
                values["time"] = parse_time(child.text)
            elif name == "ele" and child.text:
                values["ele"] = float(child.text)
            elif name == "hr" and child.text:
                values["hr"] = float(child.text)
            elif name == "atemp" and child.text:
                values["temp"] = float(child.text)
            elif name == "cad" and child.text:
                values["cad"] = float(child.text)
        points.append(values)
        segment_point_index += 1
        element.clear()
    return points


def event_record(point: dict, row: dict) -> dict:
    return {
        "date": row["date"].isoformat(),
        "time_utc": point.get("time").isoformat() if point.get("time") else None,
        "lat": point["lat"],
        "lon": point["lon"],
        "country": row["country"],
        "file": row["file"],
    }


def local_iso(record: dict) -> str | None:
    if not record.get("time_utc"):
        return None
    tz_name = TIMEZONES.get(record["country"])
    moment = datetime.fromisoformat(record["time_utc"])
    return moment.astimezone(ZoneInfo(tz_name)).isoformat() if tz_name else record["time_utc"]


def geocode_key(lat: float, lon: float) -> str:
    return f"{lat:.4f},{lon:.4f}"


def source_distance_meters(previous: dict, point: dict) -> float:
    """Match the source's gpxpy length_3d metric without adding a dependency.

    GPX-LVM/stravaagtx.py uses gpx.length_3d() for routes.csv. Its short-edge
    metric uses the WGS84 radius, longitude at the current latitude and raw
    elevation difference. This metric is only for locating manifest milestones;
    the existing dashboard's other geographic/elevation calculations stay intact.
    """
    radius = 6_378_137.0
    dlat = point["lat"] - previous["lat"]
    dlon = point["lon"] - previous["lon"]
    if abs(dlat) > .1 or abs(dlon) > .1:
        return haversine((previous["lat"], previous["lon"]), (point["lat"], point["lon"])) * radius / 6_371_000.0
    horizontal = math.hypot(dlat, dlon * math.cos(math.radians(point["lat"]))) * (2 * math.pi * radius / 360)
    if previous.get("ele") is not None and point.get("ele") is not None:
        return math.hypot(horizontal, point["ele"] - previous["ele"])
    return horizontal


def distance_milestones_in_track(points: list[dict], row: dict, start_km: float) -> list[dict]:
    """Locate manifest-distance thresholds along the recorded GPX geometry.

    Reproduce the source's 3D distance, normalized to the manifest if needed, so
    thresholds agree with the dashboard. Never draw across GPX segment breaks.
    Coordinates and timestamps are interpolated estimates, not exact fixes.
    """
    if row["km"] <= 0:
        return []
    first_km = (math.floor((start_km + 1e-9) / 1000) + 1) * 1000
    end_km = start_km + row["km"]
    if first_km > end_km + 1e-9:
        return []
    edges = []
    total_m = 0.0
    for previous, point in zip(points, points[1:]):
        if point.get("segment_start"):
            continue
        length = source_distance_meters(previous, point)
        if length > 0:
            edges.append((total_m, total_m + length, previous, point))
            total_m += length
    results = []
    edge_index = 0
    for km in range(first_km, math.floor((end_km + 1e-9) / 1000) * 1000 + 1, 1000):
        record = {
            "km": km, "date": row["date"].isoformat(),
            "journey_day": (row["date"] - JOURNEY_START).days + 1,
            "country": row["country"], "file": row["file"],
            "lat": None, "lon": None, "time_utc": None, "local_time": None,
            "time_zone": MILESTONE_TIMEZONES.get(row["country"], "UTC"),
            "place": None,
        }
        if not edges:
            results.append(record)
            continue
        target_m = min(total_m, max(0, (km - start_km) / row["km"] * total_m))
        while edge_index < len(edges) - 1 and edges[edge_index][1] < target_m:
            edge_index += 1
        left_m, right_m, previous, point = edges[edge_index]
        fraction = min(1, max(0, (target_m - left_m) / (right_m - left_m)))
        lon_delta = (point["lon"] - previous["lon"] + 180) % 360 - 180
        record["lat"] = round(previous["lat"] + fraction * (point["lat"] - previous["lat"]), 6)
        record["lon"] = round((previous["lon"] + fraction * lon_delta + 180) % 360 - 180, 6)
        before, after = previous.get("time"), point.get("time")
        if before and after and before.utcoffset() is not None and after.utcoffset() is not None and after >= before:
            moment = before + fraction * (after - before)
            local = moment.astimezone(ZoneInfo(record["time_zone"]))
            record["time_utc"] = moment.astimezone(timezone.utc).isoformat(timespec="seconds")
            record["local_time"] = local.isoformat(timespec="seconds")
            record["date"] = local.date().isoformat()
            record["journey_day"] = (local.date() - JOURNEY_START).days + 1
        results.append(record)
    return results


def attach_milestone_place(record: dict, cache: dict, allow_network: bool) -> None:
    """Cache only locality, region and country for each milestone."""
    if record["lat"] is None:
        return
    key = f"milestone-place:{record['lat']:.6f},{record['lon']:.6f}"
    if key not in cache and allow_network:
        query = urllib.parse.urlencode({
            "format": "jsonv2", "lat": record["lat"], "lon": record["lon"],
            "zoom": 18, "addressdetails": 1, "accept-language": "ca,en",
        })
        request = urllib.request.Request(
            f"https://nominatim.openstreetmap.org/reverse?{query}",
            headers={"User-Agent": "LaVoltaAlMonAPeuStats/1.0 (public data visualisation)"},
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                payload = json.load(response)
            if payload.get("address"):
                cache[key] = place_from_address(payload, record["country"])
        except Exception:
            # Do not permanently cache a failed lookup; retry on the next update.
            pass
        finally:
            time.sleep(1.1)
    record["place"] = cache.get(key)


def place_from_address(payload: dict, fallback: str) -> str:
    address = payload.get("address", {})
    local = next((address.get(key) for key in (
        "isolated_dwelling", "hamlet", "village", "town", "city", "suburb", "quarter"
    ) if address.get(key)), None)
    region = next((address.get(key) for key in ("state", "county", "province") if address.get(key)), None)
    country = address.get("country") or fallback
    parts = []
    for value in (local, region, country):
        if value and value not in parts:
            parts.append(value)
    return " · ".join(parts) if parts else fallback


def attach_place(record: dict, cache: dict, allow_network: bool) -> None:
    key = geocode_key(record["lat"], record["lon"])
    if key not in cache and allow_network:
        query = urllib.parse.urlencode({
            "format": "jsonv2",
            "lat": record["lat"],
            "lon": record["lon"],
            "zoom": 14,
            "addressdetails": 1,
            "accept-language": "ca,en",
        })
        request = urllib.request.Request(
            f"https://nominatim.openstreetmap.org/reverse?{query}",
            headers={"User-Agent": "LaVoltaAlMonAPeuStats/1.0 (public data visualisation)"},
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                payload = json.load(response)
            cache[key] = place_from_address(payload, record["country"])
            time.sleep(1.1)
        except Exception:
            cache[key] = record["country"]
    record["place"] = cache.get(key, record["country"])
    record["local_time"] = local_iso(record)


def group_temperature_events(records: list[dict], cache: dict, allow_network: bool) -> list[dict]:
    by_file: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        by_file[record["file"]].append(record)
    result = []
    for file_records in by_file.values():
        file_records.sort(key=lambda item: item.get("time_utc") or "")
        clusters = [[file_records[0]]]
        for record in file_records[1:]:
            previous = clusters[-1][-1]
            current_time = datetime.fromisoformat(record["time_utc"]) if record.get("time_utc") else None
            previous_time = datetime.fromisoformat(previous["time_utc"]) if previous.get("time_utc") else None
            if current_time and previous_time and (current_time - previous_time).total_seconds() > 1800:
                clusters.append([record])
            else:
                clusters[-1].append(record)
        for cluster in clusters:
            episode = dict(cluster[0])
            episode["end_time_utc"] = cluster[-1].get("time_utc")
            attach_place(episode, cache, allow_network)
            if episode.get("end_time_utc"):
                end_record = dict(episode)
                end_record["time_utc"] = episode["end_time_utc"]
                episode["end_local_time"] = local_iso(end_record)
            result.append(episode)
    return result


def download_source() -> tuple[Path, Path]:
    work = Path(tempfile.mkdtemp(prefix="volta-gpx-"))
    archive = work / "source.zip"
    request = urllib.request.Request(REPO_ZIP, headers={"User-Agent": "LaVoltaAlMonAPeuStats/1.0"})
    with urllib.request.urlopen(request, timeout=90) as response, archive.open("wb") as handle:
        shutil.copyfileobj(response, handle)
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(work)
    source = next(path for path in work.iterdir() if path.is_dir() and (path / "routes.csv").exists())
    return source, work


def longest_streak(days: list[date]) -> tuple[int, date, date]:
    best = current = 1
    best_start = current_start = days[0]
    best_end = days[0]
    for previous, day in zip(days, days[1:]):
        if day == previous + timedelta(days=1):
            current += 1
        else:
            current = 1
            current_start = day
        if current > best:
            best = current
            best_start = current_start
            best_end = day
    return best, best_start, best_end


def city_min_scale(min_zoom: float) -> float:
    """Converteix la prioritat de Natural Earth a l'escala del mapa de la ruta."""
    if min_zoom <= 3.5:
        return 1.0
    if min_zoom <= 4.5:
        return 1.5
    if min_zoom <= 5.2:
        return 2.0
    if min_zoom <= 6.1:
        return 3.5
    if min_zoom <= 6.8:
        return 6.0
    return 10.0


def cities_near_route(cities: list[dict], route_segments: list[list[list[float]]]) -> list[dict]:
    """Selecciona ciutats principals properes al traçat amb una graella espacial."""
    route_grid: dict[tuple[int, int], list[tuple[float, float]]] = defaultdict(list)
    for segment in route_segments:
        for lon, lat in segment:
            cell = (math.floor(lat / CITY_GRID_DEGREES), math.floor(lon / CITY_GRID_DEGREES))
            route_grid[cell].append((lat, lon))

    result = []
    latitude_cells = math.ceil(CITY_ROUTE_MAX_DISTANCE_METERS / 111_320 / CITY_GRID_DEGREES)
    for city in cities:
        lat = city["lat"]
        lon = city["lon"]
        center_y = math.floor(lat / CITY_GRID_DEGREES)
        center_x = math.floor(lon / CITY_GRID_DEGREES)
        longitude_meters = max(1.0, 111_320 * abs(math.cos(math.radians(lat))))
        longitude_cells = math.ceil(CITY_ROUTE_MAX_DISTANCE_METERS / longitude_meters / CITY_GRID_DEGREES)
        nearby_points = [
            point
            for offset_y in range(-latitude_cells, latitude_cells + 1)
            for offset_x in range(-longitude_cells, longitude_cells + 1)
            for point in route_grid.get((center_y + offset_y, center_x + offset_x), [])
        ]
        if not nearby_points:
            continue
        distance = min(haversine((lat, lon), point) for point in nearby_points)
        if distance > CITY_ROUTE_MAX_DISTANCE_METERS:
            continue
        result.append({
            "name": CITY_NAME_ALIASES.get(city["name"], city["name"]),
            "lon": lon,
            "lat": lat,
            "population": city["population"],
            "capital": city["capital"],
            "distance_to_route_km": round(distance / 1000, 1),
            "min_scale": city_min_scale(city["min_zoom"]),
        })
    return sorted(result, key=lambda city: (city["min_scale"], -city["population"], city["name"]))


def apply_known_territory_arrivals(territory_timeline: list[dict], countries: dict[str, dict]) -> None:
    """Incorpora arribades confirmades que no tenen un GPX el mateix dia."""
    # Enric va volar del Pakistan a l'Índia el 14/11/2026 (data confirmada manualment).
    # Assignem el dia del trasllat a la destinació i no afegim km ni etapes.
    arrival = date(2026, 11, 14)
    india = countries.get("Índia")
    pakistan = countries.get("Pakistan")
    if not india or not pakistan or not pakistan["last"] < arrival <= india["first"]:
        return
    for previous, current in zip(territory_timeline, territory_timeline[1:]):
        if previous["name"] == "Pakistan" and current["name"] == "Índia" and current["date"] == india["first"].isoformat():
            current["date"] = arrival.isoformat()
            india["first"] = arrival
            # Dies sense track abans del vol, si n'hi hagués.
            pakistan["last"] = arrival - timedelta(days=1)
            break


def moving_distance_and_seconds(points: list[dict]) -> tuple[float, float]:
    """Distància (m) i temps (s) dels mateixos intervals vàlids en moviment."""
    # Si el dispositiu no proporciona cadència útil, detectem el moviment pel GPS.
    has_cadence = any(point.get("cad", 0) > 0 for point in points)
    distance = seconds = 0.0
    for previous, point in zip(points, points[1:]):
        if point.get("segment_start") or not previous.get("time") or not point.get("time"):
            continue
        dt = (point["time"] - previous["time"]).total_seconds()
        if not 0 < dt <= 60:
            continue
        metres = haversine((previous["lat"], previous["lon"]), (point["lat"], point["lon"]))
        speed = metres / dt * 3.6
        if speed > 12:
            continue
        cadence_available = has_cadence and ("cad" in previous or "cad" in point)
        if cadence_available:
            moving = max(previous.get("cad", 0), point.get("cad", 0)) > 0
        else:
            moving = speed >= 1.0
        if moving:
            distance += metres
            seconds += dt
    return distance, seconds


def build_stats(source: Path, cache: dict, allow_network: bool, city_reference: list[dict]) -> dict:
    rows = read_rows(source)
    ordered_rows = [
        row for _, row in sorted(
            enumerate(rows),
            key=lambda item: (item[1]["date"], item[1]["day"], item[0]),
        )
    ]
    territory_timeline = []
    for row in ordered_rows:
        if not territory_timeline or territory_timeline[-1]["name"] != row["country"]:
            territory_timeline.append({
                "date": row["date"].isoformat(),
                "name": row["country"],
            })
    current_territory = max(
        enumerate(rows),
        key=lambda item: (item[1]["date"], item[1]["day"], item[0]),
    )[1]["country"]
    by_date: dict[date, float] = defaultdict(float)
    countries: dict[str, dict] = {}
    months: dict[str, dict] = defaultdict(lambda: {"km": 0.0, "days": set()})
    route_segments: list[list[list[float]]] = []
    route_detail_segments: list[list[list[float]]] = []
    route_gaps: list[dict] = []
    route_segment: list[list[float]] = []
    route_detail_segment: list[list[float]] = []
    route_last_kept: tuple[float, float] | None = None
    route_detail_last_kept: tuple[float, float] | None = None
    route_previous_point: dict | None = None
    first_point = last_point = None
    source_latest_time = None
    gps_points = 0
    continuous_seconds = 0.0
    short_gap_seconds = 0.0
    short_gap_count = 0
    elevation_gain = 0.0
    elevation_gain_by_date: dict[date, float] = defaultdict(float)
    elevation_gain_countries_by_date: dict[date, set[str]] = defaultdict(set)
    altitude_max = None
    heart_min = heart_max = None
    heart_sum = heart_count = 0
    temp_max = None
    temp_max_records: list[dict] = []
    cardinal = {"north": None, "south": None, "east": None, "west": None}
    speed_max = None
    aerobic_windows: list[dict] = []
    distance_milestones: list[dict] = []
    manifest_km = 0.0

    for row in ordered_rows:
        by_date[row["date"]] += row["km"]
        month_key = row["date"].strftime("%Y-%m")
        months[month_key]["km"] += row["km"]
        months[month_key]["days"].add(row["date"])
        if row["country"] not in countries:
            countries[row["country"]] = {
                "km": 0.0,
                "track_days": set(),
                "first": row["date"],
                "last": row["date"],
                "elevation_gain": 0.0,
                "moving_distance_m": 0.0,
                "moving_seconds": 0.0,
                "map_points": [],
            }
        country = countries[row["country"]]
        country["km"] += row["km"]
        country["track_days"].add(row["date"])
        country["first"] = min(country["first"], row["date"])
        country["last"] = max(country["last"], row["date"])

        points = read_track(source / row["file"])
        distance_milestones.extend(distance_milestones_in_track(points, row, manifest_km))
        manifest_km += row["km"]
        if not points:
            continue
        aerobic_windows.extend(aerobic_windows_from_points(points, row))
        gps_points += len(points)
        timed = [point for point in points if point.get("time")]
        if len(timed) > 1:
            source_latest_time = max(source_latest_time or timed[-1]["time"], timed[-1]["time"])
            for previous, point in zip(timed, timed[1:]):
                gap = (point["time"] - previous["time"]).total_seconds()
                if 0 < gap <= 3600:
                    continuous_seconds += gap
                if 0 < gap <= 60:
                    short_gap_seconds += gap
                    short_gap_count += 1

        active_sequences: list[list[dict]] = []
        current_sequence = [timed[0]] if timed else []
        for previous, point in zip(timed, timed[1:]):
            seconds = (point["time"] - previous["time"]).total_seconds()
            distance = haversine((previous["lat"], previous["lon"]), (point["lat"], point["lon"]))
            instant_speed = distance / seconds * 3.6 if seconds > 0 else math.inf
            cadence = max(previous.get("cad", 0), point.get("cad", 0))
            if 0 < seconds <= 60 and instant_speed <= 12 and cadence > 0:
                current_sequence.append(point)
            else:
                if len(current_sequence) > 1:
                    active_sequences.append(current_sequence)
                current_sequence = [point]
        if len(current_sequence) > 1:
            active_sequences.append(current_sequence)

        moving_distance, moving_seconds = moving_distance_and_seconds(points)
        country["moving_distance_m"] += moving_distance
        country["moving_seconds"] += moving_seconds

        for sequence in active_sequences:
            cumulative = [0.0]
            for previous, point in zip(sequence, sequence[1:]):
                cumulative.append(cumulative[-1] + haversine((previous["lat"], previous["lon"]), (point["lat"], point["lon"])))
            right = 0
            for left in range(len(sequence)):
                right = max(right, left + 1)
                while right < len(sequence) and (sequence[right]["time"] - sequence[left]["time"]).total_seconds() < 300:
                    right += 1
                if right < len(sequence):
                    seconds = (sequence[right]["time"] - sequence[left]["time"]).total_seconds()
                    if seconds <= 360:
                        speed = (cumulative[right] - cumulative[left]) / seconds * 3.6
                        if speed_max is None or speed > speed_max["value"]:
                            speed_max = {"value": speed, **event_record(sequence[right], row)}

        for point_index, point in enumerate(points):
            position = (point["lat"], point["lon"])
            coordinate = [round(point["lon"], 5), round(point["lat"], 5)]
            if first_point is None:
                first_point = position
            last_point = position

            if route_previous_point is not None and point.get("segment_start"):
                previous_position = (route_previous_point["lat"], route_previous_point["lon"])
                gap_meters = haversine(previous_position, position)
                if gap_meters > ROUTE_GAP_METERS:
                    previous_coordinate = [
                        round(route_previous_point["lon"], 5),
                        round(route_previous_point["lat"], 5),
                    ]
                    if not route_segment or route_segment[-1] != previous_coordinate:
                        route_segment.append(previous_coordinate)
                    if not route_detail_segment or route_detail_segment[-1] != previous_coordinate:
                        route_detail_segment.append(previous_coordinate)
                    if route_segment:
                        route_segments.append(route_segment)
                    if route_detail_segment:
                        route_detail_segments.append(route_detail_segment)
                    route_gaps.append({
                        "from": previous_coordinate,
                        "to": coordinate,
                        "meters": round(gap_meters, 1),
                        "kind": "between_tracks" if point_index == 0 else "between_segments",
                    })
                    route_segment = []
                    route_detail_segment = []
                    route_last_kept = None
                    route_detail_last_kept = None

            if route_last_kept is None or haversine(route_last_kept, position) >= ROUTE_SAMPLE_METERS:
                if not route_segment or route_segment[-1] != coordinate:
                    route_segment.append(coordinate)
                route_last_kept = position
            if route_detail_last_kept is None or haversine(route_detail_last_kept, position) >= ROUTE_DETAIL_SAMPLE_METERS:
                if not route_detail_segment or route_detail_segment[-1] != coordinate:
                    route_detail_segment.append(coordinate)
                if not country["map_points"] or country["map_points"][-1] != coordinate:
                    country["map_points"].append(coordinate)
                route_detail_last_kept = position
            route_previous_point = point

            record = event_record(point, row)
            if cardinal["north"] is None or point["lat"] > cardinal["north"]["lat"]:
                cardinal["north"] = record
            if cardinal["south"] is None or point["lat"] < cardinal["south"]["lat"]:
                cardinal["south"] = record
            if cardinal["east"] is None or point["lon"] > cardinal["east"]["lon"]:
                cardinal["east"] = record
            if cardinal["west"] is None or point["lon"] < cardinal["west"]["lon"]:
                cardinal["west"] = record

            elevation = point.get("ele")
            if elevation is not None:
                if altitude_max is None or elevation > altitude_max["value"]:
                    altitude_max = {"value": elevation, **record}

            heart = point.get("hr")
            if heart is not None and heart > 0:
                heart_sum += heart
                heart_count += 1
                if heart_min is None or heart < heart_min["value"]:
                    heart_min = {"value": heart, **record}
                if heart_max is None or heart > heart_max["value"]:
                    heart_max = {"value": heart, **record}

            temperature = point.get("temp")
            if temperature is not None:
                temp_record = {"value": temperature, **record}
                if temp_max is None or temperature > temp_max:
                    temp_max = temperature
                    temp_max_records = [temp_record]
                elif temperature == temp_max:
                    temp_max_records.append(temp_record)

        track_elevation_gain = elevation_gain_from_points(points)
        elevation_gain += track_elevation_gain
        country["elevation_gain"] += track_elevation_gain
        elevation_gain_by_date[row["date"]] += track_elevation_gain
        elevation_gain_countries_by_date[row["date"]].add(row["country"])

        final = points[-1]
        final_lonlat = [round(final["lon"], 5), round(final["lat"], 5)]
        if not route_segment or route_segment[-1] != final_lonlat:
            route_segment.append(final_lonlat)
            route_last_kept = (final["lat"], final["lon"])
        if not route_detail_segment or route_detail_segment[-1] != final_lonlat:
            route_detail_segment.append(final_lonlat)
            route_detail_last_kept = (final["lat"], final["lon"])
        if not country["map_points"] or country["map_points"][-1] != final_lonlat:
            country["map_points"].append(final_lonlat)

    if route_segment:
        route_segments.append(route_segment)
    if route_detail_segment:
        route_detail_segments.append(route_detail_segment)
    route = [coordinate for segment in route_segments for coordinate in segment]
    map_cities = cities_near_route(city_reference, route_detail_segments)

    for record in [*cardinal.values(), heart_min, heart_max, altitude_max, speed_max]:
        if record:
            attach_place(record, cache, allow_network)

    temp_max_episodes = group_temperature_events(temp_max_records, cache, allow_network)
    for record in distance_milestones:
        attach_milestone_place(record, cache, allow_network)

    walking_days = sorted(by_date)
    first_day, last_day = walking_days[0], walking_days[-1]
    total_km = sum(row["km"] for row in rows)
    calendar = []
    cumulative_km = 0.0
    cursor = first_day
    while cursor <= last_day:
        daily = by_date.get(cursor, 0.0)
        cumulative_km += daily
        calendar.append({"date": cursor.isoformat(), "km": round(daily, 2), "cumulative": round(cumulative_km, 2)})
        cursor += timedelta(days=1)

    streak_days, streak_start, streak_end = longest_streak(walking_days)
    gaps = [(right - left).days - 1 for left, right in zip(walking_days, walking_days[1:])]
    longest_gap = max(gaps, default=0)
    gap_index = gaps.index(longest_gap) if gaps else 0
    gap_start = walking_days[gap_index] + timedelta(days=1) if gaps else first_day
    gap_end = walking_days[gap_index + 1] - timedelta(days=1) if gaps else first_day
    longest_stage = max(rows, key=lambda row: row["km"])

    elevation_gain_max_day = None
    if elevation_gain_by_date:
        gain_date, gain_value = max(elevation_gain_by_date.items(), key=lambda item: item[1])
        country_order = [name for name, _ in sorted(countries.items(), key=lambda item: item[1]["first"])]
        elevation_gain_max_day = {
            "date": gain_date.isoformat(),
            "m": round(gain_value / 100) * 100,
            "countries": [name for name in country_order if name in elevation_gain_countries_by_date[gain_date]],
        }

    apply_known_territory_arrivals(territory_timeline, countries)
    country_data = []
    for name, values in sorted(countries.items(), key=lambda item: item[1]["first"]):
        map_point = values["map_points"][len(values["map_points"]) // 2]
        country_data.append({
            "name": name,
            "km": round(values["km"], 1),
            "stages": len(values["track_days"]),
            "natural_days": (values["last"] - values["first"]).days + 1,
            "average_speed_kmh": round(values["moving_distance_m"] / values["moving_seconds"] * 3.6, 1)
            if values["moving_seconds"] else None,
            "average_stage_km": round(values["km"] / len(values["track_days"]), 1),
            "elevation_gain_m": round(values["elevation_gain"] / 100) * 100,
            "map_lon": map_point[0],
            "map_lat": map_point[1],
        })
    month_data = [
        {
            "key": key,
            "label": MONTHS_CA[int(key[5:7]) - 1],
            "km": round(values["km"], 1),
            "days": len(values["days"]),
            "average": round(values["km"] / len(values["days"]), 1),
        }
        for key, values in sorted(months.items())
    ]

    straight_km = haversine(first_point, last_point) / 1000 if first_point and last_point else 0
    routes_digest = hashlib.sha256((source / "routes.csv").read_bytes()).hexdigest()[:16]
    aerobic_evolution = build_aerobic_evolution(aerobic_windows, first_day, last_day)
    return {
        "meta": {
            "title": "La volta al món a peu",
            "traveller": "Enric Luzan",
            "source_url": SOURCE_URL,
            "data_as_of": last_day.isoformat(),
            "updated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "source_updated_at": source_latest_time.astimezone(timezone.utc).isoformat() if source_latest_time else None,
            "source_fingerprint": routes_digest,
            "current_territory": current_territory,
            "journey_start_date": JOURNEY_START.isoformat(),
        },
        "summary": {
            "total_km": round(total_km, 1),
            "walking_days": len(walking_days),
            "natural_days": (last_day - first_day).days + 1,
            "walking_average_km": round(total_km / len(walking_days), 1),
            "natural_average_km": round(total_km / ((last_day - first_day).days + 1), 1),
            "tracks": len(rows),
            "territories": len(countries),
            "first_date": first_day.isoformat(),
            "last_date": last_day.isoformat(),
            "straight_km": round(straight_km, 1),
            "route_ratio": round(total_km / straight_km, 2) if straight_km else None,
        },
        "route": route,
        "route_segments": route_segments,
        "route_detail_segments": route_detail_segments,
        "route_gaps": route_gaps,
        "map_cities": map_cities,
        "calendar": calendar,
        "distance_milestones": distance_milestones,
        "countries": country_data,
        "territory_timeline": territory_timeline,
        "months": month_data,
        "geographic_extremes": cardinal,
        "temperature": {
            "max": temp_max,
            "max_episodes": temp_max_episodes,
        },
        "heart_rate": {
            "average": round(heart_sum / heart_count) if heart_count else None,
            "min": heart_min,
            "max": heart_max,
        },
        "aerobic_evolution": aerobic_evolution,
        "milestones": {
            "longest_stage": {
                "km": round(longest_stage["km"], 1),
                "date": longest_stage["date"].isoformat(),
                "country": longest_stage["country"],
            },
            "longest_streak": {
                "days": streak_days,
                "start": streak_start.isoformat(),
                "end": streak_end.isoformat(),
            },
            "longest_pause": {
                "days": longest_gap,
                "start": gap_start.isoformat(),
                "end": gap_end.isoformat(),
            },
            "altitude_max": altitude_max,
            "elevation_gain_m": round(elevation_gain / 100) * 100,
            "elevation_gain_max_day": elevation_gain_max_day,
            "speed_max_5min": speed_max,
        },
        "digital_trace": {
            "gps_points": gps_points,
            "sampled_hours": round(continuous_seconds / 3600),
            "typical_interval_seconds": round(short_gap_seconds / short_gap_count, 2) if short_gap_count else None,
            "continuous_gap_limit_seconds": 3600,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, help="Carpeta local del repositori GPX-LVM")
    parser.add_argument("--no-geocode", action="store_true", help="No consulta nous topònims")
    parser.add_argument("--no-youtube", action="store_true", help="Conserva el catàleg de YouTube sense consultar-lo")
    parser.add_argument("--youtube-only", action="store_true", help="Renova només el catàleg de YouTube sense descarregar GPX")
    args = parser.parse_args()

    project = Path(__file__).resolve().parents[1]
    cache_path = project / "data" / "geocode-cache.json"
    cities_path = project / "data" / "major-cities.json"
    output_path = project / "data" / "stats.json"
    previous_stats = json.loads(output_path.read_text(encoding="utf-8")) if output_path.exists() else {}
    def write_video_ids(stats):
        ids = sorted({video["id"] for video in stats.get("youtube", {}).get("videos", [])})
        (project / "data" / "youtube-video-ids.txt").write_text("\n".join(ids) + "\n", encoding="utf-8")

    if args.youtube_only:
        if not previous_stats or args.no_youtube:
            parser.error("--youtube-only requereix dades existents i una consulta de YouTube")
        catalog = update_catalog(previous_stats.get("youtube"), include_feed=True)
        if catalog != previous_stats.get("youtube"):
            previous_stats["youtube"] = catalog
            previous_stats["meta"]["updated_at"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
            output_path.write_text(json.dumps(previous_stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        write_video_ids(previous_stats)
        print("Catàleg de YouTube comprovat; dades GPX intactes.")
        return
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    city_reference = json.loads(cities_path.read_text(encoding="utf-8"))["cities"]
    temporary = None
    try:
        if args.source:
            source = args.source.resolve()
        else:
            source, temporary = download_source()
        stats = build_stats(source, cache, not args.no_geocode, city_reference)
        if args.no_youtube:
            stats["youtube"] = previous_stats.get("youtube", {})
        else:
            stats["youtube"] = update_catalog(previous_stats.get("youtube"), include_feed=True)

        # `updated_at` descriu l'última actualització real de les dades, no cada
        # intent de comprovació. Si tot el contingut calculat és idèntic al que
        # ja hi havia, conservem la marca temporal anterior perquè el fitxer no
        # generi un commit ni una publicació buits.
        if output_path.exists():
            comparable_previous = json.loads(json.dumps(previous_stats))
            comparable_current = json.loads(json.dumps(stats))
            comparable_previous.get("meta", {}).pop("updated_at", None)
            comparable_current.get("meta", {}).pop("updated_at", None)
            if comparable_current == comparable_previous:
                stats["meta"]["updated_at"] = previous_stats.get("meta", {}).get("updated_at")

        output_path.write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        write_video_ids(stats)
        (project / "data" / "source-fingerprint.txt").write_text(
            stats["meta"]["source_fingerprint"] + "\n", encoding="utf-8"
        )
        cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"Dades actualitzades fins al {stats['meta']['data_as_of']}: {stats['summary']['total_km']:.1f} km")
    finally:
        if temporary:
            shutil.rmtree(temporary, ignore_errors=True)


if __name__ == "__main__":
    main()

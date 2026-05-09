"""SQLite-backed track history and zone layer persistence."""

import json
import os
import sqlite3
import threading
import time

from config import DATA_DIR, TRACK_DB_PATH, TRACK_SAMPLE_INTERVAL_SEC

TRACK_DB_LOCK = threading.Lock()
TRACK_LAST_PERSISTED_AT = {"ts": 0.0}


def track_db_connection():
    os.makedirs(DATA_DIR, exist_ok=True)
    connection = sqlite3.connect(TRACK_DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def init_track_db():
    with TRACK_DB_LOCK:
        with track_db_connection() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS track_points (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    member_id TEXT NOT NULL,
                    member_name TEXT NOT NULL,
                    lng REAL NOT NULL,
                    lat REAL NOT NULL,
                    preview_x REAL NOT NULL,
                    preview_y REAL NOT NULL,
                    speed_mps REAL NOT NULL,
                    fatigue_score REAL NOT NULL,
                    heart_rate REAL,
                    blood_oxygen REAL,
                    temperature REAL,
                    risk_level TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    created_ts REAL NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_track_member_time ON track_points(member_id, created_ts)"
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS zone_layers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    label TEXT NOT NULL,
                    severity REAL NOT NULL,
                    path_json TEXT NOT NULL,
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            existing_columns = {row[1] for row in connection.execute("PRAGMA table_info(track_points)").fetchall()}
            for column_name, column_type in (
                ("heart_rate", "REAL"),
                ("blood_oxygen", "REAL"),
                ("temperature", "REAL"),
            ):
                if column_name not in existing_columns:
                    connection.execute(f"ALTER TABLE track_points ADD COLUMN {column_name} {column_type}")


def persist_track_snapshot(members, timestamp=None, force=False):
    if not members:
        return
    now = float(timestamp or time.time())
    if not force and now - TRACK_LAST_PERSISTED_AT["ts"] < TRACK_SAMPLE_INTERVAL_SEC:
        return

    rows = [
        (
            member["id"],
            member["name"],
            float(member["lng"]),
            float(member["lat"]),
            float(member["point"][0]),
            float(member["point"][1]),
            float(member.get("speedMps", 0.0)),
            float(member.get("fatigueScore", 0.0)),
            float(member.get("heartRate", 0.0)),
            float(member.get("bloodOxygen", 0.0)),
            float(member.get("temperature", 0.0)),
            str(member.get("riskLevel") or "normal"),
            iso_timestamp(now),
            now,
        )
        for member in members
    ]
    with TRACK_DB_LOCK:
        with track_db_connection() as connection:
            connection.executemany(
                """
                INSERT INTO track_points (
                    member_id, member_name, lng, lat, preview_x, preview_y,
                    speed_mps, fatigue_score, heart_rate, blood_oxygen, temperature,
                    risk_level, created_at, created_ts
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
    TRACK_LAST_PERSISTED_AT["ts"] = now


def get_track_history(member_id, minutes=30, limit=240):
    minutes = max(5, min(int(minutes), 180))
    since_ts = time.time() - minutes * 60.0
    with TRACK_DB_LOCK:
        with track_db_connection() as connection:
            rows = connection.execute(
                """
                SELECT member_id, member_name, lng, lat, preview_x, preview_y,
                       speed_mps, fatigue_score, heart_rate, blood_oxygen,
                       temperature, risk_level, created_at, created_ts
                FROM track_points
                WHERE member_id = ? AND created_ts >= ?
                ORDER BY created_ts ASC
                LIMIT ?
                """,
                (member_id, since_ts, int(limit)),
            ).fetchall()

    from utils.geo import path_distance_from_points

    points = [
        {
            "memberId": row["member_id"],
            "memberName": row["member_name"],
            "wgs84": [float(row["lng"]), float(row["lat"])],
            "point": [float(row["preview_x"]), float(row["preview_y"])],
            "speedMps": round(float(row["speed_mps"]), 2),
            "fatigueScore": round(float(row["fatigue_score"]), 1),
            "heartRate": round(float(row["heart_rate"] or 0.0), 1),
            "bloodOxygen": round(float(row["blood_oxygen"] or 0.0), 1),
            "temperature": round(float(row["temperature"] or 0.0), 1),
            "riskLevel": row["risk_level"],
            "createdAt": row["created_at"],
            "createdTs": float(row["created_ts"]),
        }
        for row in rows
    ]
    distance_m = path_distance_from_points([point["wgs84"] for point in points]) if len(points) > 1 else 0.0
    return {
        "memberId": member_id,
        "memberName": points[-1]["memberName"] if points else member_id,
        "minutes": minutes,
        "points": points,
        "summary": {
            "samples": len(points),
            "distanceM": round(distance_m, 1),
            "distanceKm": round(distance_m / 1000.0, 3),
            "startAt": points[0]["createdAt"] if points else None,
            "endAt": points[-1]["createdAt"] if points else None,
            "maxFatigue": max((point["fatigueScore"] for point in points), default=0.0),
        },
    }


def zone_anchor(path):
    xs = [point[0] for point in path]
    ys = [point[1] for point in path]
    return [round(float(sum(xs) / len(xs)), 6), round(float(sum(ys) / len(ys)), 6)] if path else [0.5, 0.5]


def list_zone_layers():
    with TRACK_DB_LOCK:
        with track_db_connection() as connection:
            rows = connection.execute(
                """
                SELECT id, kind, label, severity, path_json, active, created_at, updated_at
                FROM zone_layers
                WHERE active = 1
                ORDER BY updated_at DESC, id DESC
                """
            ).fetchall()

    zones = []
    for row in rows:
        try:
            path = json.loads(row["path_json"])
        except Exception:
            path = []
        if not isinstance(path, list) or len(path) < 3:
            continue
        zones.append(
            {
                "id": int(row["id"]),
                "kind": row["kind"],
                "label": row["label"],
                "severity": round(float(row["severity"]), 3),
                "path": path,
                "anchor": zone_anchor(path),
                "createdAt": row["created_at"],
                "updatedAt": row["updated_at"],
            }
        )
    return zones


def create_zone_layer(kind, label, severity, path):
    now = iso_timestamp(time.time())
    severity = float(severity)
    payload = json.dumps(path, ensure_ascii=False)
    with TRACK_DB_LOCK:
        with track_db_connection() as connection:
            connection.execute(
                """
                INSERT INTO zone_layers (kind, label, severity, path_json, active, created_at, updated_at)
                VALUES (?, ?, ?, ?, 1, ?, ?)
                """,
                (kind, label, severity, payload, now, now),
            )


def delete_zone_layer(zone_id):
    with TRACK_DB_LOCK:
        with track_db_connection() as connection:
            connection.execute("DELETE FROM zone_layers WHERE id = ?", (int(zone_id),))


def clear_zone_layers():
    with TRACK_DB_LOCK:
        with track_db_connection() as connection:
            connection.execute("DELETE FROM zone_layers")


def iso_timestamp(ts):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(ts))


# Initialise on module load
init_track_db()

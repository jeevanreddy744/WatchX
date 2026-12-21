"""Local WatchX history. Each video import owns a separate track namespace."""
import csv
import math
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_start(value):
    if not value:
        return None
    start = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    return start.astimezone()


def connect(folder):
    folder = Path(folder)
    folder.mkdir(exist_ok=True, parents=True)
    db = sqlite3.connect(folder / "watchx.sqlite3", timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS sessions (
            session_id TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            camera_id TEXT NOT NULL,
            location TEXT NOT NULL,
            started_at TEXT,
            imported_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS detections (
            event_id INTEGER PRIMARY KEY,
            session_id TEXT NOT NULL REFERENCES sessions,
            time_seconds REAL, frame INTEGER NOT NULL,
            vehicle_id INTEGER NOT NULL, vehicle_type TEXT NOT NULL,
            plate TEXT NOT NULL, ocr_confidence REAL, votes INTEGER,
            detected_at TEXT,
            UNIQUE(session_id, frame, vehicle_id, plate)
        );
        CREATE INDEX IF NOT EXISTS plate_lookup ON detections(plate);
    """)
    try:
        from watchx_ops import setup
        setup(db)
        migrate(db, folder / "watchx_records.csv")
    except Exception:
        db.close()
        raise
    return db


def migrate(db, path):
    if not path.is_file() or path.stat().st_size == 0:
        return
    with db:
        created = db.execute(
            "INSERT OR IGNORE INTO sessions VALUES ('legacy', ?, 'Unknown', 'Unknown', NULL, ?)",
            (path.name, utc_now()))
        if not created.rowcount:
            return
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            required = "time_seconds frame vehicle_id vehicle_type plate ocr_confidence votes".split()
            if not set(required).issubset(reader.fieldnames or []):
                raise ValueError("Unrecognized watchx_records.csv header. Original file preserved.")
            for row in reader:
                db.execute("""INSERT OR IGNORE INTO detections
                    (session_id,time_seconds,frame,vehicle_id,vehicle_type,plate,ocr_confidence,votes)
                    VALUES ('legacy',?,?,?,?,?,?,?)""",
                    (float(row["time_seconds"]), int(row["frame"]), int(row["vehicle_id"]),
                     row["vehicle_type"], row["plate"], float(row["ocr_confidence"]), int(row["votes"])))


def start_session(db, source, camera="", location="", start=""):
    sid = uuid4().hex
    origin = parse_start(start)
    with db:
        db.execute("INSERT INTO sessions VALUES (?,?,?,?,?,?)",
                   (sid, Path(source).name, camera.strip() or "Unknown",
                    location.strip() or "Unknown", origin.isoformat() if origin else None, utc_now()))
        db.execute("""INSERT INTO positions SELECT ?,lat,lon FROM cameras
                      WHERE id=? AND location=?""", (sid, camera.strip(), location.strip()))
    return sid


def evidence_root(folder, sid):
    root = Path(folder) / "evidence"
    if sid == "legacy":
        return root
    if len(sid) != 32 or any(c not in "0123456789abcdef" for c in sid):
        raise ValueError("Invalid session ID")
    return root / sid


def record(db, sid, frame, fps, vehicle_id, vehicle_type, plate, confidence, votes, *, received=None, elapsed=None):
    # Capture frame numbers are one-based. The first frame is at t=0.
    offset = (frame - 1) / fps if math.isfinite(fps) and fps > 0 else None
    origin = db.execute("SELECT started_at FROM sessions WHERE session_id=?", (sid,)).fetchone()[0]
    detected = None
    if received is not None:
        detected = received.astimezone().isoformat(sep=" ", timespec="milliseconds")
        offset = elapsed
    elif origin and offset is not None:
        detected = (datetime.fromisoformat(origin) + timedelta(seconds=offset)).isoformat(
            sep=" ", timespec="milliseconds")
    with db:
        db.execute("""INSERT INTO detections
            (session_id,time_seconds,frame,vehicle_id,vehicle_type,plate,ocr_confidence,votes,detected_at)
            VALUES (?,?,?,?,?,?,?,?,?)""",
            (sid, round(offset, 3) if offset is not None else None, frame, vehicle_id,
             vehicle_type, plate, confidence, votes, detected))


def records(db):
    return [dict(row) for row in db.execute("""
        SELECT * FROM detections JOIN sessions USING(session_id) ORDER BY event_id DESC
    """)]

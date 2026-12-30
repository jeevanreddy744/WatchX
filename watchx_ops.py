"""Shared local accounts, watchlist, sighting reports and camera metadata."""
import csv
from datetime import datetime
import hashlib
import hmac
import html
import os
import re
import time
from pathlib import Path

from watchx_store import utc_now


def setup(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users(
      name TEXT PRIMARY KEY, role TEXT, salt BLOB, digest BLOB,
      enabled INTEGER DEFAULT 1, failures INTEGER DEFAULT 0, locked REAL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS audit(at TEXT, actor TEXT, action TEXT);
    CREATE TABLE IF NOT EXISTS cameras(
      id TEXT PRIMARY KEY, location TEXT, lat REAL, lon REAL, device TEXT);
    CREATE TABLE IF NOT EXISTS positions(
      session_id TEXT PRIMARY KEY, lat REAL, lon REAL);
    CREATE TABLE IF NOT EXISTS watchlist(plate TEXT PRIMARY KEY, note TEXT);
    CREATE TABLE IF NOT EXISTS alerts(
      event_id INTEGER PRIMARY KEY, note TEXT, reviewed_by TEXT, reviewed_at TEXT);
    CREATE TRIGGER IF NOT EXISTS capture_alert AFTER INSERT ON detections
    WHEN NEW.session_id != 'legacy' BEGIN
      INSERT INTO alerts(event_id,note)
      SELECT NEW.event_id,note FROM watchlist WHERE plate=NEW.plate;
    END;
    """)


def audit(db, actor, action):
    db.execute("INSERT INTO audit VALUES(?,?,?)", (utc_now(), actor, action))


def role(db, actor):
    row = db.execute("SELECT role FROM users WHERE name=? AND enabled=1", (actor,)).fetchone()
    return row[0] if row else None


def require(db, actor, *roles):
    if role(db, actor) not in roles:
        raise PermissionError("This account cannot perform that action.")


def digest(secret, salt):
    return hashlib.pbkdf2_hmac("sha256", secret.encode(), salt, 600000)


def add_user(db, actor, name, password, access):
    name = name.strip().upper()
    if not re.fullmatch(r"[A-Z0-9_.-]{2,32}", name) or len(password.strip()) < 12:
        raise ValueError("Use a 2–32 character ID and a password of at least 12 characters.")
    if access not in ("Admin", "Operator", "Viewer"):
        raise ValueError("Choose Admin, Operator or Viewer.")
    salt = os.urandom(16)
    hashed = digest(password, salt)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if actor is None:
            if access != "Admin" or db.execute("SELECT 1 FROM users").fetchone():
                raise PermissionError("Setup is already complete.")
        else:
            require(db, actor, "Admin")
        db.execute("INSERT INTO users(name,role,salt,digest) VALUES(?,?,?,?)",
                   (name, access, salt, hashed))
        audit(db, actor or name, f"Created {access} {name}")


def toggle_user(db, actor, name):
    with db:
        require(db, actor, "Admin")
        if name == actor:
            raise ValueError("You cannot disable your own account.")
        db.execute("UPDATE users SET enabled=1-enabled WHERE name=?", (name,))
        audit(db, actor, "Toggled access for " + name)


def login(db, name, password):
    with db:
        row = db.execute("SELECT * FROM users WHERE name=?", (name,)).fetchone()
        now = time.time()
        match = hmac.compare_digest(digest(password, row["salt"] if row else bytes(16)),
                                    row["digest"] if row else bytes(32))
        ok = bool(row and row["enabled"] and row["locked"] <= now and match)
        if row and row["locked"] <= now:
            n = 0 if ok else row["failures"] + 1
            db.execute("UPDATE users SET failures=?,locked=? WHERE name=?",
                       (n % 5, now + 60 if n >= 5 else 0, name))
        audit(db, name if row else "unknown", "Sign in" if ok else "Sign in failed")
    return ok


def save_camera(db, actor, key, location, coords, device):
    require(db, actor, "Admin", "Operator")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", key):
        raise ValueError("Camera IDs allow letters, digits, underscores and hyphens.")
    if device != "RTSP" and not re.fullmatch(r"[0-9]{1,2}", device):
        raise ValueError("Enter RTSP or a webcam number.")
    lat = lon = None
    if coords.strip():
        lat, lon = map(float, coords.split(","))
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("Invalid coordinates.")
    with db:
        db.execute("INSERT OR REPLACE INTO cameras VALUES (?,?,?,?,?)",
                   (key, location.strip(), lat, lon, device))
        audit(db, actor, "Saved camera " + key)


def watch(db, actor, plate, note):
    require(db, actor, "Admin", "Operator")
    plate = plate.upper().replace(" ", "").replace("-", "")
    if not re.fullmatch("[A-Z0-9]{4,15}", plate):
        raise ValueError("Enter a full plate number.")
    with db:
        if note is None:
            db.execute("DELETE FROM watchlist WHERE plate=?", (plate,))
        else:
            db.execute("INSERT OR REPLACE INTO watchlist VALUES(?,?)", (plate, note))
        audit(db, actor, ("Removed " if note is None else "Watchlisted ") + plate)


def review(db, actor, event_id):
    require(db, actor, "Admin", "Operator")
    with db:
        db.execute("UPDATE alerts SET reviewed_by=?,reviewed_at=? WHERE event_id=? AND reviewed_by IS NULL",
                   (actor, utc_now(), event_id))
        audit(db, actor, f"Reviewed candidate {event_id}")


def sightings(db, plate="", camera="", day=""):
    if day:
        day = datetime.strptime(day, "%Y-%m-%d").date().isoformat()
    plate = "".join(plate.upper().split()).replace("-", "")
    rows = db.execute("""
      SELECT d.event_id,d.plate,d.detected_at,s.camera_id,s.location,d.vehicle_type,
             d.ocr_confidence,d.frame,d.time_seconds,s.source,d.session_id,p.lat,p.lon
      FROM detections d JOIN sessions s USING(session_id) LEFT JOIN positions p USING(session_id)
      WHERE (?='' OR d.plate=?) AND (?='' OR s.camera_id=?)
      AND (?='' OR substr(d.detected_at,1,10)=?)
      ORDER BY d.detected_at IS NULL,julianday(d.detected_at),d.event_id
    """, (plate, plate, camera, camera, day, day))
    return [dict(r) for r in rows]


def report(path, rows):
    if not rows:
        raise ValueError("No matching sightings.")
    def safe(value):
        if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
        return value
    columns = list(rows[0])
    if any(set(row) != set(columns) for row in rows):
        raise ValueError("Inconsistent report columns.")
    with Path(path).open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.writer(out)
        writer.writerow([safe(k) for k in columns])
        for r in rows:
            writer.writerow([safe(v) for v in (r[k] for k in columns)])


def map_html(rows):
    if not rows or len({r["plate"] for r in rows}) != 1:
        raise ValueError("Filter by one exact plate first.")
    points = [(i, r) for i, r in enumerate(rows, 1)
              if r["detected_at"] and r["lat"] is not None and r["lon"] is not None]
    if not points:
        raise ValueError("No timed sightings with saved camera coordinates.")
    from math import cos, radians
    west = min(r["lon"] for _, r in points)
    north = max(r["lat"] for _, r in points)
    factor = cos(radians(north))
    xy = [(i, (r["lon"]-west)*factor, north-r["lat"]) for i, r in points]
    dx, dy = max(x for _, x, _ in xy), max(y for _, _, y in xy)
    scale = min(780/max(dx, .000001), 360/max(dy, .000001))
    graphic = []
    prev = None
    labels = {}
    for i, x, y in xy:
        x, y = 450+(x-dx/2)*scale, 230+(y-dy/2)*scale
        if prev and prev[0]+1 == i:
            graphic.append(f'<line x1="{prev[1]}" y1="{prev[2]}" x2="{x}" y2="{y}" stroke="#19768c" stroke-width="3" stroke-dasharray="7 6"/>')
        prev = i, x, y
        labels.setdefault((x, y), []).append(str(i))
    for (x, y), ids in labels.items():
        label = ",".join(ids[:3]) + ("…" if len(ids)>3 else "")
        graphic.append(f'<circle cx="{x}" cy="{y}" r="8" fill="#194b76"/><text x="{x}" y="{y-15}" text-anchor="middle">{label}</text>')
    fields = ["plate","detected_at","camera_id","location","lat","lon","ocr_confidence"]
    table = "".join(f"<tr><td>{i}</td>" + "".join("<td>" + html.escape(str(r[k] if r[k] is not None else "Unknown")) + "</td>" for k in fields) + "</tr>" for i,r in enumerate(rows,1))
    return f"""<!doctype html><meta charset="utf-8"><title>WatchX sightings</title>
    <style>body{{max-width:1050px;margin:36px auto;font:16px system-ui;color:#142c44}}
    table{{border-collapse:collapse;width:100%}}th,td{{text-align:left;padding:9px;border-bottom:1px solid #ccd}}
    svg{{background:#eef5f7;width:100%}}</style>
    <h1>WatchX · Camera sightings</h1><p>Verify OCR matches against the images.
    Dashed lines show observation order only. The actual road travelled and vehicle identity are unconfirmed.
    North is up. {len(rows)-len(points)} sightings lack time or coordinates and appear only in the table.</p>
    <svg viewBox="0 0 900 460">{''.join(graphic)}</svg>
    <table><tr><th>#</th><th>Plate</th><th>Recorded time</th><th>Camera</th><th>Location</th><th>Lat</th><th>Lon</th><th>Confidence</th></tr>{table}</table>"""

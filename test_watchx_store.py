import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import watchx_store as store

HEADER = "time_seconds,frame,vehicle_id,vehicle_type,plate,ocr_confidence,votes\n"


class HistoryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.csv = self.folder / "watchx_records.csv"

    def open_db(self):
        db = store.connect(self.folder)
        self.addCleanup(db.close)
        return db

    def add(self, db, camera="Gate 1", fps=25):
        sid = store.start_session(db, "test.mp4", camera, "North", "2026-12-01 23:59:59")
        store.record(db, sid, 26, fps, 7, "Car", "AB12CD3456", .91, 2)
        return sid

    def test_repeat_import(self):
        db = self.open_db()
        for camera in ["Gate 1", "Gate 2"]:
            sid = self.add(db, camera)
            root = store.evidence_root(self.folder, sid) / "vehicles"
            root.mkdir(parents=True)
            (root / "vehicle_7_frame_26.jpg").write_text(camera)
        rows = store.records(self.open_db())
        self.assertEqual(len(rows), 2)
        for row in rows:
            root = store.evidence_root(self.folder, row["session_id"])
            self.assertEqual((root / "vehicles/vehicle_7_frame_26.jpg").read_text(), row["camera_id"])
            self.assertTrue(row["detected_at"].startswith("2026-12-02 00:00:00"))
            self.assertEqual(row["location"], "North")

    def test_migration_once(self):
        original = HEADER + "1.04,26,7,Car,AB12CD3456,0.92,3\n"
        self.csv.write_text(original)
        self.add(self.open_db())
        rows = store.records(self.open_db())
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[-1]["session_id"], "legacy")
        self.assertIsNone(rows[-1]["detected_at"])
        self.assertEqual(self.csv.read_text(), original)
        self.assertEqual(store.evidence_root(self.folder, "legacy"), self.folder / "evidence")

    def test_invalid_csv_rolls_back(self):
        valid = HEADER + "1,26,7,Car,AB12CD3456,0.92,3\n"
        self.csv.write_text(valid + "broken\n")
        with self.assertRaises(ValueError):
            self.open_db()
        self.csv.write_text(valid)
        self.assertEqual(len(store.records(self.open_db())), 1)

    def test_unknown_clock(self):
        db = self.open_db()
        self.add(db, fps=0)
        sid = store.start_session(db, "clip.mp4")
        store.record(db, sid, 1, 25, 7, "Car", "AB12CD3456", .91, 2)
        rows = store.records(db)
        self.assertEqual(rows[0]["time_seconds"], 0)
        self.assertIsNone(rows[1]["time_seconds"])
        self.assertTrue(all(r["detected_at"] is None for r in rows))
        with self.assertRaises(ValueError):
            store.parse_start("wrong date")

    def test_refresh_signal(self):
        reader, writer = self.open_db(), self.open_db()
        before = reader.execute("PRAGMA data_version").fetchone()[0]
        self.add(writer)
        self.assertNotEqual(before, reader.execute("PRAGMA data_version").fetchone()[0])
        self.assertEqual(len(store.records(reader)), 1)

    @unittest.skipUnless(os.getenv("DISPLAY"), "Requires X display")
    def test_dashboard(self):
        with patch.dict(os.environ, WATCHX_DATA_DIR=str(self.folder)):
            import dashboard
            from PIL import Image
            db = self.open_db()
            self.add(db)
            sid = self.add(db, "Gate 2")
            folder = store.evidence_root(self.folder, sid) / "vehicles"
            folder.mkdir(parents=True)
            image = folder / "vehicle_7_frame_26.jpg"
            Image.new("RGB", (64, 64)).save(image)
            root = dashboard.tk.Tk()
            self.addCleanup(root.destroy)
            app = dashboard.WatchXDashboard(root, "test")
            self.addCleanup(app.db.close)
            self.assertEqual(len(app.tree.get_children()), 2)
            app.search_entry.insert(0, "Gate 2")
            app.search_records()
            item, = app.tree.get_children()
            app.tree.selection_set(item)
            with patch.object(Image, "open", wraps=Image.open) as opened:
                app.show_vehicle_details()
                opened.assert_any_call(image)
            root.update_idletasks()


if __name__ == "__main__":
    unittest.main()

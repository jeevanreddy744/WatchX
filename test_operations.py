from contextlib import closing
import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import watchx_store as store
import watchx_ops as ops


class Operations(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.db = store.connect(self.path)
        self.addCleanup(self.db.close)
        ops.add_user(self.db,None,"BOSS","a private local passphrase","Admin")

    def event(self, camera, plate="AB12CD3456", start="2026-01-01 10:00:00"):
        with closing(store.connect(self.path)) as worker:
            sid = store.start_session(worker,"test.mp4",camera,"Gate",start)
            store.record(worker,sid,1,25,1,"Car",plate,.9,3)

    def test_roles_and_revocation(self):
        db = self.db
        with self.assertRaises(PermissionError):
            ops.add_user(db,None,"OTHER","second password","Admin")
        ops.add_user(db,"BOSS","READ","limited viewer","Viewer")
        with self.assertRaises(PermissionError):
            ops.watch(db,"READ","AB12CD3456","case")
        with self.assertRaises(PermissionError):
            ops.save_camera(db,"READ","A","Gate","","0")
        self.assertTrue(ops.login(db,"READ","limited viewer"))
        ops.toggle_user(db,"BOSS","READ")
        self.assertFalse(ops.login(db,"READ","limited viewer"))
        self.assertFalse(ops.role(db,"READ"))
        self.assertTrue(db.execute("SELECT count(*) FROM audit").fetchone()[0]>=5)

    def test_lockout_and_salt(self):
        ops.add_user(self.db,"BOSS","SECOND","a private local passphrase","Operator")
        keys = self.db.execute("SELECT digest FROM users").fetchall()
        self.assertNotEqual(keys[0][0],keys[1][0])
        for _ in range(5):
            self.assertFalse(ops.login(self.db,"SECOND","bad"))
        self.assertFalse(ops.login(self.db,"SECOND","a private local passphrase"))

    def test_alerts_from_other_process_connection(self):
        ops.watch(self.db,"BOSS","ab 12-cd3456","Verify")
        self.event("A","AB12CD3457")
        self.event("B")
        ops.watch(self.db,"BOSS","AB12CD3456",None)
        self.event("C")
        alerts = list(self.db.execute("SELECT * FROM alerts"))
        self.assertEqual(len(alerts),1)
        self.assertEqual(alerts[0]["event_id"],2)
        ops.review(self.db,"BOSS",2)
        self.assertEqual(self.db.execute("SELECT reviewed_by FROM alerts").fetchone()[0],"BOSS")

    def test_sightings(self):
        for key, coords in [("A","17.3,78.5"),("B","17.4,78.6")]:
            ops.save_camera(self.db,"BOSS",key,"Gate",coords,"RTSP")
        self.event("A")
        self.event("B",start="2026-01-01 09:00:00")
        self.event("A",start="")
        ops.save_camera(self.db,"BOSS","A","Gate","18,79","0")
        rows = ops.sightings(self.db,"AB12CD3456")
        self.assertEqual([r["camera_id"] for r in rows],["B","A","A"])
        self.assertEqual(rows[1]["lat"],17.3)
        self.assertEqual(len(ops.sightings(self.db,camera="A",day="2026-01-01")),1)
        rows[0]["location"]="<b>Gate</b>"
        doc = ops.map_html(rows)
        self.assertIn("<line ",doc)
        self.assertIn("&lt;b&gt;",doc)
        self.assertIn("1 sightings lack",doc)

    def test_csv_and_unknown_positions(self):
        self.event("A")
        rows = ops.sightings(self.db)
        with self.assertRaises(ValueError):
            ops.map_html(rows)
        rows[0]["source"]="=3+4"
        ops.report(self.path/"test.csv",rows)
        with (self.path/"test.csv").open(encoding="utf-8-sig") as stream:
            self.assertEqual(next(csv.DictReader(stream))["source"],"'=3+4")

    def test_search_normalizes_user_input(self):
        self.event("Gate")
        self.assertEqual(len(ops.sightings(self.db," ab 12-cd3456 ",day="2026-1-1")),1)

    def test_export_aligns_columns(self):
        path = self.path / "rows.csv"
        ops.report(path, [{"camera":"A","plate":"TEST1"},{"plate":"TEST2","camera":"B"}])
        with path.open(encoding="utf-8-sig") as stream:
            self.assertEqual(list(csv.DictReader(stream))[1], {"camera":"B","plate":"TEST2"})

    def test_bad_export_preserves_previous_file(self):
        path = self.path / "rows.csv"
        path.write_text("previous")
        with self.assertRaises(ValueError):
            ops.report(path, [{"a":1},{"b":2}])
        self.assertEqual(path.read_text(),"previous")

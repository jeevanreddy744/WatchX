import base64
from contextlib import closing, redirect_stdout
from datetime import datetime, timezone
import io
import os
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import patch, MagicMock

import cv2
import numpy as np
import watchx_live as live
import watchx_store as store


class LiveTests(unittest.TestCase):
    def test_source(self):
        self.assertEqual(live.parse_source("0"), 0)
        uri = "rtsp://example.invalid:8554/live"
        self.assertEqual(live.parse_source(uri), uri)
        for bad in ("-1", "", "http://example.invalid/", "rtsp://", "rtsp://host:99999"):
            with self.assertRaises(ValueError):
                live.parse_source(bad)

    def test_reconnect_and_stop(self):
        logs = []
        first, second = MagicMock(), MagicMock()
        first.read.return_value = (False, None)
        second.read.side_effect = [(True, np.zeros((6, 6, 3), np.uint8)), (False, None)]
        camera = live.Camera(0, logs.append, MagicMock(side_effect=[first, second]))
        with closing(iter(camera)) as frames:
            generation, number, stamp, offset, frame = next(frames)
            self.assertEqual((generation, number, offset), (2, 1, 0))
            self.assertTrue(stamp.tzinfo)
        self.assertIn("Retrying in 1s", logs)
        self.assertIn("Connected", logs)
        self.assertFalse(camera.worker.is_alive())
        first.release.assert_called_once()
        second.release.assert_called_once()

    def test_preview(self):
        out = io.StringIO()
        with redirect_stdout(out):
            live.preview(np.zeros((540, 960, 3), np.uint8),
                         [dict(box=(10, 30, 300, 250), name="Car")])
        jpg = base64.b64decode(out.getvalue().split(":")[1])
        image = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
        self.assertEqual(image.shape[:2], (450, 800))
        self.assertGreater(image.max(), 150)

    def test_pipeline(self):
        # Exercise actual OCR script with deterministic model results and two connections.
        car = Obj(cls=[2], id=[1], xyxy=np.array([[0, 0, 300, 160]]), conf=[.99])
        plate = Obj(xyxy=np.array([[90, 100, 210, 135]]), conf=[.98])
        model = MagicMock()
        model.track.return_value = [Obj(boxes=[car])]
        model.predict.return_value = [Obj(boxes=[plate])]
        recognizer = MagicMock()
        recognizer.run.return_value = [Obj(plate="AB12CD3456", confidence=.99)]
        modules = dict(ultralytics=Obj(YOLO=lambda path: model),
                       fast_plate_ocr=Obj(LicensePlateRecognizer=lambda name: recognizer))
        stamp = datetime.now(timezone.utc)
        frame = np.full((160, 300, 3), 150, np.uint8)
        samples = [(g, n, stamp, n / 10, frame) for g in [1, 2] for n in range(1, 7)]
        camera = MagicMock()
        camera.__iter__.return_value = iter(samples)
        output = io.StringIO()
        with TemporaryDirectory() as directory:
            env = dict(WATCHX_DATA_DIR=directory, WATCHX_CAMERA="A", WATCHX_LOCATION="Gate",
                       WATCHX_LIVE_SOURCE="rtsp://example.invalid/private-feed")
            with patch.dict(sys.modules, modules), patch.dict(os.environ, env), \
                    patch.object(sys, "argv", ["plate_ocr.py", "--live"]), \
                    patch.object(live, "Camera", return_value=camera), \
                    patch("threading.Thread"), redirect_stdout(output):
                runpy.run_path("plate_ocr.py")
            with closing(store.connect(directory)) as db:
                rows = store.records(db)
            self.assertEqual(len(rows), 2)
            self.assertEqual(len({r["session_id"] for r in rows}), 2)
            self.assertNotIn("private-feed", output.getvalue() + repr(rows))
            for row in rows:
                self.assertEqual(row["camera_id"], "A")
                self.assertEqual(row["plate"], "AB12CD3456")
                self.assertEqual(row["time_seconds"], .4)
                self.assertEqual(row["detected_at"], stamp.astimezone().isoformat(
                    sep=" ", timespec="milliseconds"))
                root = store.evidence_root(directory, row["session_id"])
                self.assertEqual(len(list(root.glob("*/*.jpg"))), 2)
            # Use a real video decoder for the existing offline path.
            clip = Path(directory) / "sample.avi"
            writer = cv2.VideoWriter(str(clip), cv2.VideoWriter_fourcc(*"MJPG"), 25, (300, 160))
            self.assertTrue(writer.isOpened())
            for _ in range(15):
                writer.write(frame)
            writer.release()
            with patch.dict(sys.modules, modules), patch.dict(os.environ, env), \
                    patch.object(sys, "argv", ["plate_ocr.py", str(clip)]), redirect_stdout(output):
                runpy.run_path("plate_ocr.py")
            with closing(store.connect(directory)) as db:
                rows = store.records(db)
            self.assertEqual(len(rows), 3)
            self.assertEqual(rows[0]["frame"], 12)
            self.assertEqual(rows[0]["time_seconds"], .44)
            self.assertEqual(rows[0]["source"], "sample.avi")

    @unittest.skipUnless(os.getenv("DISPLAY"), "Requires X display")
    def test_live_controls(self):
        import watchx_desktop as ui
        root = ui.tk.Tk()
        self.addCleanup(root.destroy)
        import watchx_ops as ops
        import watchx_console as console
        with TemporaryDirectory() as folder, patch.object(ui,"WATCHX_DATA_DIR",Path(folder)):
            with closing(store.connect(folder)) as db:
                ops.add_user(db,None,"TEST","testing controls 234","Admin")
                for key in ("A","B"):
                    ops.save_camera(db,"TEST",key,"Gate","","RTSP")
            app = ui.WatchXApp(root,"TEST")
            app.start_live()
            panel = app.console
            secret = "rtsp://example.invalid/private-feed"
            processes = [MagicMock(), MagicMock()]
            for proc in processes:
                proc.stdout = io.BytesIO(b"LIVE:Connected\n")
                proc.wait.return_value = 0
            with patch.object(console,"ask",return_value=secret), patch.object(
                    console.subprocess,"Popen",side_effect=processes) as popen:
                for key in ("A","B"):
                    panel.registry.selection_set(key)
                    panel.start()
                self.assertEqual(len(panel.feeds),2)
                self.assertNotIn(secret,str(popen.call_args.args))
                self.assertEqual(popen.call_args.kwargs["env"]["WATCHX_CAMERA"],"B")
                panel.feeds["A"].stop()
                processes[0].stdin.close.assert_called()
                processes[1].stdin.close.assert_not_called()
                panel.stop_all()
                root.after(450,root.quit)
                root.mainloop()
                self.assertFalse(panel.feeds)
                self.assertEqual(app.live_btn.cget("state"), "normal")
            app.db.close()

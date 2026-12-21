"""Single-camera capture with a bounded, latest-frame buffer."""
import base64
from datetime import datetime, timezone
from queue import Empty, Full, Queue
from threading import Event, Thread
import time
from urllib.parse import urlsplit



def parse_source(value):
    value = value.strip()
    if value.isascii() and value.isdecimal() and int(value) < 100:
        return int(value)
    try:
        parts = urlsplit(value)
        if (parts.scheme == "rtsp" and parts.hostname and parts.port != 0
                and not any(c.isspace() or ord(c) < 32 for c in value)):
            return value
    except ValueError:
        pass
    raise ValueError("Enter a webcam index (0–99) or an RTSP URL.")


def open_camera(source):
    import cv2
    if isinstance(source, int):
        return cv2.VideoCapture(source)
    return cv2.VideoCapture(source, cv2.CAP_FFMPEG, [
        cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000])


class Camera:
    def __init__(self, source, status, opener=open_camera):
        self.source = source
        self.status = status
        self.opener = opener
        self.stop = Event()
        self.frames = Queue(maxsize=1)
        self.worker = Thread(target=self.capture, daemon=True)

    def capture(self):
        import cv2
        generation = 0
        delay = 1
        while not self.stop.is_set():
            cap = None
            try:
                cap = self.opener(self.source)
                generation += 1
                number = 0
                while cap.isOpened() and not self.stop.is_set():
                    ok, frame = cap.read()
                    if not ok or frame is None or not frame.size:
                        break
                    now = time.monotonic()
                    if not number:
                        origin = now
                        delay = 1
                        self.status("Connected")
                    number += 1
                    item = (generation, number, datetime.now(timezone.utc), now - origin, frame)
                    try:
                        self.frames.put_nowait(item)
                    except Full:
                        try:
                            self.frames.get_nowait()
                        except Empty:
                            pass
                        self.frames.put_nowait(item)
            except (cv2.error, OSError):
                pass  # Backend errors may include private camera URLs.
            finally:
                if cap is not None:
                    cap.release()
            if not self.stop.is_set():
                self.status(f"Retrying in {delay}s")
                self.stop.wait(delay)
                delay = min(30, delay * 2)

    def __iter__(self):
        self.worker.start()
        try:
            while not self.stop.is_set():
                try:
                    yield self.frames.get(timeout=0.2)
                except Empty:
                    if not self.worker.is_alive() and not self.stop.is_set():
                        raise RuntimeError("Camera worker stopped unexpectedly")
        finally:
            self.stop.set()
            self.worker.join(timeout=6)


def preview(frame, vehicles):
    import cv2
    scale = min(1, 800 / frame.shape[1], 450 / frame.shape[0])
    view = cv2.resize(frame, (max(1, int(frame.shape[1]*scale)), max(1, int(frame.shape[0]*scale))))
    for vehicle in vehicles:
        x, y, r, b = [int(n * scale) for n in vehicle["box"]]
        cv2.rectangle(view, (x, y), (r, b), (100, 245, 60), 2)
        cv2.putText(view, vehicle["name"], (x, max(16, y-5)),
                    cv2.FONT_HERSHEY_SIMPLEX, .5, (100, 245, 60), 1)
    ok, data = cv2.imencode(".jpg", view, [cv2.IMWRITE_JPEG_QUALITY, 75])
    if ok:
        print("PREVIEW:" + base64.b64encode(data).decode("ascii"), flush=True)

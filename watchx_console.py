"""Local multi-camera monitoring, candidate review and reports."""
import base64
import io
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog
from PIL import Image, ImageTk

import watchx_ops as ops
from watchx_live import parse_source

DARK = "#0b1324"
MINT = "#6aeaca"


def ask(parent, text, initial="", hidden=False):
    value = simpledialog.askstring("WatchX", text, initialvalue=initial,
                                   show="*" if hidden else "", parent=parent)
    if value is None:
        raise InterruptedError
    return value if hidden else value.strip()


def table(parent, names, widths, height=12):
    box = ttk.Frame(parent)
    box.pack(fill="both", expand=True, padx=8, pady=6)
    tree = ttk.Treeview(box, columns=names, show="headings", height=height, selectmode="browse")
    for col, width in zip(names, widths):
        tree.heading(col, text=col)
        tree.column(col, width=width, minwidth=55)
    for orient, side, axis in [("horizontal","bottom","x"), ("vertical","right","y")]:
        bar = ttk.Scrollbar(box, orient=orient, command=getattr(tree, axis+"view"))
        tree.configure(**{axis+"scrollcommand": bar.set})
        bar.pack(side=side, fill=axis)
    tree.pack(fill="both", expand=True)
    return tree


def fill(tree, rows):
    selected = tree.selection()
    tree.delete(*tree.get_children())
    for row in rows:
        tree.insert("", "end", iid=str(row[0]), values=["" if v is None else v for v in row])
    if selected and tree.exists(selected[0]):
        tree.selection_set(selected[0])


def selected(tree):
    if not tree.selection():
        raise ValueError("Select a row first.")
    return tree.selection()[0]


class Feed:
    def __init__(self, parent, key, source, location, folder):
        self.key = key
        self.messages = Queue(maxsize=5)
        self.stopping = False
        env = dict(os.environ, WATCHX_CAMERA=key, WATCHX_LOCATION=location,
                   WATCHX_LIVE_SOURCE=str(source), WATCHX_DATA_DIR=str(folder),
                   OPENCV_LOG_LEVEL="SILENT", OMP_NUM_THREADS="2")
        script = Path(__file__).with_name("plate_ocr.py")
        self.proc = subprocess.Popen([sys.executable, "-u", str(script), "--live"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.tile = tk.Frame(parent, bg="#162a43", padx=5, pady=5)
        bar = tk.Frame(self.tile, bg="#162a43")
        bar.pack(fill="x")
        ttk.Button(bar, text="Stop", command=self.stop).pack(side="right")
        self.label = tk.Label(bar, bg="#162a43", fg=MINT, anchor="w")
        self.label.pack(side="left", fill="x", expand=True)
        self.picture = tk.Label(self.tile, bg=DARK, text=location, fg="white")
        self.picture.pack(fill="both", expand=True)
        self.state("Loading models")
        threading.Thread(target=self.read, daemon=True).start()

    def state(self, status):
        self.status = status
        self.label.config(text=f"{self.key}  ·  {status}")
        if status != "Connected":
            self.picture.configure(image="")

    def read(self):
        with self.proc.stdout as output:
            for line in output:
                if line.startswith((b"PREVIEW:", b"LIVE:")):
                    self.messages.put(line.strip())
        self.messages.put(self.proc.wait())

    def stop(self):
        if self.stopping:
            return
        self.stopping = True
        self.state("Stopping")
        self.proc.stdin.close()
        self.tile.after(8000, self.kill)

    def kill(self):
        if self.proc.poll() is None:
            self.proc.kill()

    def poll(self):
        for _ in range(6):
            try:
                item = self.messages.get_nowait()
            except Empty:
                break
            if isinstance(item, int):
                self.proc.stdin.close()
                self.tile.destroy()
                return "Stopped" if self.stopping else f"Engine exited ({item})"
            if self.stopping:
                continue
            if item.startswith(b"LIVE:"):
                self.state(item[5:].decode("utf8", "replace"))
            elif self.status == "Connected":
                try:
                    img = Image.open(io.BytesIO(base64.b64decode(item[8:])))
                    img.thumbnail((430, 240))
                    self.picture.photo = ImageTk.PhotoImage(img)
                    self.picture.configure(image=self.picture.photo)
                except (ValueError, OSError):
                    self.state("Preview error")


class Console:
    def __init__(self, app, db, actor, folder):
        self.app, self.db, self.actor, self.folder = app, db, actor, folder
        self.access = ops.role(db, actor)
        self.feeds = {}
        self.closing = False
        self.version = None
        self.last = db.execute("SELECT coalesce(max(event_id),0) FROM alerts").fetchone()[0]
        root = self.root = tk.Toplevel(app.root, bg=DARK)
        root.title(f"WatchX  /  {actor}  ·  {self.access}")
        root.geometry("1120x750")
        root.minsize(900, 580)
        root.protocol("WM_DELETE_WINDOW", root.withdraw)
        top = tk.Frame(root, bg=DARK)
        top.pack(fill="x", padx=16, pady=10)
        tk.Label(top, text="WatchX   /   Operations", bg=DARK, fg="white",
                 font=("Arial", 17, "bold")).pack(side="left")
        self.badge = tk.Button(top, bg=MINT, relief="flat", padx=15,
                               command=lambda: self.tabs.select(self.alerts))
        self.badge.pack(side="right")
        self.tabs = ttk.Notebook(root)
        self.tabs.pack(fill="both", expand=True, padx=14, pady=(0,10))
        self.monitor = self.page(" Monitor ")
        self.cams = self.page(" Cameras ")
        self.alerts = self.page(" Alerts ")
        self.reports = self.page(" History & reports ")
        self.tabs.bind("<<NotebookTabChanged>>", self.on_tab)
        self.footer = tk.StringVar(value="Select a camera to start monitoring.")
        tk.Label(root, textvariable=self.footer, bg=DARK, fg=MINT, anchor="w").pack(fill="x", padx=18, pady=6)
        self.buttons(self.monitor, [("Manage cameras", lambda: self.tabs.select(self.cams)),
                                   ("Stop all", self.stop_all), ("Evidence dashboard", app.open_dashboard)])
        self.grid = tk.Frame(self.monitor, bg=DARK)
        self.grid.pack(fill="both", expand=True)
        for i in range(2):
            self.grid.rowconfigure(i, weight=1, uniform="row")
            self.grid.columnconfigure(i, weight=1, uniform="col")
        self.empty = tk.Label(self.grid, text="Open Cameras to add a webcam or RTSP feed.",
                              bg=DARK, fg="white", font=("Arial", 15))
        self.empty.grid(row=0,column=0,rowspan=2,columnspan=2)
        if self.access != "Viewer":
            self.buttons(self.cams, [("Add", self.edit), ("Edit", lambda:self.edit(True)),
                ("Remove", self.remove), ("Start", self.start), ("Stop", self.stop),
                ("History", self.history)])
        else:
            self.buttons(self.cams, [("History", self.history)])
        self.registry = table(self.cams, ("ID","Location","Latitude","Longitude","Device","Status"),
                              (150,230,125,125,90,200))
        if self.access != "Viewer":
            self.buttons(self.alerts, [("Watch plate", self.add_watch), ("Remove selected", self.unwatch),
                ("Mark alert reviewed", self.review)])
        self.listing = table(self.alerts, ("Plate","Review note"), (190,700), 4)
        ttk.Label(self.alerts, text="  Possible matches • Verify the image in Evidence dashboard before acting.").pack(anchor="w")
        self.inbox = table(self.alerts, ("Event","Plate","Camera","Time","Confidence","Note","Reviewed by"),
                           (70,125,125,230,100,190,110))
        bar = ttk.Frame(self.reports)
        bar.pack(fill="x", padx=10, pady=10)
        self.filters = []
        for name in ("Exact plate", "Camera ID", "Date YYYY-MM-DD"):
            ttk.Label(bar, text=name).pack(side="left", padx=4)
            entry = ttk.Entry(bar, width=15)
            entry.pack(side="left")
            self.filters.append(entry)
        self.buttons(self.reports, [("Apply", self.query), ("Clear", self.clear),
            ("CSV report", self.csv), ("Save sighting map", self.map),
            ("Evidence dashboard", app.open_dashboard)])
        self.result = table(self.reports, ("Event","Plate","Recorded time","Camera","Location","Type","Confidence","Frame"),
                            (68,130,245,110,160,100,96,75))
        if self.access == "Admin":
            admin = self.page(" Accounts & audit ")
            self.buttons(admin, [("Create account", self.add_user), ("Enable / disable", self.toggle)])
            self.users = table(admin, ("Account","Role","Enabled"), (240,200,120),5)
            self.audit = table(admin, ("ID","UTC","Actor","Action"), (60,230,150,470))
        self.refresh()
        self.tick()

    def on_tab(self, event):
        if self.tabs.select() == str(self.reports):
            try:
                self.query()
            except ValueError:
                self.footer.set("Use YYYY-MM-DD or leave the date blank.")

    def page(self, label):
        frame = ttk.Frame(self.tabs)
        self.tabs.add(frame, text=label)
        return frame

    def buttons(self, parent, actions):
        bar = ttk.Frame(parent)
        bar.pack(fill="x", pady=7, padx=6)
        for label, fn in actions:
            ttk.Button(bar, text=label, command=lambda f=fn:self.run(f)).pack(side="left", padx=3)

    def run(self, fn):
        try:
            if not ops.role(self.db, self.actor):
                raise PermissionError("Account disabled.")
            fn()
            self.refresh()
        except InterruptedError:
            return
        except Exception as exc:
            messagebox.showerror("WatchX", str(exc), parent=self.root)

    def edit(self, existing=False):
        key = selected(self.registry) if existing else ask(self.root, "Unique camera ID").upper()
        row = self.db.execute("SELECT * FROM cameras WHERE id=?", (key,)).fetchone()
        if row and not existing:
            raise ValueError("Camera ID already exists.")
        if key in self.feeds:
            raise ValueError("Stop this camera before editing.")
        location = ask(self.root, "Location", row["location"] if row else "")
        coords = ask(self.root, "Latitude, longitude (optional)",
                     f'{row["lat"]},{row["lon"]}' if row and row["lat"] is not None else "")
        device = ask(self.root, "Webcam index or RTSP", row["device"] if row else "0").upper()
        ops.save_camera(self.db, self.actor, key, location, coords, device)

    def remove(self):
        ops.require(self.db, self.actor, "Admin","Operator")
        key = selected(self.registry)
        if key in self.feeds:
            raise ValueError("Stop this camera first.")
        if messagebox.askyesno("Remove camera", f"Remove {key} and retain its history?", parent=self.root):
            with self.db:
                self.db.execute("DELETE FROM cameras WHERE id=?", (key,))
                ops.audit(self.db,self.actor,"Removed camera " + key)

    def start(self):
        ops.require(self.db,self.actor,"Admin","Operator")
        key = selected(self.registry)
        if key in self.feeds or len(self.feeds)>=4 or self.closing:
            raise ValueError("Already active or all four slots are in use.")
        row = self.db.execute("SELECT * FROM cameras WHERE id=?", (key,)).fetchone()
        device = row["device"]
        source = parse_source(ask(self.root, "Authorized RTSP URL", hidden=True)
                              if device=="RTSP" else device)
        if device=="RTSP" and not isinstance(source,str):
            raise ValueError("Enter an RTSP URL.")
        feed = Feed(self.grid, key, source, row["location"], self.folder)
        slot = next(i for i in range(4) if all(f.slot!=i for f in self.feeds.values()))
        self.feeds[key] = feed
        feed.slot = slot
        self.empty.grid_remove()
        feed.tile.grid(row=slot//2,column=slot%2,sticky="nsew",padx=3,pady=3)
        self.tabs.select(self.monitor)
        with self.db:
            ops.audit(self.db,self.actor,"Started camera " + key)

    def stop(self):
        feed = self.feeds.get(selected(self.registry))
        if feed:
            feed.stop()

    def stop_all(self):
        for feed in self.feeds.values():
            feed.stop()

    def history(self):
        key = selected(self.registry)
        self.clear()
        self.filters[1].insert(0,key)
        self.query()
        self.tabs.select(self.reports)

    def add_watch(self):
        ops.watch(self.db,self.actor,ask(self.root,"Exact plate"),ask(self.root,"Review note"))

    def unwatch(self):
        ops.watch(self.db,self.actor,selected(self.listing),None)

    def review(self):
        ops.review(self.db,self.actor,int(selected(self.inbox)))

    def add_user(self):
        name = ask(self.root,"New account ID")
        access = ask(self.root,"Admin, Operator or Viewer","Viewer").title()
        secret = ask(self.root,"Password (12+ characters)",hidden=True)
        if secret != ask(self.root,"Repeat password",hidden=True):
            raise ValueError("Passwords differ.")
        ops.add_user(self.db,self.actor,name,secret,access)

    def toggle(self):
        ops.toggle_user(self.db,self.actor,selected(self.users))

    def clear(self):
        for entry in self.filters:
            entry.delete(0,"end")
        self.query()

    def query(self):
        plate, camera, day = (e.get().strip() for e in self.filters)
        self.rows = ops.sightings(self.db,plate.upper().replace(" ","").replace("-",""),camera,day)
        fill(self.result,[list(r.values())[:8] for r in self.rows])
        self.footer.set(f"{len(self.rows)} sightings   •   Check OCR against the original images.")

    def csv(self):
        self.export(False)

    def map(self):
        self.export(True)

    def export(self, mapping):
        ops.require(self.db,self.actor,"Admin","Operator")
        self.query()
        if not self.rows:
            raise ValueError("No matching records.")
        data = ops.map_html(self.rows) if mapping else None
        ext = ".html" if mapping else ".csv"
        path = filedialog.asksaveasfilename(parent=self.root, defaultextension=ext,
                                             filetypes=[("Report","*"+ext)])
        if path:
            if mapping:
                Path(path).write_text(data,encoding="utf8")
            else:
                ops.report(path,self.rows)
            with self.db:
                ops.audit(self.db,self.actor,f"Exported {len(self.rows)} rows to {ext}")
            self.footer.set("Report saved.")

    def refresh(self):
        self.version = self.db.execute("PRAGMA data_version").fetchone()[0]
        fill(self.registry,[(*row, self.feeds[row[0]].status if row[0] in self.feeds else "Idle")
                            for row in self.db.execute("SELECT * FROM cameras ORDER BY id")])
        fill(self.listing,self.db.execute("SELECT * FROM watchlist ORDER BY plate"))
        fill(self.inbox,self.db.execute("""SELECT event_id,plate,camera_id,detected_at,
            round(ocr_confidence,3),note,reviewed_by FROM alerts JOIN detections USING(event_id)
            JOIN sessions USING(session_id) ORDER BY event_id DESC LIMIT 500"""))
        count, latest = self.db.execute("SELECT count(*),coalesce(max(event_id),0) FROM alerts WHERE reviewed_by IS NULL").fetchone()
        self.badge.config(text=f"{count} pending alerts", bg="#ffbb5c" if count else MINT)
        if latest > self.last:
            self.last = latest
            self.root.bell()
            self.root.deiconify()
            self.root.lift()
        if self.access=="Admin":
            fill(self.users,self.db.execute("SELECT name,role,enabled FROM users"))
            fill(self.audit,self.db.execute("SELECT rowid,* FROM audit ORDER BY rowid DESC LIMIT 300"))
        if self.tabs.select() == str(self.reports):
            try:
                self.query()
            except ValueError:
                self.footer.set("Use YYYY-MM-DD or leave the date blank.")

    def tick(self):
        try:
            for key, feed in list(self.feeds.items()):
                ended = feed.poll()
                if ended:
                    del self.feeds[key]
                    self.footer.set(key+" · "+ended)
                    with self.db:
                        ops.audit(self.db,self.actor,key+" "+ended)
                    if not self.feeds:
                        self.empty.grid()
                if self.registry.exists(key):
                    self.registry.set(key,"Status",ended or feed.status)
            if not ops.role(self.db,self.actor):
                self.closing = True
                self.stop_all()
            if self.closing and not self.feeds:
                self.app.root.destroy()
                return
            if self.db.execute("PRAGMA data_version").fetchone()[0]!=self.version:
                self.refresh()
        except Exception as error:
            self.footer.set(str(error))
        self.root.after(100,self.tick)

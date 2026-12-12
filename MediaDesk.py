"""MediaDesk: a standalone local Windows-friendly media utility."""

import os, sys, queue, threading, json, subprocess, time
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, font as tkfont
import engine
import transcription_ui

BG = "#f2f6f5"
INK = "#142831"
MUTED = "#657f86"
GREEN = "#2fa581"
CARD = "#ffffff"
LINE = "#dce7e4"
RED = "#b3261e"
AMBER = "#8a5a00"


SKIP_NAMES = {"desktop.ini", "thumbs.db", ".ds_store"}
SETTING_KEYS = ("mode", "fmt", "quality", "res", "bitrate", "speed", "decode", "strategy", "target")


def size(n):
    """Binary units, matching what Windows Explorer shows."""
    if n < 0:
        return "−" + size(-n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:,.0f} {unit}" if unit == "B" else f"{n:,.1f} {unit}"
        n /= 1024


def eta_text(seconds):
    if seconds < 60:
        return "under a minute left"
    m = round(seconds / 60)
    if m < 60:
        return f"about {m} min left"
    return f"about {m // 60} h {m % 60:02d} min left"


def duration(s):
    if not s:
        return "—"
    s = round(s)
    return f"{s//3600}:{s%3600//60:02d}:{s%60:02d}"


def enable_high_dpi():
    """Without this, Windows bitmap-stretches the window and all text looks blurry."""
    if os.name != "nt":
        return
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("MediaDesk Studio 1.8  |  Local media tools")
        self.geometry(f"{min(1500,self.winfo_screenwidth()-40)}x{max(720,min(860,self.winfo_screenheight()-80))}")
        self.minsize(1100, 720)
        self.configure(bg=BG)
        self.files = {}
        self.completed = set()
        self.dg_key = os.environ.get("DEEPGRAM_API_KEY", "")
        self.results = []
        self.errors = {}
        self.events = queue.Queue()
        self.cancel = threading.Event()
        self.busy = False
        self.worker = None
        self.awake = engine.KeepAwake()
        self.batch_started = 0
        self.batch_sizes = []
        self.settings_path = (
            Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "MediaDesk" / "settings.json"
        )
        try:
            settings = json.loads(self.settings_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            settings = {}
        self.ffpath = tk.StringVar(value=settings.get("ffmpeg", ""))
        self.out = tk.StringVar(value=settings.get("output", ""))
        saved = settings.get("options", {})
        self.mode = tk.StringVar(value="Video")
        self.fmt = tk.StringVar(value="MP4 (H.264)")
        self.quality = tk.StringVar(value="Balanced")
        self.res = tk.StringVar(value="480")
        self.bitrate = tk.StringVar(value="96")
        self.speed = tk.StringVar(value="fast")
        self.decode = tk.BooleanVar(value=True)
        self.strategy = tk.StringVar(value="Compress · quality")
        self.target = tk.StringVar(value="50")
        self.status = tk.StringVar(value="Add files to get started.")
        self.total = tk.StringVar(value="No files processed")
        self.current = tk.StringVar(value="Ready")
        self.percent = tk.DoubleVar(value=0)
        for key in SETTING_KEYS:
            if key in saved:
                try:
                    getattr(self, key).set(saved[key])
                except (tk.TclError, TypeError):
                    pass
        self.listinfo = tk.StringVar(value="")
        self.file_count = tk.StringVar(value="0")
        self.source_size = tk.StringVar(value="0 B")
        self.saved_size = tk.StringVar(value="0 B")
        self.workspace_title = tk.StringVar(value="Video studio")
        self.workspace_sub = tk.StringVar(value="Compress or convert recordings without uploading them.")
        if self.mode.get() not in ("Video", "Audio", "Image", "ZIP archive"):
            self.mode.set("Video")
        self.stage_speed = tk.StringVar(value="—")
        self.stage_eta = tk.StringVar(value="—")
        self.elapsed_text = tk.StringVar(value="00:00")
        self.media_clock = tk.StringVar(value="—")
        self.active_name = tk.StringVar(value="Ready to process")
        self.stage_label = tk.StringVar(value="IDLE")
        self.stage_progress = tk.DoubleVar(value=0)
        self.phase_key = None
        self.latest_telemetry = None
        self.build_ui()
        restored_fmt = self.fmt.get()
        self.update_mode()
        if restored_fmt in self.formatbox.cget("values"):
            self.fmt.set(restored_fmt)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.drain_job = self.after(100, self.drain)

    # ------------------------------------------------------------------ layout
    def build_ui(self):
        families = set(tkfont.families(self))
        base = next(
            (f for f in ("Segoe UI", "Inter", "Helvetica") if f in families), "TkDefaultFont"
        )
        F = lambda size, weight="normal": (base, -round(size * 1.25), weight)
        self.ui_font = F
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            ".",
            font=F(10),
            background=BG,
            foreground=INK,
            bordercolor=LINE,
            lightcolor=CARD,
            darkcolor=CARD,
            focuscolor=GREEN,
        )
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=CARD, relief="solid", borderwidth=1)
        style.configure("TLabel", background=BG, foreground=INK)
        style.configure("Card.TLabel", background=CARD)
        style.configure("Muted.TLabel", background=BG, foreground=MUTED, font=F(9))
        style.configure("CardMuted.TLabel", background=CARD, foreground=MUTED, font=F(9))
        style.configure("Title.TLabel", font=F(18, "bold"))
        style.configure("Section.TLabel", background=CARD, font=F(11, "bold"))
        style.configure("Field.TLabel", background=CARD, foreground=MUTED, font=F(9, "bold"))
        style.configure(
            "Empty.TLabel", background=CARD, foreground=MUTED, font=F(11), justify="center"
        )
        style.configure(
            "TButton",
            padding=(10, 8),
            background=CARD,
            bordercolor=LINE,
            lightcolor=CARD,
            darkcolor=CARD,
        )
        style.map(
            "TButton",
            background=[("active", "#e8efec"), ("disabled", BG)],
            foreground=[("disabled", "#9aa9a5")],
        )
        style.configure(
            "Accent.TButton",
            background=GREEN,
            foreground="white",
            font=F(10, "bold"),
            padding=(12, 9),
            bordercolor=GREEN,
            lightcolor=GREEN,
            darkcolor=GREEN,
        )
        style.map(
            "Accent.TButton",
            background=[("active", "#126c4d"), ("disabled", "#a1b2ad")],
            foreground=[("disabled", "white")],
        )
        style.configure(
            "Link.TButton",
            background=CARD,
            foreground=GREEN,
            borderwidth=0,
            padding=(0, 4),
            font=F(9, "bold"),
            lightcolor=CARD,
            darkcolor=CARD,
        )
        style.map(
            "Link.TButton",
            background=[("active", CARD)],
            foreground=[("active", "#126c4d"), ("disabled", "#9aa9a5")],
        )
        style.configure(
            "Seg.Toolbutton",
            background="#e8efec",
            foreground=INK,
            padding=(10, 8),
            anchor="center",
            font=F(10),
            bordercolor=LINE,
        )
        style.map(
            "Seg.Toolbutton",
            background=[("selected", GREEN), ("active", "#d7e4df")],
            foreground=[("selected", "white"), ("disabled", "#9aa9a5")],
        )
        style.configure("TCheckbutton", background=CARD)
        style.map("TCheckbutton", background=[("active", CARD)])
        style.configure("TCombobox", padding=6, arrowsize=14, background=CARD)
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", CARD), ("disabled", BG)],
            selectbackground=[("readonly", CARD)],
            selectforeground=[("readonly", INK)],
        )
        style.configure("TEntry", padding=5)
        style.configure(
            "Treeview",
            rowheight=38,
            fieldbackground=CARD,
            background=CARD,
            borderwidth=0,
            font=F(10),
        )
        style.configure(
            "Treeview.Heading",
            font=F(9, "bold"),
            background="#edf5f2",
            foreground=MUTED,
            relief="flat",
            padding=(8, 6),
        )
        style.map("Treeview", background=[("selected", "#dcefe7")], foreground=[("selected", INK)])
        style.configure(
            "Horizontal.TProgressbar",
            background=GREEN,
            troughcolor="#dce6e1",
            bordercolor="#dce6e1",
            lightcolor=GREEN,
            darkcolor=GREEN,
            thickness=10,
        )

        # Scalable, nine-slice rounded surfaces; pure Tk, no extra packages.
        from ui_theme import install_rounding
        self.theme_images = install_rounding(self, style, BG, CARD, LINE, GREEN)
        # Persistent navigation, with a separate workspace for every operation.
        rail = tk.Frame(self, bg="#102027", width=199)
        rail.pack(side="left", fill="y")
        rail.pack_propagate(False)
        mark = tk.Frame(rail, bg="#102027")
        mark.pack(fill="x", padx=12, pady=(22, 25))
        tk.Label(mark, text="M", bg="#c9eee1", fg="#173d35", font=F(20,"bold"), width=2, pady=3).pack(side="left")
        brand = tk.Frame(mark,bg="#102027")
        brand.pack(side="left",padx=9)
        tk.Label(brand,text="MediaDesk",bg="#102027",fg="white",font=F(11,"bold")).pack(anchor="w")
        tk.Label(brand,text="STUDIO  /  1.8",bg="#102027",fg="#a6c5be",font=F(8)).pack(anchor="w")
        tk.Label(rail,text="WORKSPACES",bg="#102027",fg="#8ea7ad",font=F(9,"bold")).pack(anchor="w",padx=20,pady=(0,8))
        style.configure("Nav.Toolbutton", background="#102027",foreground="#d2dce0",font=F(10),padding=(12,9),anchor="w",borderwidth=0,lightcolor="#102027",darkcolor="#102027")
        style.map("Nav.Toolbutton",background=[("selected","#234a43"),("active","#203e3c")],foreground=[("disabled","#87969b"),("selected","#ffffff")])
        self.modebuttons=[]
        for mode,label in [("Video","01   Video"),("Audio","02   Audio"),("Image","03   Images"),("ZIP archive","04   Archives")]:
            btn=ttk.Radiobutton(rail,text=label,value=mode,variable=self.mode,style="Nav.Toolbutton",command=self.switch_workspace)
            btn.pack(fill="x",padx=10,pady=3)
            self.modebuttons.append(btn)
        style.configure("Transcribe.TButton", background="#102027",foreground="#d2dce0",font=F(10),padding=(12,9),anchor="w",borderwidth=0,lightcolor="#102027",darkcolor="#102027")
        style.map("Transcribe.TButton",background=[("active","#203e3c"),("disabled","#102027")],foreground=[("disabled","#87969b")])
        self.dgbtn = ttk.Button(rail,text="05  Transcription",style="Transcribe.TButton",command=self.transcription)
        self.dgbtn.pack(fill="x",padx=10,pady=3)
        self.modebuttons.append(self.dgbtn)
        self.dg_view = None
        tk.Label(rail,text="LOCAL PROCESSING",bg="#102027",fg="#a6c5be",font=F(8,"bold")).pack(side="bottom",anchor="w",padx=20,pady=(0,22))
        tk.Label(rail,text="Private by design.\nLocal media processing.",bg="#102027",fg="#d2dce0",font=F(9),justify="left",anchor="w").pack(side="bottom",anchor="w",padx=12,pady=(0,10))
        shell = ttk.Frame(self)
        shell.pack(side="left",fill="both",expand=True)
        topbar = ttk.Frame(shell,style="FlatCard.TFrame",padding=(22,12))
        topbar.pack(fill="x")
        ttk.Label(topbar,text="MediaDesk Studio",style="Card.TLabel",font=F(10,"bold")).pack(side="left")
        ttk.Label(topbar,text="  /  Local file tools",style="CardMuted.TLabel").pack(side="left")
        self.settingsbtn=ttk.Button(topbar,text="Settings",command=self.settings)
        self.settingsbtn.pack(side="right")
        tk.Frame(shell,bg=LINE,height=1).pack(fill="x")
        self.workspace_host = ttk.Frame(shell)
        self.workspace_host.pack(fill="both",expand=True)
        outer = ttk.Frame(self.workspace_host, padding=(24,16,16,14))
        self.media_outer = outer
        outer.pack(fill="both",expand=True)
        outer.columnconfigure(0,weight=1)
        outer.rowconfigure(2,weight=1)
        head=ttk.Frame(outer)
        head.grid(row=0,column=0,columnspan=2,sticky="ew",pady=(0,12))
        ttk.Label(head,textvariable=self.workspace_title,font=F(23,"bold")).pack(anchor="w")
        ttk.Label(head,textvariable=self.workspace_sub,style="Muted.TLabel",font=F(11)).pack(anchor="w",pady=(3,0))
        # Live monitor: actual FFmpeg media clock and stage-specific ETA.
        stats = ttk.Frame(outer)
        stats.grid(row=1,column=0,columnspan=2,sticky="ew",pady=(0,10))
        for j,(label,var) in enumerate((("FILES IN QUEUE",self.file_count),("SOURCE SIZE",self.source_size),("NET SAVED / LAST RUN",self.saved_size))):
            stats.columnconfigure(j,weight=1,uniform="stats")
            tile=ttk.Frame(stats,style="Card.TFrame",padding=(14,10))
            tile.grid(row=0,column=j,sticky="ew",padx=(0,8 if j<2 else 0))
            ttk.Label(tile,text=label,style="Field.TLabel").pack(anchor="w")
            ttk.Label(tile,textvariable=var,style="Card.TLabel",font=F(20,"bold")).pack(anchor="w")
        # Compact live telemetry within the bottom progress card.
        monitor = ttk.Frame(outer,style="Card.TFrame",padding=(14,9))
        monitor.grid(row=3,column=0,columnspan=2,sticky="ew",pady=(12,0))
        monitor.columnconfigure(0,weight=1)
        labelrow=ttk.Frame(monitor,style="FlatCard.TFrame")
        labelrow.grid(row=0,column=0,columnspan=3,sticky="ew")
        ttk.Label(labelrow,textvariable=self.stage_label,style="CardMuted.TLabel",font=F(9,"bold")).pack(side="left",padx=(0,8))
        self.errorbtn = ttk.Button(labelrow,text="View errors",command=self.show_errors,state="disabled")
        self.errorbtn.pack(side="right",padx=(6,0))
        ttk.Label(labelrow,textvariable=self.current,style="Card.TLabel",font=F(10,"bold")).pack(side="left")
        ttk.Label(labelrow,textvariable=self.total,style="CardMuted.TLabel").pack(side="right")
        track=tk.Canvas(monitor,height=6,bg=CARD,bd=0,highlightthickness=0)
        track.grid(row=1,column=0,columnspan=3,sticky="ew",pady=(6,8))
        def paint_progress(*_):
            w=track.winfo_width();h=6;track.delete("all")
            def bar(x,width,color):
                if width<1:return
                rad=min(3,width/2);track.create_oval(x,0,x+2*rad,h,fill=color,outline="");track.create_rectangle(x+rad,0,x+width-rad,h,fill=color,outline="");track.create_oval(x+width-2*rad,0,x+width,h,fill=color,outline="")
            bar(0,w,"#e2eee9");bar(0,w*max(0,min(100,self.percent.get()))/100,GREEN)
        track.bind("<Configure>",paint_progress);self.percent.trace_add("write",paint_progress)
        metrics=ttk.Frame(monitor,style="FlatCard.TFrame")
        metrics.grid(row=2,column=0,columnspan=3,sticky="ew",pady=(0,5))
        for label,var in [("Speed",self.stage_speed),("Stage ETA",self.stage_eta),("Elapsed",self.elapsed_text),("Media",self.media_clock)]:
            group=ttk.Frame(metrics,style="FlatCard.TFrame")
            group.pack(side="left",padx=(0,18))
            ttk.Label(group,text=label+"  ",style="CardMuted.TLabel").pack(side="left")
            ttk.Label(group,textvariable=var,style="Card.TLabel",font=F(10,"bold")).pack(side="left")
        self.monitor=monitor

        # Left: file list card
        files = ttk.Frame(outer, style="Card.TFrame", padding=14)
        files.grid(row=2, column=0, sticky="nsew", padx=(0, 14))
        files.columnconfigure(0, weight=1)
        files.rowconfigure(2, weight=1)
        top = ttk.Frame(files, style="FlatCard.TFrame", borderwidth=0)
        top.grid(row=0, column=0, sticky="ew")
        ttk.Label(top, text="File queue", style="Section.TLabel").pack(side="left")
        ttk.Label(top, textvariable=self.listinfo, style="CardMuted.TLabel").pack(side="left", padx=10)
        bar = ttk.Frame(files, style="FlatCard.TFrame", borderwidth=0)
        bar.grid(row=1, column=0, sticky="ew", pady=(8, 8))
        self.addbtn = ttk.Button(bar, text="+ Add files", command=self.add,style="Accent.TButton",width=9)
        self.addbtn.pack(side="left")
        self.folderbtn = ttk.Button(bar, text="Folder", command=self.add_folder,width=6)
        self.folderbtn.pack(side="left", padx=4)
        self.clearbtn = ttk.Button(bar, text="Clear", command=self.clear,width=6)
        self.clearbtn.pack(side="right")
        self.redobtn = ttk.Button(bar, text="Redo selected", command=self.redo_selected,width=12)
        self.redobtn.pack(side="right", padx=4)
        self.removebtn = ttk.Button(bar, text="Remove", command=self.remove,width=7)
        self.removebtn.pack(side="right", padx=4)

        table = ttk.Frame(files, style="Card.TFrame", padding=1)
        table.grid(row=2, column=0, sticky="nsew")
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)
        cols = ("name", "size", "status", "output", "change")
        self.tree = ttk.Treeview(table, columns=cols, show="headings", selectmode="extended")
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        # Fixed scrollbar geometry: no grid changes inside scroll callbacks.
        self.tree.configure(yscrollcommand=scroll.set)
        xscroll = ttk.Scrollbar(table,orient="horizontal",command=self.tree.xview)
        self.tree.configure(xscrollcommand=xscroll.set)
        xscroll.grid(row=1,column=0,sticky="ew")
        for col, label, w, anchor in zip(
            cols,
            ["File", "Size", "Status", "Result", "Change"],
            [200, 88, 105, 88, 88],
            ["w", "e", "w", "e", "e"],
        ):
            self.tree.heading(col, text=label, anchor=anchor)
            self.tree.column(
                col, width=w, minwidth=w if col not in ("name", "status") else 100, anchor=anchor, stretch=col == "name"
            )
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self.tree.tag_configure("odd", background="#f7f9fb")
        self.tree.tag_configure("failed", foreground=RED)
        self.tree.tag_configure("done", foreground=GREEN)
        self.tree.tag_configure("larger", foreground=AMBER)
        self.tree.bind("<Double-1>", self.details)
        self.tree.bind("<Delete>", lambda e: None if self.busy else self.remove())
        self.empty = ttk.Label(
            self.tree,
            style="Empty.TLabel",
            justify="center",
            text="Your workspace is empty\n\nAdd files or a folder to begin.\nDouble-click a file to inspect its details.",
        )
        self.empty.bind("<Button-1>", lambda e: None if self.busy else self.add())

        # Right: options card
        side_card = ttk.Frame(outer,style="Card.TFrame",padding=12,width=310)
        side_card.grid(row=2,column=1,sticky="nsew")
        side_card.grid_propagate(False)
        side_card.columnconfigure(0,weight=1);side_card.rowconfigure(0,weight=1)
        canvas=tk.Canvas(side_card,bg=CARD,highlightthickness=0,bd=0)
        canvas.grid(row=0,column=0,sticky="nsew")
        side_scroll=ttk.Scrollbar(side_card,orient="vertical",command=canvas.yview)
        side_scroll.grid(row=0,column=1,sticky="ns")
        canvas.configure(yscrollcommand=side_scroll.set)
        side=ttk.Frame(canvas,style="FlatCard.TFrame",padding=2)
        inner=canvas.create_window((0,0),window=side,anchor="nw")
        def update_scroll(_=None):
            canvas.configure(scrollregion=canvas.bbox("all"))
        side.bind("<Configure>",update_scroll)
        canvas.bind("<Configure>",lambda e:canvas.itemconfigure(inner,width=e.width))
        side.columnconfigure(0,weight=1)
        ttk.Label(side,text="Output settings",style="Section.TLabel").grid(row=0,column=0,sticky="w",pady=(0,3))
        ttk.Label(side,text="Choose the format and quality for this batch.",style="CardMuted.TLabel",wraplength=280).grid(row=1,column=0,sticky="w",pady=(0,4))
        self.preset = ttk.Button(
            side, text="Use teaching video preset  →", style="Link.TButton", command=self.teaching
        )
        self.preset.grid(row=2, column=0, sticky="w", pady=(2, 8))

        opts = ttk.Frame(side, style="FlatCard.TFrame", borderwidth=0)
        opts.grid(row=3, column=0, sticky="ew")
        opts.columnconfigure(0, weight=1, uniform="opt")
        opts.columnconfigure(1, weight=1, uniform="opt")
        self.widgets = []
        self.rows = {}

        def field(key, label, var, vals):
            f = ttk.Frame(opts, style="FlatCard.TFrame", borderwidth=0)
            ttk.Label(f, text=label.upper(), style="Field.TLabel").pack(anchor="w")
            c = ttk.Combobox(f, textvariable=var, values=vals, state="readonly", width=10)
            c.pack(fill="x", pady=(2, 3))
            self.widgets.append(c)
            self.rows[key] = f
            return c

        self.strategybox = field("strategy", "Processing mode", self.strategy, ["Compress · quality", "Compress · target %", "Compress · target MB", "Convert · allow larger"])
        self.strategybox.bind("<<ComboboxSelected>>",lambda e:self.update_mode())
        self.targetbox = field("target", "Target (% saved or MB)", self.target, ["10","20","30","40","50","60","70","80","100","150","200","250","300","400","500"])
        self.targetbox.configure(state="normal")
        self.formatbox = field("format", "Output format", self.fmt, list(engine.VIDEO))
        self.formatbox.bind("<<ComboboxSelected>>", lambda e: self.update_mode())
        self.qualitybox = field("quality", "Quality", self.quality, list(engine.PRESETS))
        self.resbox = field(
            "res",
            "Max resolution",
            self.res,
            ["Original", "1080", "720", "480", "360", "240"],
        )
        self.audio_box = field(
            "bitrate",
            "Audio kbps",
            self.bitrate,
            ["64", "96", "128", "160", "192", "256", "320"],
        )
        self.speedbox = field("speed", "Speed", self.speed, ["veryfast", "fast", "medium", "slow"])
        f = ttk.Frame(opts, style="FlatCard.TFrame", borderwidth=0)
        self.check = ttk.Checkbutton(
            f, text="Full decode verification", variable=self.decode
        )
        self.check.pack(anchor="w", pady=(0, 4))
        self.rows["decode"] = f
        self.hint = ttk.Label(
            side, text="", style="CardMuted.TLabel", wraplength=280, justify="left"
        )
        self.hint.grid(row=4, column=0, sticky="new", pady=(2, 0))
        self.speed_note = ttk.Label(side,text="",style="CardMuted.TLabel",wraplength=280,justify="left")
        self.speed_note.grid(row=5,column=0,sticky="new",pady=(3,0))
        self.speed.trace_add("write",self.update_speed_hint)
        self.fmt.trace_add("write",self.update_speed_hint)
        self.mode.trace_add("write",self.update_speed_hint)
        self.update_speed_hint()
        side.rowconfigure(6, weight=1)

        ttk.Frame(files,style="FlatCard.TFrame",height=10).grid(row=3,column=0,sticky="ew")
        ttk.Label(files, text="OUTPUT LOCATION", style="Field.TLabel").grid(row=4, column=0, sticky="w")
        dest = ttk.Frame(files, style="FlatCard.TFrame", borderwidth=0)
        dest.grid(row=5, column=0, sticky="ew", pady=(3, 4))
        dest.columnconfigure(0, weight=1)
        self.destentry = ttk.Entry(dest, textvariable=self.out, width=12)
        self.destentry.grid(row=0, column=0, sticky="ew")
        self.browse = ttk.Button(dest, text="Browse…", command=self.choose_output)
        self.browse.grid(row=0, column=1, padx=(6, 0))
        self.openbtn = ttk.Button(dest,text="Open folder",command=self.open_output)
        self.openbtn.grid(row=0,column=2,padx=(6,0))
        ttk.Label(files,text="Blank = MediaDesk_Output beside first pending file. Originals stay safe.",style="CardMuted.TLabel",wraplength=580,justify="left").grid(row=6,column=0,sticky="w")

        ttk.Label(monitor,textvariable=self.status,style="CardMuted.TLabel",wraplength=550).grid(row=3,column=0,sticky="w")
        self.cancelbtn=ttk.Button(monitor,text="Cancel",command=self.stop,state="disabled")
        self.cancelbtn.grid(row=3,column=1,padx=(8,8))
        self.startbtn=ttk.Button(monitor,text="Start processing  →",style="Accent.TButton",command=self.start)
        self.startbtn.grid(row=3,column=2)
        self.refresh_list()

    def update_speed_hint(self,*_):
        if not hasattr(self,"speed_note"):
            return
        if self.mode.get() != "Video":
            text = ""
        elif "VP9" in self.fmt.get():
            text = "VP9 uses its own encoder preset. The speed selector does not apply."
        else:
            text = {"veryfast":"Very fast: speed over file size.","fast":"Fast: recommended for everyday use.","medium":"Medium: more encoding effort.","slow":"Slow: more effort, often smaller files."}.get(self.speed.get(),"")
        self.speed_note.configure(text=text)
        if hasattr(self,"speedbox") and not self.busy:
            self.speedbox.configure(state="disabled" if self.mode.get()=="Video" and "VP9" in self.fmt.get() else "readonly")

    def refresh_list(self):
        """Zebra rows, empty state and the file-count summary."""
        for n, i in enumerate(self.tree.get_children()):
            tags = [t for t in self.tree.item(i, "tags") if t != "odd"]
            self.tree.item(i, tags=tags + (["odd"] if n % 2 else []))
        if hasattr(self,"errorbtn"):
            self.errorbtn.configure(state="normal" if self.errors else "disabled")
        if self.files:
            self.empty.place_forget()
            total = 0
            for p, i in self.files.values():
                try:
                    total += p.stat().st_size
                except OSError:
                    pass
            self.listinfo.set(f"{len(self.files)} files · {sum(i not in self.completed for p,i in self.files.values())} pending")
            self.file_count.set(str(len(self.files)))
            self.source_size.set(size(total))
        else:
            self.empty.place(relx=0.5, rely=0.45, anchor="center")
            self.listinfo.set("")
            self.file_count.set("0")
            self.source_size.set("0 B")

    def save_settings(self):
        try:
            self.settings_path.parent.mkdir(parents=True, exist_ok=True)
            self.settings_path.write_text(
                json.dumps(
                    {
                        "ffmpeg": self.ffpath.get(),
                        "output": self.out.get(),
                        "options": {k: getattr(self, k).get() for k in SETTING_KEYS},
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
        except OSError:
            pass

    def transcription(self):
        if self.busy:
            return
        if self.dg_view is None:
            self.dg_view=transcription_ui.Window(self)
        self.media_outer.pack_forget()
        self.dg_view.pack(fill="both",expand=True)
        self.dgbtn.configure(style="TranscribeActive.TButton")
        for b in self.modebuttons[:-1]: b.state(["!selected"])

    def show_media(self):
        if self.dg_view is not None:
            if self.dg_view.busy:
                return False
            self.dg_view.pack_forget()
        self.media_outer.pack(fill="both",expand=True)
        self.dgbtn.configure(style="Transcribe.TButton")
        for b in self.modebuttons[:-1]:
            b.state(["selected" if str(b.cget("value")) == self.mode.get() else "!selected"])
        return True

    def settings(self):
        if self.busy or (self.dg_view is not None and self.dg_view.busy):
            return
        w = tk.Toplevel(self)
        w.title("FFmpeg settings")
        w.transient(self)
        w.grab_set()
        w.configure(bg=BG)
        f = ttk.Frame(w, padding=18)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="FFmpeg executable or bin folder (blank = PATH)").pack(anchor="w")
        v = tk.StringVar(value=self.ffpath.get())
        ttk.Entry(f, textvariable=v, width=65).pack(fill="x", pady=8)

        def browse():
            p = filedialog.askopenfilename(parent=w, title="Select ffmpeg.exe")
            if p:
                v.set(p)

        def save():
            try:
                engine.resolve_tools(v.get().strip())
            except Exception as e:
                messagebox.showerror("FFmpeg not found", str(e), parent=w)
                return
            self.ffpath.set(v.get().strip())
            self.save_settings()
            w.destroy()

        ttk.Button(f, text="Browse executable", command=browse).pack(side="left")
        ttk.Button(f, text="Save and test", command=save, style="Accent.TButton").pack(side="right")

    def switch_workspace(self):
        if not self.show_media():
            return
        if self.mode.get() == "Audio":
            self.strategy.set("Convert · allow larger")
        elif self.mode.get() == "Video":
            self.strategy.set("Compress · quality")
        self.update_mode()

    def update_mode(self):
        m = self.mode.get()
        self.workspace_title.set({"Video":"Video studio","Audio":"Audio studio","Image":"Image studio","ZIP archive":"Archive studio"}[m])
        self.workspace_sub.set({"Video":"Compress or convert recordings without uploading them.","Audio":"Convert audio or explicitly extract a soundtrack.","Image":"Convert and resize images on your device.","ZIP archive":"Bundle files into a single lossless archive."}[m])
        if m == "Video":
            self.preset.grid()
        else:
            self.preset.grid_remove()
        formats = list(
            {
                "Video": engine.VIDEO,
                "Audio": engine.AUDIO,
                "Image": engine.IMAGE,
                "ZIP archive": {"ZIP": None},
            }[m]
        )
        self.formatbox.configure(values=formats)
        if self.fmt.get() not in formats:
            self.fmt.set(formats[0])
        visible = {
            "Video": ["format", "strategy", "quality", "res", "bitrate", "speed", "decode"],
            "Audio": ["format", "strategy", "bitrate", "decode"],
            "Image": ["format", "quality", "res", "decode"],
            "ZIP archive": [],
        }[m]
        if m == "Audio":
            self.strategybox.configure(values=["Convert · allow larger", "Compress · quality"])
            if self.strategy.get() not in self.strategybox.cget("values"):
                self.strategy.set("Convert · allow larger")
        else:
            self.strategybox.configure(values=["Compress · quality", "Compress · target %", "Compress · target MB", "Convert · allow larger"])
        if m == "Video" and self.strategy.get() in ("Compress · target %", "Compress · target MB"):
            visible.insert(2,"target")
            visible.remove("quality")
        if m == "Audio" and self.fmt.get() in ("WAV", "FLAC"):
            visible.remove("bitrate")
        for row in self.rows.values():
            row.grid_forget()
        # Two-column grid: wide fields span both columns, small ones pair up.
        r = c = 0
        for key in visible:
            wide = key in ("format", "strategy", "target", "decode")
            if wide and c:
                r, c = r + 1, 0
            self.rows[key].grid(
                row=r,
                column=c,
                columnspan=2 if wide else 1,
                sticky="ew",
                padx=(0, 0 if wide or c else 8),
            )
            r, c = (r + 1, 0) if wide or c else (r, 1)
        self.targetbox.configure(state="normal")
        self.hint.configure(
            text={
                "Video": "H.264: compatible. H.265: smaller. Audio retained.",
                "Audio": "Extracts or converts the first audio track. WAV and FLAC are lossless, "
                "so they have no bitrate setting.",
                "Image": "Converts images, or grabs the first frame of a video. Animated images "
                "become stills; transparent areas turn white in JPG.",
                "ZIP archive": "Bundles all listed files into one ZIP without changing them. "
                "Already-compressed media will shrink very little.",
            }[m]
        )

    def teaching(self):
        self.mode.set("Video")
        self.fmt.set("MP4 (H.265)")
        self.update_mode()
        self.strategy.set("Compress · quality")
        self.update_mode()
        self.quality.set("Balanced")
        self.res.set("480")
        self.bitrate.set("96")
        self.speed.set("fast")
        self.status.set("Teaching preset: H.265 · Balanced · 480p · 96 kbps · Fast.")

    def add_paths(self, paths):
        for p in paths:
            p = Path(p)
            if not p.is_file() or p.name.casefold() in SKIP_NAMES:
                continue
            if p.name.startswith(engine.TEMP_PREFIX):
                continue
            key = os.path.normcase(str(p.resolve()))
            if key in self.files:
                continue
            iid = self.tree.insert(
                "", "end", values=(p.name, size(p.stat().st_size), "Ready", "—", "—")
            )
            self.files[key] = (p, iid)
        self.refresh_list()
        self.status.set("New files are ready. Completed files are skipped; use Redo selected to repeat.")

    def add(self):
        self.add_paths(filedialog.askopenfilenames(title="Select files"))

    def add_folder(self):
        d = filedialog.askdirectory(title="Select folder (top-level files only)")
        if d:
            self.add_paths(
                p
                for p in sorted(Path(d).iterdir(), key=lambda x: x.name.casefold())
                if not p.name.startswith(".")
            )

    def redo_selected(self):
        if self.busy:
            return
        selected = self.tree.selection()
        for i in selected:
            self.completed.discard(i)
            self.errors.pop(i, None)
            self.tree.item(i, tags=())
            self.tree.set(i, "status", "Ready")
            self.tree.set(i, "output", "—")
            self.tree.set(i, "change", "—")
        self.refresh_list()
        self.status.set("Selected rows reset; previous outputs are preserved.")

    def remove(self):
        if self.busy:
            return
        selected = set(self.tree.selection())
        self.files = {k: v for k, v in self.files.items() if v[1] not in selected}
        for i in selected:
            self.completed.discard(i)
            self.errors.pop(i, None)
            self.tree.delete(i)
        self.refresh_list()

    def clear(self):
        if self.busy:
            return
        self.completed.clear()
        self.errors.clear()
        self.tree.delete(*self.tree.get_children())
        self.files.clear()
        self.refresh_list()
        self.status.set("Add files to get started.")

    def choose_output(self):
        d = filedialog.askdirectory(title="Select output folder")
        if d:
            self.out.set(d)
            self.save_settings()

    def output_folder(self):
        return (
            Path(self.out.get().strip())
            if self.out.get().strip()
            else next((p for p,i in self.files.values() if i not in self.completed), next(iter(self.files.values()))[0]).parent / "MediaDesk_Output"
        )

    def open_output(self):
        if not self.out.get().strip() and not self.files:
            return
        p = self.output_folder()
        if not p.exists():
            messagebox.showinfo(
                "Output folder", "The output folder will be created when processing starts."
            )
            return
        if os.name == "nt":
            os.startfile(str(p))
        else:
            subprocess.Popen(["xdg-open", str(p)])

    def show_errors(self, ids=None):
        entries = [(i, self.errors[i]) for i in (ids or self.errors) if i in self.errors]
        if not entries:
            return messagebox.showinfo("Processing errors", "No recorded errors in this queue.")
        report = "\n\n".join(f"{self.tree.set(i, 'name')}\n{err}" for i,err in entries)
        win = tk.Toplevel(self); win.title("MediaDesk · Processing report")
        win.geometry("760x460"); win.transient(self)
        ttk.Label(win,text="Processing report — originals remain unchanged",style="Section.TLabel").pack(anchor="w",padx=14,pady=10)
        body = ttk.Frame(win); body.pack(fill="both",expand=True,padx=14)
        scroll = ttk.Scrollbar(body); scroll.pack(side="right",fill="y")
        content = tk.Text(body,wrap="word",yscrollcommand=scroll.set)
        content.pack(fill="both",expand=True); scroll.configure(command=content.yview)
        content.insert("1.0",report); content.configure(state="disabled")
        controls=ttk.Frame(win); controls.pack(fill="x",padx=14,pady=10)
        def copy():
            self.clipboard_clear(); self.clipboard_append(report)
        def save():
            path=filedialog.asksaveasfilename(parent=win,defaultextension=".txt",filetypes=[("Text report","*.txt")])
            if path:
                try: Path(path).write_text(report,encoding="utf-8")
                except OSError as e: messagebox.showerror("Unable to save",str(e),parent=win)
        ttk.Button(controls,text="Copy report",command=copy).pack(side="left")
        ttk.Button(controls,text="Save report",command=save).pack(side="left",padx=8)
        ttk.Button(controls,text="Close",command=win.destroy).pack(side="right")

    def details(self, event=None):
        if self.busy:
            return
        ids = self.tree.selection()
        if not ids:
            return
        if ids[0] in self.errors:
            return self.show_errors(ids)
        p = next(p for p, i in self.files.values() if i == ids[0])
        self.status.set(f"Inspecting {p.name}…")
        try:
            tools = engine.resolve_tools(self.ffpath.get())
        except Exception as e:
            messagebox.showerror("FFmpeg", str(e))
            return

        def work():
            try:
                d = engine.probe(p, tools[1])
                v = d["video"] or {}
                a = d["audio"] or {}
                fps = v.get("avg_frame_rate", "0/0")
                try:
                    num, den = (float(x) for x in fps.split("/"))
                    fps = f"  {num / den:.3g} fps" if den else ""
                except ValueError:
                    fps = ""
                channels = f'  {a["channels"]} ch' if a.get("channels") else ""
                text = (
                    f"{p}\n\nSize: {size(p.stat().st_size)}\n"
                    f'Duration: {duration(d["duration"])}\n'
                    f'Video: {v.get("codec_name", "—")}  {v.get("width", "—")} × '
                    f'{v.get("height", "—")}{fps}\n'
                    f'Audio: {a.get("codec_name", "—")}{channels}'
                )
                self.events.put(("detail", text))
            except Exception as e:
                self.events.put(("detail", str(e)))

        threading.Thread(target=work, daemon=True).start()

    def set_busy(self, b):
        self.busy = b
        self.awake.set(b)
        state = "disabled" if b else "normal"
        for w in [
            self.removebtn,
            self.redobtn,
            self.clearbtn,
            self.preset,
            self.browse,
            self.destentry,
            self.startbtn,
            self.settingsbtn,
            self.check,
            *self.modebuttons,
        ]:
            w.configure(state=state)
        for w in self.widgets:
            w.configure(state="disabled" if b else "readonly")
        self.cancelbtn.configure(state="normal" if b else "disabled")
        if not b:
            self.targetbox.configure(state="normal")
            self.update_speed_hint()

    def start(self):
        if not self.files:
            return messagebox.showinfo("Add files", "Select at least one file.")
        m = self.mode.get()
        opts = {
            "mode": m,
            "format": self.fmt.get(),
            "quality": self.quality.get(),
            "resolution": self.res.get(),
            "bitrate": self.bitrate.get(),
            "speed": self.speed.get(),
            "decode": self.decode.get(),
        }
        if m in ("Video","Audio"):
            opts["require_smaller"] = self.strategy.get().startswith("Compress")
            if m == "Video" and "target" in self.strategy.get():
                try:
                    val=float(self.target.get())
                    if self.strategy.get().endswith("%"):
                        if not 0 < val < 100: raise ValueError()
                        opts["target_reduction"]=val
                    else:
                        if not 0 < val < 1e9: raise ValueError()
                        opts["target_bytes"]=int(val*1024*1024)
                except (ValueError,OverflowError):
                    return messagebox.showerror("Invalid target","Enter a positive target MB or percentage between 0 and 100.")
        try:
            tools = None if m == "ZIP archive" else engine.resolve_tools(self.ffpath.get())
            out = self.output_folder()
            out.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            return messagebox.showerror("Unable to start", str(e))
        batch = [(p,i) for p,i in self.files.values() if i not in self.completed]
        if not batch:
            return messagebox.showinfo("Nothing pending", "Add new files or use Redo selected to repeat a completed job.")
        sizes = []
        for p, i in batch:
            try: sizes.append(p.stat().st_size)
            except OSError: sizes.append(1)  # report missing file individually; continue batch
        # Do not remove another process’s temporary outputs automatically.
        free = engine.free_space(out)
        # All completed outputs accumulate; input total is only a rough guide.
        needed = sum(sizes)
        if free is not None and free < needed * 1.1:
            if not messagebox.askyesno(
                "Low disk space",
                f"Only {size(free)} is free in the output location; this batch may need "
                f"around {size(needed)} or more.\n\nStart anyway?",
            ):
                return
        self.batch_sizes = [max(1, s) for s in sizes]
        self.batch_started = time.monotonic()
        self.phase_key = None
        self.stage_progress.set(0)
        self.stage_label.set("STARTING")
        self.active_name.set(batch[0][0].name)
        self.stage_speed.set("—")
        self.stage_eta.set("Estimating…")
        self.media_clock.set("—")
        self.elapsed_text.set("0:00:00")
        self.latest_telemetry = None
        self.cancel.clear()
        self.set_busy(True)
        self.results = []
        self.save_settings()
        self.percent.set(0)
        self.total.set("Processing…")
        self.current.set("Preparing…")
        self.saved_size.set("0 B")
        self.status.set(f"Saving to {out}")
        for p, i in batch:
            self.tree.item(i, tags=())
            self.tree.set(i, "status", "Queued")
            self.tree.set(i, "output", "—")
            self.tree.set(i, "change", "—")

        def work():
            failed = 0
            done = 0
            if m == "ZIP archive":
                try:
                    r = engine.archive_files(
                        [p for p, i in batch],
                        out,
                        self.cancel,
                        lambda phase, pct: self.events.put(
                            ("progress", [i for p, i in batch], phase, pct, 0, 1)
                        ),
                    )
                    self.events.put(("zip_result", [i for p, i in batch], r))
                    done = len(batch)
                except engine.Cancelled:
                    pass
                except Exception as e:
                    for p, i in batch:
                        self.events.put(("error", i, str(e)))
                    failed = len(batch)
            else:
                for n, (p, i) in enumerate(batch):
                    if self.cancel.is_set():
                        break
                    try:
                        r = engine.process_media(
                            p,
                            out,
                            opts,
                            tools,
                            self.cancel,
                            lambda phase, pct: self.events.put(
                                ("progress", i, phase, pct, n, len(batch))
                            ),
                            telemetry=lambda phase, data: self.events.put(("telemetry",i,phase,data)),
                        )
                        self.events.put(("result", i, r))
                        done += 1
                    except engine.NotSmaller as e:
                        self.events.put(("not_smaller",i,str(e)))
                        failed += 1
                    except engine.Cancelled:
                        self.events.put(("cancelled", i))
                        break
                    except Exception as e:
                        failed += 1
                        self.events.put(("error", i, str(e)))
            self.events.put(("finished", done, failed, self.cancel.is_set()))

        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def update_overall(self, phase, pct, n):
        """Batch-wide progress weighted by file size, with a time estimate."""
        verify_share = 0.2 if self.decode.get() and self.mode.get() != "ZIP archive" else 0
        if phase == "Encoding":
            frac = pct / 100 * (1 - verify_share)
        elif phase == "Verifying":
            frac = 1 - verify_share + pct / 100 * verify_share
        else:
            frac = pct / 100
        sizes = self.batch_sizes or [1]
        if self.mode.get() == "ZIP archive":
            overall = frac
        else:
            overall = (sum(sizes[:n]) + sizes[min(n, len(sizes) - 1)] * frac) / sum(sizes)
        overall = max(0.0, min(1.0, overall))
        self.percent.set(overall * 100)
        elapsed = time.monotonic() - self.batch_started
        self.total.set(f"Approx. batch {overall * 100:.0f}%")

    def stop(self):
        self.cancel.set()
        self.status.set("Cancelling current operation. Completed files will be kept.")
        self.cancelbtn.configure(state="disabled")

    def drain(self):
        try:
            while True:
                event = self.events.get_nowait()
                kind = event[0]
                if kind == "progress":
                    _, ids, phase, pct, n, total = event
                    for i in ids if isinstance(ids, list) else [ids]:
                        self.tree.set(i, "status", f"{phase} {pct:.0f}%")
                    self.current.set(f"{pct:.1f}% · file {n + 1}/{total}")
                    key=(str(ids),phase)
                    if self.phase_key!=key:
                        self.phase_key=key
                        self.stage_label.set(phase.upper())
                        self.stage_speed.set("—")
                        self.stage_eta.set("Estimating…" if phase in ("Encoding","Verifying") else "—")
                        self.media_clock.set("—")
                        self.latest_telemetry=None
                        if isinstance(ids,list):
                            self.active_name.set("Creating archive")
                        else:
                            self.active_name.set(self.tree.set(ids,"name"))
                    self.stage_progress.set(pct)

                    self.update_overall(phase, pct, n)
                elif kind == "telemetry":
                    _, i, phase, data = event
                    if self.phase_key == (str(i),phase):
                        rate, pos, length = data.get("speed"),data.get("seconds"),data.get("duration")
                        if rate and rate>0:
                            self.stage_speed.set(f"{rate:.2f}× real time")
                        else:
                            self.stage_speed.set("—")
                        if pos is not None and length and length>0:
                            self.media_clock.set(f"{duration(pos) if pos else '0:00:00'} / {duration(length)}")
                            remaining=max(0,length-pos)
                            if rate and rate>0 and pos>=1 and remaining>1:
                                self.stage_eta.set(eta_text(remaining/rate).replace("about ","~").replace(" left",""))
                            elif remaining<=1:
                                self.stage_eta.set("Finalizing…")
                            else:
                                self.stage_eta.set("Estimating…")
                        self.latest_telemetry=time.monotonic()
                elif kind in ("result", "zip_result"):
                    _, ids, r = event
                    self.results.append(r)
                    ids = [ids] if kind == "result" else ids
                    change = (1 - r["size"] / max(1, r["original"])) * 100
                    for i in ids:
                        self.completed.add(i)
                        self.tree.set(i, "status", "Target missed" if r.get("target_missed") else ("✓ Done" if kind == "result" else "✓ Archived"))
                        if r.get("target_missed"):
                            self.errors[i] = f"Requested target: {size(r['target_bytes'])}; actual: {size(r['size'])}. Smaller output retained at {r['path']}. Target not achieved."
                        self.tree.item(i, tags=("done",))
                        self.tree.set(i, "output", size(r["size"]) if kind == "result" else "ZIP")
                        self.tree.set(
                            i,
                            "change",
                            f"−{change:.1f}%" if change >= 0 else f"+{-change:.1f}%",
                        )
                        if (change < 0 or r.get("target_missed")) and kind == "result":
                            self.tree.item(i, tags=("larger",))
                    self.status.set(f"Saved: {r['path']}")
                elif kind == "not_smaller":
                    _,i,err=event
                    self.errors[i]=err
                    self.completed.add(i)  # terminal attempt; explicit redo required
                    self.tree.set(i,"status","Target missed" if err.startswith("Target missed") else "Not smaller")
                    self.tree.item(i,tags=("larger",))
                    self.status.set(err)
                    self.errorbtn.configure(state="normal")
                elif kind == "error":
                    _, i, err = event
                    self.errors[i] = err
                    self.completed.add(i)  # failed attempts require deliberate retry
                    self.tree.set(i, "status", "✕ Failed")
                    self.status.set(err)
                    self.tree.item(i, tags=("failed",))
                    self.errorbtn.configure(state="normal")
                    print(err, file=sys.stderr)
                elif kind == "cancelled":
                    self.tree.set(event[1], "status", "Cancelled")
                elif kind == "finished":
                    _, done, failed, cancelled = event
                    self.set_busy(False)
                    elapsed = time.monotonic() - self.batch_started
                    saved = sum(x["original"] - x["size"] for x in self.results)
                    self.saved_size.set(size(saved))
                    summary = f"Net saved: {size(saved)}  ·  " if self.results else ""
                    self.total.set(summary + f"took {duration(max(1, elapsed))}")
                    self.current.set("Cancelled" if cancelled else ("Finished with errors" if failed else ("Finished with warnings" if any(x.get("target_missed") for x in self.results) else "Finished")))
                    warnings = sum(bool(x.get("target_missed")) for x in self.results)
                    self.stage_label.set("CANCELLED" if cancelled else ("CHECK ERRORS" if failed or warnings else "COMPLETE"))
                    self.active_name.set(f"{done-warnings} completed · {failed} failed · {warnings} target missed")
                    self.stage_progress.set(0 if cancelled else 100)
                    self.stage_speed.set("—")
                    self.stage_eta.set("—")
                    self.media_clock.set(size(saved)+" saved" if saved>=0 else size(-saved)+" larger")
                    self.elapsed_text.set(duration(max(1,elapsed)))
                    self.percent.set(0 if cancelled else 100)
                    self.status.set(
                        f"{done-warnings} completed · {failed} failed · {warnings} target missed. "
                        + (
                            "Batch cancelled."
                            if cancelled
                            else "Check output quality before deleting originals."
                        )
                    )
                    for i in self.tree.get_children():
                        if self.tree.set(i, "status") == "Queued":
                            self.tree.set(i, "status", "Not processed")
                    self.refresh_list()
                    larger = sum(1 for x in self.results if x["size"] > x["original"])
                    if larger and self.mode.get() != "ZIP archive":
                        self.status.set(
                            self.status.get()
                            + f" {larger} output(s) came out larger than the original"
                            " (allowed in conversion mode)."
                        )
                    if failed or warnings:
                        self.status.set(self.status.get() + " Use View errors for the processing report.")
                        if len(self.errors)==1:
                            self.status.set(next(iter(self.errors.values())))
                elif kind == "detail":
                    messagebox.showinfo("File details", event[1])
                    self.status.set("Ready")
        except queue.Empty:
            pass
        if self.busy:
            self.elapsed_text.set(duration(max(1,time.monotonic()-self.batch_started)))
            if self.latest_telemetry and time.monotonic()-self.latest_telemetry>8:
                self.stage_eta.set("Updating…")
                self.stage_speed.set("—")
        self.drain_job = self.after(100, self.drain)

    def close(self):
        if self.dg_view is not None and self.dg_view.busy:
            messagebox.showinfo("Request in progress", "Stop the transcription batch and allow the in-flight request to finish.")
            return
        if self.busy:
            if not messagebox.askyesno(
                "Processing in progress", "Cancel the batch and close after cleanup?"
            ):
                return
            self.stop()
            self.after(200, self.wait_close)
            return
        self.shutdown()

    def shutdown(self):
        self.after_cancel(self.drain_job)
        self.awake.set(False)
        self.save_settings()
        self.destroy()

    def wait_close(self):
        if self.worker and self.worker.is_alive():
            self.after(200, self.wait_close)
        else:
            self.shutdown()


if __name__ == "__main__":
    enable_high_dpi()
    App().mainloop()

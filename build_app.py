#!/usr/bin/env python3
"""
RipForge v2 — Build Script
Automated disc ripping with Plex-native naming & TMDb metadata.
Run:  python3 build_app.py
"""
import os, sys, stat, subprocess, struct, zlib, shutil

APP_NAME = "Rip Forge"
APP_DIR  = os.path.expanduser(f"~/Desktop/{APP_NAME}.app")
CONTENTS = os.path.join(APP_DIR, "Contents")
MACOS    = os.path.join(CONTENTS, "MacOS")
RESOURCES = os.path.join(CONTENTS, "Resources")

def make_png(pixels, w, h):
    def chunk(ct, d):
        c = ct + d
        return struct.pack('>I', len(d)) + c + struct.pack('>I', zlib.crc32(c) & 0xffffffff)
    raw = b''
    for row in pixels:
        raw += b'\x00'
        for r, g, b, a in row:
            raw += struct.pack('BBBB', r, g, b, a)
    return (b'\x89PNG\r\n\x1a\n'
            + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw, 9))
            + chunk(b'IEND', b''))

def create_icon():
    S = 256; cx = cy = S // 2; px = []
    for y in range(S):
        row = []
        for x in range(S):
            dx, dy = x - cx, y - cy; d = (dx*dx + dy*dy) ** 0.5
            if 16 < d < 118:
                t = (d - 16) / 102
                r = int(15 + 25*t); g = int(210 - 90*t); b = int(190 - 50*t); a = 255
                if d > 114: a = max(0, int(255*(118-d)/4))
                if d < 20:  a = min(255, int(255*(d-16)/4))
                if 56 < d < 64: r=min(255,r+70); g=min(255,g+50); b=min(255,b+50)
                if 85 < d < 90: r=min(255,r+30); g=min(255,g+30); b=min(255,b+30)
                row.append((r,g,b,a))
            else: row.append((0,0,0,0))
        px.append(row)
    png = make_png(px, S, S)
    entry = b'ic08' + struct.pack('>I', len(png)+8) + png
    icns = b'icns' + struct.pack('>I', len(entry)+8) + entry
    with open(os.path.join(RESOURCES, f"{APP_NAME}.icns"), 'wb') as f: f.write(icns)

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# MAIN APPLICATION
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
MAIN_SCRIPT = r'''#!/usr/bin/env python3
"""RipForge v2 — Automated Disc Ripping with Plex Naming & TMDb Metadata"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import subprocess, threading, os, re, json, time, shutil, glob, math
from datetime import datetime
from urllib.request import urlopen, Request
from urllib.parse import quote
from urllib.error import URLError

HOME = os.path.expanduser("~")
CFG_PATH  = os.path.join(HOME, ".ripforge.json")
LOG_PATH  = os.path.join(HOME, "Desktop", "ripforge_log.txt")
DEFAULT_OUT  = os.path.join(HOME, "Movies", "RipForge")
DEFAULT_TEMP = os.path.join(HOME, "Movies", "RipForge", "_raw")

MAKEMKV_HINTS = [
    "/Applications/MakeMKV.app/Contents/MacOS/makemkvcon",
    "/usr/local/bin/makemkvcon", "/opt/homebrew/bin/makemkvcon",
]
HB_HINTS = [
    "/Applications/HandBrakeCLI",
    "/usr/local/bin/HandBrakeCLI", "/opt/homebrew/bin/HandBrakeCLI",
]
def find_bin(hints):
    for p in hints:
        if os.path.isfile(p) and os.access(p, os.X_OK): return p
    return ""

# ── Plex Extras Folder Types ──────────────────────────────────────────
PLEX_EXTRAS = {
    "Behind The Scenes": ["behind the scenes", "behind-the-scenes", "making of",
                          "bts", "production"],
    "Deleted Scenes":    ["deleted scene", "deleted scenes", "extended scene",
                          "alternate scene"],
    "Featurettes":       ["featurette", "feature", "special feature", "bonus"],
    "Interviews":        ["interview", "cast", "director", "conversation"],
    "Trailers":          ["trailer", "teaser", "preview", "promo"],
    "Other":             [],  # Fallback
}

# ── Plex-Optimized Presets ─────────────────────────────────────────────
PRESETS = {
    "Plex Optimal (H.265 1080p)": {
        "ext": "mkv",
        "args": ["-e","x265","-q","20","--encoder-preset","medium",
                 "-a","1,2,3,4,5,6","-E","copy","--audio-fallback","aac",
                 "-s","1,2,3,4,5,6,7,8","--subtitle-burned=none",
                 "--maxWidth","1920","--maxHeight","1080",
                 "--decomb","--loose-anamorphic",
                 "--markers"],
    },
    "Plex Optimal (H.264 1080p)": {
        "ext": "mkv",
        "args": ["-e","x264","-q","20","--encoder-preset","medium",
                 "-a","1,2,3,4,5,6","-E","copy","--audio-fallback","aac",
                 "-s","1,2,3,4,5,6,7,8","--subtitle-burned=none",
                 "--maxWidth","1920","--maxHeight","1080",
                 "--decomb","--loose-anamorphic",
                 "--markers"],
    },
    "Plex 4K (H.265 HDR)": {
        "ext": "mkv",
        "args": ["-e","x265","-q","18","--encoder-preset","slow",
                 "-a","1,2,3,4,5,6","-E","copy","--audio-fallback","aac",
                 "-s","1,2,3,4,5,6,7,8","--subtitle-burned=none",
                 "--maxWidth","3840","--maxHeight","2160",
                 "--decomb","--loose-anamorphic",
                 "--markers"],
    },
    "Plex Direct Play (H.264 MP4)": {
        "ext": "mp4",
        "args": ["-e","x264","-q","20","--encoder-preset","medium",
                 "-a","1","-E","aac","-B","256","-6","stereo",
                 "--maxWidth","1920","--maxHeight","1080",
                 "--decomb","--loose-anamorphic",
                 "--markers"],
    },
    "Fast 1080p (Quick)": {
        "ext": "mkv",
        "args": ["-e","x264","-q","22","--encoder-preset","veryfast",
                 "-a","1","-E","copy","--audio-fallback","aac",
                 "--maxWidth","1920","--maxHeight","1080",
                 "--decomb","--loose-anamorphic"],
    },
    "Copy Only (No Re-encode)": {
        "ext": "mkv", "args": [],
    },
}

# ── Config ─────────────────────────────────────────────────────────────
def load_cfg():
    d = {
        "makemkv": find_bin(MAKEMKV_HINTS), "handbrake": find_bin(HB_HINTS),
        "output": DEFAULT_OUT, "temp": DEFAULT_TEMP,
        "preset": "Plex Optimal (H.265 1080p)",
        "min_length": 120, "auto_eject": True, "delete_raw": True,
        "tmdb_key": "", "disc_type": "movie",
        "show_name": "", "season_num": 1, "ep_start": 1,
    }
    if os.path.exists(CFG_PATH):
        try:
            with open(CFG_PATH) as f: d.update(json.load(f))
        except: pass
    return d
def save_cfg(c):
    with open(CFG_PATH,'w') as f: json.dump(c, f, indent=2)

# ── TMDb API ───────────────────────────────────────────────────────────
TMDB_BASE = "https://api.themoviedb.org/3"

def tmdb_get(path, key, params=""):
    url = f"{TMDB_BASE}{path}?api_key={key}&language=en-US{params}"
    try:
        req = Request(url, headers={"Accept":"application/json"})
        with urlopen(req, timeout=10) as r:
            return json.loads(r.read())
    except Exception as e:
        return {"error": str(e)}

def tmdb_search_movie(query, key):
    data = tmdb_get("/search/movie", key, f"&query={quote(query)}")
    if "results" in data:
        return data["results"][:8]
    return []

def tmdb_search_tv(query, key):
    data = tmdb_get("/search/tv", key, f"&query={quote(query)}")
    if "results" in data:
        return data["results"][:8]
    return []

def tmdb_movie_details(mid, key):
    return tmdb_get(f"/movie/{mid}", key)

def tmdb_season_episodes(show_id, season, key):
    data = tmdb_get(f"/tv/{show_id}/season/{season}", key)
    if "episodes" in data:
        return data["episodes"]
    return []

# ── Title Classification ──────────────────────────────────────────────
def classify_titles(titles_info, disc_type, min_ep_sec=600):
    """
    titles_info: list of dicts with keys: index, name, duration_sec, size_bytes, chapters
    Returns list of dicts with added 'role' key:
        movie:  'main' | 'extra'
        tv:     'episode' | 'extra'
    Sorted: main/episodes first (by disc order), then extras
    """
    if not titles_info:
        return []

    durations = [t["duration_sec"] for t in titles_info]
    longest = max(durations) if durations else 0

    if disc_type == "movie":
        # Main feature = longest title (or within 90% of longest)
        threshold = longest * 0.75
        for t in titles_info:
            if t["duration_sec"] >= threshold:
                t["role"] = "main"
            else:
                t["role"] = "extra"
    else:
        # TV: episodes are titles with similar durations (within 40% of median long title)
        long_titles = [d for d in durations if d >= min_ep_sec]
        if long_titles:
            median_len = sorted(long_titles)[len(long_titles)//2]
            ep_low  = median_len * 0.55
            ep_high = median_len * 1.45
            for t in titles_info:
                if ep_low <= t["duration_sec"] <= ep_high:
                    t["role"] = "episode"
                else:
                    t["role"] = "extra"
        else:
            for t in titles_info:
                t["role"] = "extra"

    # Sort: main/episode first (preserve disc order), then extras
    primary = [t for t in titles_info if t["role"] in ("main","episode")]
    extras  = [t for t in titles_info if t["role"] == "extra"]
    return primary + extras

def guess_extra_folder(title_name):
    """Map a MakeMKV title name to a Plex extras subfolder."""
    name_lower = (title_name or "").lower()
    for folder, keywords in PLEX_EXTRAS.items():
        for kw in keywords:
            if kw in name_lower:
                return folder
    return "Featurettes"  # Default for unrecognized extras

def fmt_duration(sec):
    h = sec // 3600
    m = (sec % 3600) // 60
    s = sec % 60
    if h > 0: return f"{h}h{m:02d}m{s:02d}s"
    return f"{m}m{s:02d}s"

def sanitize_filename(name):
    """Remove chars that are bad for filenames."""
    name = re.sub(r'[<>:"/\\|?*]', '', name)
    name = re.sub(r'\s+', ' ', name).strip()
    return name

# ── Colors ─────────────────────────────────────────────────────────────
P = {
    "bg":"#0c0e14","card":"#13161f","card2":"#191d28","border":"#252a37",
    "text":"#e4e6ed","dim":"#5e6578","accent":"#22d3a7","accent_h":"#19b894",
    "red":"#f04848","orange":"#f5a623","blue":"#4a90d9","green":"#34d399",
    "purple":"#a78bfa","yellow":"#fbbf24",
}

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
class App:
    def __init__(self):
        self.cfg = load_cfg()
        self.root = tk.Tk()
        self.root.title("RipForge")
        self.root.geometry("960x820")
        self.root.configure(bg=P["bg"])
        self.root.minsize(860, 700)
        self.busy = False
        self.cancel_flag = False
        self.proc = None
        self.ripped_files = []
        self.disc_titles = []    # Parsed TINFO from MakeMKV scan
        self.tmdb_info = None    # Movie or Show metadata
        self.episode_map = {}    # ep_number -> episode name
        self._build_styles()
        self._build_ui()
        self._ensure_dirs()

    def _build_styles(self):
        s = ttk.Style(); s.theme_use("clam")
        for w in ("TFrame","TLabel","TCheckbutton","TRadiobutton",
                   "TLabelframe","TLabelframe.Label"):
            s.configure(w, background=P["bg"], foreground=P["text"])
        s.configure("Card.TFrame", background=P["card"])
        s.configure("Card.TLabel", background=P["card"], foreground=P["text"])
        s.configure("Dim.TLabel",  background=P["bg"],   foreground=P["dim"])
        s.configure("DimC.TLabel", background=P["card"],  foreground=P["dim"])
        s.configure("Head.TLabel", background=P["bg"], foreground=P["text"],
                     font=("Helvetica Neue",22,"bold"))
        s.configure("Sub.TLabel",  background=P["bg"], foreground=P["dim"],
                     font=("Helvetica Neue",12))
        s.configure("Sec.TLabel",  background=P["bg"], foreground=P["text"],
                     font=("Helvetica Neue",13,"bold"))
        s.configure("Tag.TLabel",  background=P["accent"], foreground="#0c0e14",
                     font=("Menlo",9,"bold"), padding=(6,2))
        s.configure("TagExtra.TLabel", background=P["purple"], foreground="#fff",
                     font=("Menlo",9,"bold"), padding=(6,2))
        s.configure("Status.TLabel", background=P["bg"], foreground=P["accent"],
                     font=("Helvetica Neue",12,"bold"))
        s.configure("Accent.TButton", background=P["accent"], foreground="#0c0e14",
                     font=("Helvetica Neue",13,"bold"), padding=(18,10))
        s.map("Accent.TButton",
               background=[("active",P["accent_h"]),("disabled",P["border"])],
               foreground=[("disabled",P["dim"])])
        s.configure("Tool.TButton", background=P["card2"], foreground=P["text"],
                     font=("Helvetica Neue",11), padding=(12,7))
        s.map("Tool.TButton", background=[("active",P["border"])],
               foreground=[("disabled",P["dim"])])
        s.configure("Small.TButton", background=P["card2"], foreground=P["text"],
                     font=("Helvetica Neue",10), padding=(8,4))
        s.map("Small.TButton", background=[("active",P["border"])])
        s.configure("Stop.TButton", background=P["red"], foreground="#fff",
                     font=("Helvetica Neue",12,"bold"), padding=(14,8))
        s.map("Stop.TButton", background=[("active","#d03030")])
        s.configure("green.Horizontal.TProgressbar",
                     troughcolor=P["card2"], background=P["accent"], thickness=8)

    # ── UI ─────────────────────────────────────────────────────────────
    def _build_ui(self):
        r = self.root
        # Header
        hdr = ttk.Frame(r); hdr.pack(fill="x", padx=28, pady=(22,0))
        ttk.Label(hdr, text="⏏  RipForge", style="Head.TLabel").pack(side="left")
        ttk.Button(hdr, text="⚙  Settings", style="Tool.TButton",
                   command=self._open_settings).pack(side="right")
        ttk.Label(r, text="Rip  →  identify  →  encode  →  Plex-ready.",
                  style="Sub.TLabel").pack(anchor="w", padx=30, pady=(4,14))

        # ── Disc Type + Metadata Row ───────────────────────────────────
        meta = ttk.Frame(r); meta.pack(fill="x", padx=28, pady=(0,6))
        ttk.Label(meta, text="Type", style="Dim.TLabel").pack(side="left")
        self.type_var = tk.StringVar(value=self.cfg["disc_type"])
        for val, lbl in [("movie","Movie"),("tv","TV Show")]:
            ttk.Radiobutton(meta, text=lbl, variable=self.type_var, value=val,
                            command=self._on_type_change).pack(side="left", padx=(8,4))

        ttk.Label(meta, text="  │  ", style="Dim.TLabel").pack(side="left")
        # Show name (for TV)
        self.show_frame = ttk.Frame(meta)
        ttk.Label(self.show_frame, text="Show", style="Dim.TLabel").pack(side="left")
        self.show_var = tk.StringVar(value=self.cfg.get("show_name",""))
        ttk.Entry(self.show_frame, textvariable=self.show_var, width=20,
                  font=("Menlo",11)).pack(side="left", padx=(6,8))
        ttk.Label(self.show_frame, text="S", style="Dim.TLabel").pack(side="left")
        self.season_var = tk.StringVar(value=str(self.cfg.get("season_num",1)))
        ttk.Entry(self.show_frame, textvariable=self.season_var, width=3,
                  font=("Menlo",11)).pack(side="left", padx=(2,8))
        ttk.Label(self.show_frame, text="Ep start", style="Dim.TLabel").pack(side="left")
        self.epstart_var = tk.StringVar(value=str(self.cfg.get("ep_start",1)))
        ttk.Entry(self.show_frame, textvariable=self.epstart_var, width=3,
                  font=("Menlo",11)).pack(side="left", padx=(2,0))
        self._on_type_change()

        # ── Preset + Output Row ────────────────────────────────────────
        row = ttk.Frame(r); row.pack(fill="x", padx=28, pady=(6,6))
        ttk.Label(row, text="Preset", style="Dim.TLabel").pack(side="left")
        self.preset_var = tk.StringVar(value=self.cfg["preset"])
        cb = ttk.Combobox(row, textvariable=self.preset_var,
                          values=list(PRESETS.keys()), state="readonly", width=30,
                          font=("Menlo",11))
        cb.pack(side="left", padx=(8,16))
        cb.bind("<<ComboboxSelected>>", lambda e: self._save())

        ttk.Label(row, text="Output", style="Dim.TLabel").pack(side="left")
        self.out_var = tk.StringVar(value=self.cfg["output"])
        ttk.Entry(row, textvariable=self.out_var, width=24,
                  font=("Menlo",11)).pack(side="left", padx=(8,4))
        ttk.Button(row, text="…", style="Small.TButton", width=3,
                   command=self._pick_output).pack(side="left")

        # ── Action Buttons ─────────────────────────────────────────────
        acts = ttk.Frame(r); acts.pack(fill="x", padx=28, pady=(8,6))
        self.scan_btn = ttk.Button(acts, text="🔍  Scan Disc",
                                   style="Tool.TButton", command=self._start_scan)
        self.scan_btn.pack(side="left")
        self.rip_btn = ttk.Button(acts, text="▶  Rip & Encode",
                                  style="Accent.TButton", command=self._start_rip)
        self.rip_btn.pack(side="left", padx=(10,0))
        self.enc_btn = ttk.Button(acts, text="⟳  Encode MKVs",
                                  style="Tool.TButton", command=self._encode_existing)
        self.enc_btn.pack(side="left", padx=(10,0))
        self.stop_btn = ttk.Button(acts, text="■  Cancel",
                                   style="Stop.TButton", command=self._cancel)
        self.stop_btn.pack(side="left", padx=(10,0))
        self.stop_btn.state(["disabled"])

        # ── Title List (scan results) ──────────────────────────────────
        self.titles_frame = ttk.Frame(r)
        self.titles_frame.pack(fill="x", padx=28, pady=(6,2))
        ttk.Label(self.titles_frame, text="Disc Titles", style="Sec.TLabel").pack(
            anchor="w", pady=(0,4))
        self.titles_canvas = tk.Canvas(self.titles_frame, bg=P["card"],
                                        highlightthickness=1,
                                        highlightbackground=P["border"],
                                        height=140)
        self.titles_sb = ttk.Scrollbar(self.titles_frame, orient="vertical",
                                        command=self.titles_canvas.yview)
        self.titles_inner = ttk.Frame(self.titles_canvas, style="Card.TFrame")
        self.titles_inner.bind("<Configure>",
            lambda e: self.titles_canvas.configure(scrollregion=self.titles_canvas.bbox("all")))
        self.titles_canvas.create_window((0,0), window=self.titles_inner, anchor="nw")
        self.titles_canvas.configure(yscrollcommand=self.titles_sb.set)
        self.titles_canvas.pack(side="left", fill="both", expand=True)
        self.titles_sb.pack(side="right", fill="y")
        self.title_rows = []  # Will hold UI rows

        # ── Progress ───────────────────────────────────────────────────
        pf = ttk.Frame(r); pf.pack(fill="x", padx=28, pady=(8,2))
        self.phase_var = tk.StringVar(value="Idle — insert a disc and Scan or Rip")
        ttk.Label(pf, textvariable=self.phase_var, style="Status.TLabel").pack(side="left")
        self.pct_var = tk.StringVar(value="")
        ttk.Label(pf, textvariable=self.pct_var, style="Dim.TLabel",
                  font=("Menlo",11)).pack(side="right")
        self.prog = ttk.Progressbar(r, style="green.Horizontal.TProgressbar",
                                     mode="determinate", maximum=100)
        self.prog.pack(fill="x", padx=28, pady=(2,8))

        # ── Log ────────────────────────────────────────────────────────
        ttk.Label(r, text="Log", style="Sec.TLabel").pack(anchor="w", padx=30, pady=(2,2))
        log_frame = tk.Frame(r, bg=P["card"], highlightbackground=P["border"],
                             highlightthickness=1)
        log_frame.pack(fill="both", expand=True, padx=28, pady=(0,16))
        self.log = tk.Text(log_frame, bg=P["card"], fg=P["dim"],
                           insertbackground=P["accent"], selectbackground=P["accent"],
                           selectforeground="#0c0e14", font=("Menlo",11),
                           bd=0, padx=12, pady=10, wrap="word", highlightthickness=0)
        sb = ttk.Scrollbar(log_frame, command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.log.pack(fill="both", expand=True)
        self.log.configure(state="disabled")
        for tag, color in [("info",P["text"]),("ok",P["green"]),("warn",P["orange"]),
                           ("err",P["red"]),("accent",P["accent"]),("dim",P["dim"]),
                           ("purple",P["purple"]),("blue",P["blue"])]:
            self.log.tag_configure(tag, foreground=color)

        # Status bar
        bar = tk.Frame(r, bg=P["card2"], height=30); bar.pack(fill="x", side="bottom")
        self.tool_lbl = tk.Label(bar, bg=P["card2"], fg=P["dim"],
                                 font=("Menlo",10), anchor="w")
        self.tool_lbl.pack(fill="x", padx=14, pady=5)
        self._update_tool_status()

    # ── Helpers ────────────────────────────────────────────────────────
    def _ensure_dirs(self):
        os.makedirs(self.cfg["output"], exist_ok=True)
        os.makedirs(self.cfg["temp"], exist_ok=True)
    def _save(self):
        self.cfg["preset"] = self.preset_var.get()
        self.cfg["output"] = self.out_var.get()
        self.cfg["disc_type"] = self.type_var.get()
        self.cfg["show_name"] = self.show_var.get()
        try: self.cfg["season_num"] = int(self.season_var.get())
        except: pass
        try: self.cfg["ep_start"] = int(self.epstart_var.get())
        except: pass
        save_cfg(self.cfg)
    def _pick_output(self):
        d = filedialog.askdirectory(initialdir=self.cfg["output"])
        if d: self.out_var.set(d); self.cfg["output"]=d; save_cfg(self.cfg)
    def _on_type_change(self):
        if self.type_var.get() == "tv":
            self.show_frame.pack(side="left")
        else:
            self.show_frame.pack_forget()
    def _update_tool_status(self):
        mk = "✓ MakeMKV" if self.cfg["makemkv"] else "✗ MakeMKV"
        hb = "✓ HandBrake" if self.cfg["handbrake"] else "✗ HandBrake"
        tm = "✓ TMDb" if self.cfg["tmdb_key"] else "○ TMDb (no key)"
        self.tool_lbl.config(text=f"  {mk}   {hb}   {tm}")
    def _log(self, msg, tag="dim"):
        self.log.configure(state="normal")
        ts = datetime.now().strftime("%H:%M:%S")
        self.log.insert("end", f"[{ts}] ", "dim")
        self.log.insert("end", msg+"\n", tag)
        self.log.see("end")
        self.log.configure(state="disabled")
    def _set_phase(self, t): self.phase_var.set(t)
    def _set_pct(self, v):
        self.prog["value"] = v
        self.pct_var.set(f"{int(v)}%" if v > 0 else "")
    def _set_busy(self, b):
        self.busy = b
        st = ["disabled"] if b else ["!disabled"]
        for btn in (self.rip_btn, self.enc_btn, self.scan_btn): btn.state(st)
        self.stop_btn.state(["!disabled"] if b else ["disabled"])
        if not b:
            self._set_phase("Idle"); self._set_pct(0); self.cancel_flag = False
    def _cancel(self):
        self.cancel_flag = True
        if self.proc:
            try: self.proc.kill()
            except: pass
        self._log("Cancelled.", "warn")

    # ── Settings ───────────────────────────────────────────────────────
    def _open_settings(self):
        w = tk.Toplevel(self.root); w.title("Settings"); w.geometry("600x500")
        w.configure(bg=P["bg"]); w.transient(self.root); w.grab_set()
        def mkrow(parent, label, var, browse_type=None):
            f = tk.Frame(parent, bg=P["bg"]); f.pack(fill="x", padx=20, pady=5)
            tk.Label(f, text=label, bg=P["bg"], fg=P["dim"],
                     font=("Helvetica Neue",12), width=18, anchor="w").pack(side="left")
            e = tk.Entry(f, textvariable=var, bg=P["card"], fg=P["text"],
                         insertbackground=P["accent"], font=("Menlo",11), bd=0,
                         highlightthickness=1, highlightcolor=P["border"],
                         highlightbackground=P["border"])
            e.pack(side="left", fill="x", expand=True, ipady=4, padx=(0,6))
            if browse_type:
                def pick():
                    if browse_type == "file":
                        p = filedialog.askopenfilename()
                    else:
                        p = filedialog.askdirectory()
                    if p: var.set(p)
                tk.Button(f, text="…", bg=P["card2"], fg=P["text"],
                          font=("Menlo",11), bd=0, command=pick, width=3).pack(side="right")
        tk.Label(w, text="Paths & Preferences", bg=P["bg"], fg=P["text"],
                 font=("Helvetica Neue",16,"bold")).pack(anchor="w", padx=20, pady=(20,8))
        mk_v = tk.StringVar(value=self.cfg["makemkv"])
        hb_v = tk.StringVar(value=self.cfg["handbrake"])
        out_v = tk.StringVar(value=self.cfg["output"])
        tmp_v = tk.StringVar(value=self.cfg["temp"])
        ml_v = tk.StringVar(value=str(self.cfg["min_length"]))
        tmdb_v = tk.StringVar(value=self.cfg["tmdb_key"])
        mkrow(w, "makemkvcon path", mk_v, "file")
        mkrow(w, "HandBrakeCLI path", hb_v, "file")
        mkrow(w, "Output folder", out_v, "dir")
        mkrow(w, "Temp/raw folder", tmp_v, "dir")
        mkrow(w, "Min title (sec)", ml_v)

        # TMDb key
        tk.Label(w, text="TMDb Integration", bg=P["bg"], fg=P["text"],
                 font=("Helvetica Neue",14,"bold")).pack(anchor="w", padx=20, pady=(14,4))
        tk.Label(w, text="Free API key from themoviedb.org → Settings → API",
                 bg=P["bg"], fg=P["dim"], font=("Helvetica Neue",11)).pack(
                     anchor="w", padx=20, pady=(0,4))
        mkrow(w, "TMDb API key", tmdb_v)

        # Checkboxes
        ej_v = tk.BooleanVar(value=self.cfg["auto_eject"])
        del_v = tk.BooleanVar(value=self.cfg["delete_raw"])
        cf = tk.Frame(w, bg=P["bg"]); cf.pack(fill="x", padx=20, pady=10)
        for var, txt in [(ej_v,"Auto-eject disc after rip"),
                         (del_v,"Delete raw MKVs after encode")]:
            tk.Checkbutton(cf, text=txt, variable=var, bg=P["bg"], fg=P["text"],
                           selectcolor=P["card"], activebackground=P["bg"],
                           activeforeground=P["accent"],
                           font=("Helvetica Neue",12)).pack(anchor="w", pady=2)
        def do_save():
            self.cfg.update({"makemkv":mk_v.get(),"handbrake":hb_v.get(),
                "output":out_v.get(),"temp":tmp_v.get(),"tmdb_key":tmdb_v.get(),
                "auto_eject":ej_v.get(),"delete_raw":del_v.get()})
            try: self.cfg["min_length"]=int(ml_v.get())
            except: pass
            save_cfg(self.cfg); self.out_var.set(self.cfg["output"])
            self._update_tool_status(); self._ensure_dirs(); w.destroy()
        bf = tk.Frame(w, bg=P["bg"]); bf.pack(fill="x", padx=20, pady=14)
        tk.Button(bf, text="Save", bg=P["accent"], fg="#0c0e14",
                  font=("Helvetica Neue",13,"bold"), bd=0, padx=20, pady=8,
                  command=do_save).pack(side="right")
        tk.Button(bf, text="Cancel", bg=P["card2"], fg=P["text"],
                  font=("Helvetica Neue",12), bd=0, padx=14, pady=8,
                  command=w.destroy).pack(side="right", padx=(0,10))

    # ── Scan Disc ──────────────────────────────────────────────────────
    def _start_scan(self):
        if not self.cfg["makemkv"]:
            messagebox.showerror("Missing", "makemkvcon not found. Set path in Settings.")
            return
        self._save(); self._set_busy(True)
        threading.Thread(target=self._scan_thread, daemon=True).start()

    def _scan_thread(self):
        try:
            self._do_scan()
        except Exception as e:
            self.root.after(0, self._log, f"Scan error: {e}", "err")
        finally:
            self.root.after(0, self._set_busy, False)

    def _do_scan(self):
        mkv = self.cfg["makemkv"]
        self.root.after(0, self._set_phase, "Scanning disc…")
        self.root.after(0, self._log, "Scanning disc for titles…", "info")
        self.root.after(0, lambda: self.prog.configure(mode="indeterminate"))
        self.root.after(0, self.prog.start)

        cmd = [mkv, "-r", f"--minlength={self.cfg['min_length']}", "info", "disc:0"]
        self.root.after(0, self._log, f"$ {' '.join(cmd)}", "dim")
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
            output = result.stdout + "\n" + result.stderr
        except subprocess.TimeoutExpired:
            self.root.after(0, self._log, "Scan timed out.", "err")
            self._stop_indeterminate(); return
        except FileNotFoundError:
            self.root.after(0, self._log, "makemkvcon not found.", "err")
            self._stop_indeterminate(); return

        self._stop_indeterminate()

        # Parse disc name
        disc_name = "Unknown_Disc"
        m = re.search(r'CINFO:2,0,"(.+?)"', output)
        if m:
            disc_name = m.group(1)

        # Parse TINFO lines
        # TINFO:title_id,attribute_id,code,"value"
        # Attr IDs: 2=name, 9=duration(H:MM:SS), 10=disk_size, 8=chapters, 11=bytes
        titles = {}
        for m in re.finditer(r'TINFO:(\d+),(\d+),\d+,"(.+?)"', output):
            tid, attr, val = int(m.group(1)), int(m.group(2)), m.group(3)
            if tid not in titles:
                titles[tid] = {"index": tid, "name": "", "duration_sec": 0,
                               "size_bytes": 0, "chapters": 0, "duration_str": ""}
            if attr == 2:   titles[tid]["name"] = val
            elif attr == 9:
                titles[tid]["duration_str"] = val
                parts = val.split(":")
                try:
                    h, mi, s = int(parts[0]), int(parts[1]), int(parts[2])
                    titles[tid]["duration_sec"] = h*3600 + mi*60 + s
                except: pass
            elif attr == 10: titles[tid]["size_bytes_str"] = val
            elif attr == 11:
                try: titles[tid]["size_bytes"] = int(val)
                except: pass
            elif attr == 8:
                try: titles[tid]["chapters"] = int(val)
                except: pass

        if not titles:
            self.root.after(0, self._log, "No titles found. Is a disc inserted?", "warn")
            for line in output.strip().split('\n')[-8:]:
                self.root.after(0, self._log, f"  {line.strip()}", "dim")
            return

        title_list = sorted(titles.values(), key=lambda t: t["index"])
        disc_type = self.type_var.get()
        classified = classify_titles(title_list, disc_type, self.cfg["min_length"])
        self.disc_titles = classified

        self.root.after(0, self._log,
            f"Disc: '{disc_name}' — {len(classified)} title(s) found", "ok")
        self.root.after(0, self._log,
            f"Classified as: {disc_type.upper()}", "accent")

        # TMDb lookup
        self.tmdb_info = None
        self.episode_map = {}
        if self.cfg["tmdb_key"]:
            self.root.after(0, self._log, "Looking up metadata on TMDb…", "blue")
            search_name = disc_name.replace("_"," ")
            if disc_type == "movie":
                results = tmdb_search_movie(search_name, self.cfg["tmdb_key"])
                if results:
                    best = results[0]
                    self.tmdb_info = best
                    title = best.get("title", disc_name)
                    year = best.get("release_date","")[:4]
                    self.root.after(0, self._log,
                        f"TMDb match: {title} ({year})", "ok")
                else:
                    self.root.after(0, self._log,
                        "No TMDb movie match. Will use disc name.", "warn")
            else:
                search_q = self.show_var.get() or search_name
                results = tmdb_search_tv(search_q, self.cfg["tmdb_key"])
                if results:
                    best = results[0]
                    self.tmdb_info = best
                    show_title = best.get("name", search_q)
                    show_id = best["id"]
                    self.root.after(0, self._log,
                        f"TMDb match: {show_title}", "ok")
                    # Fetch episode list
                    season = int(self.season_var.get() or 1)
                    eps = tmdb_season_episodes(show_id, season, self.cfg["tmdb_key"])
                    for ep in eps:
                        self.episode_map[ep["episode_number"]] = ep.get("name","")
                    if eps:
                        self.root.after(0, self._log,
                            f"Loaded {len(eps)} episode names for Season {season}", "ok")
                else:
                    self.root.after(0, self._log,
                        "No TMDb TV match. Will use generic names.", "warn")
        else:
            self.root.after(0, self._log,
                "No TMDb key — add one in Settings for auto-naming.", "dim")

        # Build naming preview
        names = self._build_name_map(classified, disc_name)
        self.root.after(0, self._show_title_list, classified, names)

    def _stop_indeterminate(self):
        self.root.after(0, self.prog.stop)
        self.root.after(0, lambda: self.prog.configure(mode="determinate"))

    def _build_name_map(self, titles, disc_name):
        """Return dict: title_index -> (dest_relative_path, display_label)"""
        disc_type = self.type_var.get()
        names = {}
        ep_counter = int(self.epstart_var.get() or 1)

        if disc_type == "movie":
            if self.tmdb_info:
                movie_title = sanitize_filename(self.tmdb_info.get("title", disc_name))
                year = self.tmdb_info.get("release_date","")[:4]
            else:
                movie_title = sanitize_filename(disc_name.replace("_"," "))
                year = ""
            folder = f"{movie_title} ({year})" if year else movie_title
            extra_counter = {}

            for t in titles:
                if t["role"] == "main":
                    ext = PRESETS[self.cfg["preset"]]["ext"]
                    path = os.path.join(folder, f"{movie_title} ({year}).{ext}" if year
                                        else f"{movie_title}.{ext}")
                    names[t["index"]] = (path, f"🎬 {movie_title}")
                else:
                    extra_folder = guess_extra_folder(t.get("name",""))
                    count = extra_counter.get(extra_folder, 0) + 1
                    extra_counter[extra_folder] = count
                    raw_name = t.get("name","") or f"extra_{count}"
                    clean = sanitize_filename(raw_name)
                    ext = PRESETS[self.cfg["preset"]]["ext"]
                    path = os.path.join(folder, extra_folder, f"{clean}.{ext}")
                    names[t["index"]] = (path, f"🎞  {extra_folder}/{clean}")
        else:
            show = sanitize_filename(self.show_var.get()
                    or (self.tmdb_info or {}).get("name","")
                    or disc_name.replace("_"," "))
            season = int(self.season_var.get() or 1)
            season_folder = f"Season {season:02d}"

            for t in titles:
                ext = PRESETS[self.cfg["preset"]]["ext"]
                if t["role"] == "episode":
                    ep_name = self.episode_map.get(ep_counter, "")
                    tag = f"S{season:02d}E{ep_counter:02d}"
                    if ep_name:
                        fname = f"{show} - {tag} - {sanitize_filename(ep_name)}.{ext}"
                        label = f"📺 {tag} — {ep_name}"
                    else:
                        fname = f"{show} - {tag}.{ext}"
                        label = f"📺 {tag}"
                    path = os.path.join(show, season_folder, fname)
                    names[t["index"]] = (path, label)
                    ep_counter += 1
                else:
                    raw = t.get("name","") or f"extra_{t['index']}"
                    clean = sanitize_filename(raw)
                    extra_f = guess_extra_folder(raw)
                    path = os.path.join(show, extra_f, f"{clean}.{ext}")
                    names[t["index"]] = (path, f"🎞  {extra_f}/{clean}")
        return names

    def _show_title_list(self, titles, names):
        """Populate the title list UI."""
        for w in self.titles_inner.winfo_children():
            w.destroy()
        self.title_check_vars = {}

        for t in titles:
            idx = t["index"]
            path, label = names.get(idx, ("","?"))
            f = tk.Frame(self.titles_inner, bg=P["card"], padx=8, pady=4)
            f.pack(fill="x", padx=4, pady=2)

            var = tk.BooleanVar(value=True)
            self.title_check_vars[idx] = var
            tk.Checkbutton(f, variable=var, bg=P["card"], selectcolor=P["card2"],
                           activebackground=P["card"]).pack(side="left")

            role_bg = P["accent"] if t["role"] in ("main","episode") else P["purple"]
            role_fg = "#0c0e14" if t["role"] in ("main","episode") else "#fff"
            role_text = t["role"].upper()
            rl = tk.Label(f, text=f" {role_text} ", bg=role_bg, fg=role_fg,
                          font=("Menlo",9,"bold"), padx=4)
            rl.pack(side="left", padx=(4,8))

            tk.Label(f, text=label, bg=P["card"], fg=P["text"],
                     font=("Helvetica Neue",11), anchor="w").pack(side="left", padx=(0,10))
            dur = fmt_duration(t["duration_sec"])
            sz_mb = t.get("size_bytes",0) / (1024*1024)
            info = f"{dur}  •  {sz_mb:.0f} MB" if sz_mb > 0 else dur
            tk.Label(f, text=info, bg=P["card"], fg=P["dim"],
                     font=("Menlo",10)).pack(side="right")

    # ── Rip & Encode ───────────────────────────────────────────────────
    def _start_rip(self):
        if not self.cfg["makemkv"]:
            messagebox.showerror("Missing", "makemkvcon not found.")
            return
        self._save(); self._set_busy(True)
        threading.Thread(target=self._rip_thread, daemon=True).start()

    def _rip_thread(self):
        try:
            self._do_rip()
        except Exception as e:
            self.root.after(0, self._log, f"Error: {e}", "err")
        finally:
            self.root.after(0, self._set_busy, False)

    def _do_rip(self):
        mkv = self.cfg["makemkv"]
        temp = self.cfg["temp"]

        # If no scan yet, do one now
        if not self.disc_titles:
            self._do_scan()
            if self.cancel_flag or not self.disc_titles: return

        # Get disc name from scan
        disc_name = "Unknown_Disc"
        if self.tmdb_info:
            if self.type_var.get() == "movie":
                disc_name = self.tmdb_info.get("title","Unknown")
            else:
                disc_name = self.tmdb_info.get("name","Unknown")
        disc_name_safe = sanitize_filename(disc_name).replace(" ","_")

        # Determine which titles are checked
        checked = set()
        for idx, var in self.title_check_vars.items():
            if var.get(): checked.add(idx)
        titles_to_rip = [t for t in self.disc_titles if t["index"] in checked]
        if not titles_to_rip:
            self.root.after(0, self._log, "No titles selected.", "warn"); return

        n = len(titles_to_rip)
        self.root.after(0, self._log,
            f"Ripping {n} title(s)…", "accent")

        disc_dir = os.path.join(temp, disc_name_safe)
        os.makedirs(disc_dir, exist_ok=True)

        # Rip each selected title individually (so we can track them)
        ripped = []  # list of (title_info, filepath)
        for i, t in enumerate(titles_to_rip):
            if self.cancel_flag: return
            tid = t["index"]
            self.root.after(0, self._set_phase,
                f"Ripping title {i+1}/{n} (#{tid})…")

            cmd = [mkv, "mkv", f"disc:0", str(tid), disc_dir,
                   f"--minlength={self.cfg['min_length']}"]
            self.root.after(0, self._log,
                f"$ makemkvcon mkv disc:0 {tid} → {disc_dir}", "dim")

            self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                          stderr=subprocess.STDOUT, text=True)
            for line in self.proc.stdout:
                if self.cancel_flag: self.proc.kill(); return
                line = line.strip()
                pm = re.search(r'PRGV:(\d+),(\d+),(\d+)', line)
                if pm:
                    cur, _, mx = int(pm.group(1)), int(pm.group(2)), int(pm.group(3))
                    if mx > 0:
                        file_pct = cur / mx * 100
                        overall = (i + file_pct/100) / n * 100
                        self.root.after(0, self._set_pct, overall)
                mm = re.search(r'MSG:\d+,\d+,\d+,"(.+?)"', line)
                if mm:
                    self.root.after(0, self._log, mm.group(1), "info")
            self.proc.wait()

            # Find the new .mkv file (MakeMKV names them title_XX.mkv)
            expected = os.path.join(disc_dir, f"title{tid:02d}.mkv")
            # Also check title_tX.mkv or titleXX.mkv patterns
            candidates = glob.glob(os.path.join(disc_dir, f"*t*{tid:02d}*.mkv"))
            candidates += glob.glob(os.path.join(disc_dir, f"*title*{tid}*.mkv"))
            # Also just get any new mkv
            all_mkvs = sorted(glob.glob(os.path.join(disc_dir, "*.mkv")),
                              key=os.path.getmtime)
            found = None
            if os.path.isfile(expected):
                found = expected
            elif candidates:
                found = candidates[-1]
            elif all_mkvs:
                # Take the most recent one
                found = all_mkvs[-1]

            if found:
                ripped.append((t, found))
                sz = os.path.getsize(found) / (1024*1024*1024)
                self.root.after(0, self._log,
                    f"✓ Title #{tid} ripped — {sz:.1f} GB", "ok")
            else:
                self.root.after(0, self._log,
                    f"Warning: could not find ripped file for title #{tid}", "warn")

        self.root.after(0, self._set_pct, 100)
        self.root.after(0, self._log,
            f"Rip complete: {len(ripped)} file(s)", "ok")

        # Eject
        if self.cfg["auto_eject"]:
            try:
                subprocess.run(["drutil","eject"], capture_output=True)
                self.root.after(0, self._log, "Disc ejected.", "info")
            except: pass

        if self.cancel_flag: return

        # Now encode with Plex names
        if ripped and self.cfg["handbrake"]:
            name_map = self._build_name_map(self.disc_titles,
                disc_name_safe.replace("_"," "))
            self._do_encode_plex(ripped, name_map)
        elif not self.cfg["handbrake"]:
            self.root.after(0, self._log,
                "HandBrakeCLI not set — skipping encode. Raw MKVs in temp folder.", "warn")

    # ── Encode with Plex naming ────────────────────────────────────────
    def _do_encode_plex(self, ripped, name_map):
        """ripped: list of (title_info, src_path)"""
        hb = self.cfg["handbrake"]
        preset = PRESETS.get(self.cfg["preset"],
                             PRESETS["Plex Optimal (H.265 1080p)"])
        out_base = self.cfg["output"]
        args = preset["args"]
        n = len(ripped)
        self.root.after(0, self._log,
            f"Encoding {n} file(s) → Plex-ready output", "accent")

        for i, (tinfo, src) in enumerate(ripped):
            if self.cancel_flag: return
            idx = tinfo["index"]
            rel_path, label = name_map.get(idx, (None, None))
            if not rel_path:
                # Fallback name
                rel_path = os.path.basename(src)
            dst = os.path.join(out_base, rel_path)
            dst_dir = os.path.dirname(dst)
            os.makedirs(dst_dir, exist_ok=True)

            self.root.after(0, self._set_phase,
                f"Encoding {i+1}/{n}: {label or os.path.basename(src)}")
            self.root.after(0, self._log,
                f"→ {rel_path}", "purple")

            if not args:
                # Passthrough copy
                shutil.copy2(src, dst)
                sz = os.path.getsize(dst)/(1024*1024)
                self.root.after(0, self._log, f"✓ Copied — {sz:.0f} MB", "ok")
                self.root.after(0, self._set_pct, (i+1)/n*100)
                continue

            cmd = [hb, "-i", src, "-o", dst] + args
            self.root.after(0, self._log,
                f"$ HandBrakeCLI -i …/{os.path.basename(src)} -o …/{os.path.basename(dst)}", "dim")

            self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                          stderr=subprocess.STDOUT, text=True)
            file_pct = 0
            for line in self.proc.stdout:
                if self.cancel_flag: self.proc.kill(); return
                line = line.strip()
                pm = re.search(r'(\d+\.\d+)\s*%', line)
                if pm:
                    file_pct = float(pm.group(1))
                    overall = (i + file_pct/100) / n * 100
                    self.root.after(0, self._set_pct, overall)
                em = re.search(r'ETA\s+(\d+h\d+m\d+s)', line)
                if em:
                    self.root.after(0, self.pct_var.set,
                        f"{int((i+file_pct/100)/n*100)}%  ETA {em.group(1)}")
            self.proc.wait()

            if self.proc.returncode == 0:
                sz = os.path.getsize(dst)/(1024*1024)
                self.root.after(0, self._log,
                    f"✓ {os.path.basename(dst)} — {sz:.0f} MB", "ok")
            else:
                self.root.after(0, self._log,
                    f"HandBrake error (code {self.proc.returncode})", "err")

        self.root.after(0, self._set_pct, 100)
        self.root.after(0, self._log,
            f"All done! {n} file(s) encoded to: {out_base}", "ok")

        # Cleanup raw
        if self.cfg["delete_raw"]:
            for _, src in ripped:
                try:
                    os.remove(src)
                    self.root.after(0, self._log,
                        f"Deleted raw: {os.path.basename(src)}", "dim")
                except: pass

    # ── Encode Existing ────────────────────────────────────────────────
    def _encode_existing(self):
        files = filedialog.askopenfilenames(
            title="Select MKV files", filetypes=[("MKV","*.mkv"),("All","*.*")],
            initialdir=self.cfg["temp"])
        if not files: return
        if not self.cfg["handbrake"]:
            messagebox.showerror("Missing", "HandBrakeCLI not found."); return
        self._save(); self._set_busy(True)
        threading.Thread(target=self._encode_existing_thread,
                         args=(list(files),), daemon=True).start()

    def _encode_existing_thread(self, files):
        try:
            hb = self.cfg["handbrake"]
            preset = PRESETS.get(self.cfg["preset"],
                                 PRESETS["Plex Optimal (H.265 1080p)"])
            out_base = self.cfg["output"]
            args = preset["args"]
            ext = preset["ext"]
            n = len(files)
            self.root.after(0, self._log,
                f"Encoding {n} existing file(s)…", "accent")
            for i, src in enumerate(files):
                if self.cancel_flag: return
                name = os.path.splitext(os.path.basename(src))[0]
                dst = os.path.join(out_base, f"{name}.{ext}")
                os.makedirs(out_base, exist_ok=True)
                self.root.after(0, self._set_phase, f"Encoding {i+1}/{n}: {name}")
                if not args:
                    shutil.copy2(src, dst)
                    self.root.after(0, self._set_pct, (i+1)/n*100)
                    continue
                cmd = [hb,"-i",src,"-o",dst] + args
                self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                              stderr=subprocess.STDOUT, text=True)
                file_pct = 0
                for line in self.proc.stdout:
                    if self.cancel_flag: self.proc.kill(); return
                    pm = re.search(r'(\d+\.\d+)\s*%', line.strip())
                    if pm:
                        file_pct = float(pm.group(1))
                        overall = (i + file_pct/100)/n*100
                        self.root.after(0, self._set_pct, overall)
                self.proc.wait()
                if self.proc.returncode == 0:
                    sz = os.path.getsize(dst)/(1024*1024)
                    self.root.after(0, self._log, f"✓ {name}.{ext} — {sz:.0f} MB", "ok")
                else:
                    self.root.after(0, self._log, f"Error encoding {name}", "err")
            self.root.after(0, self._log, "Batch encode complete!", "ok")
            if self.cfg["delete_raw"]:
                for f in files:
                    try: os.remove(f)
                    except: pass
        except Exception as e:
            self.root.after(0, self._log, f"Error: {e}", "err")
        finally:
            self.root.after(0, self._set_busy, False)

    # ── Run ────────────────────────────────────────────────────────────
    def run(self):
        self.root.mainloop()

if __name__ == "__main__":
    App().run()
'''

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# BUILD
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def build():
    if os.path.exists(APP_DIR):
        shutil.rmtree(APP_DIR)
    for d in (CONTENTS, MACOS, RESOURCES):
        os.makedirs(d, exist_ok=True)
    plist = f'''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>{APP_NAME}</string>
  <key>CFBundleDisplayName</key><string>{APP_NAME}</string>
  <key>CFBundleIdentifier</key><string>com.rip-forge.app</string>
  <key>CFBundleVersion</key><string>2.0.0</string>
  <key>CFBundleShortVersionString</key><string>2.0</string>
  <key>CFBundleExecutable</key><string>{APP_NAME}</string>
  <key>CFBundleIconFile</key><string>{APP_NAME}</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSMinimumSystemVersion</key><string>10.15</string>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>'''
    with open(os.path.join(CONTENTS, "Info.plist"), 'w') as f: f.write(plist)
    script_path = os.path.join(MACOS, APP_NAME)
    with open(script_path, 'w') as f: f.write(MAIN_SCRIPT)
    os.chmod(script_path, os.stat(script_path).st_mode | stat.S_IEXEC)
    create_icon()
    subprocess.run(["killall","Dock"], capture_output=True)
    print(f"""
  ✅  {APP_NAME} v2.0 built → ~/Desktop/{APP_NAME}.app

  Prerequisites:
    • MakeMKV        → makemkv.com  (provides makemkvcon CLI)
    • HandBrakeCLI   → handbrake.fr/downloads2.php
    • TMDb API key   → themoviedb.org → Settings → API (free)

  Plex output structure:
    Movies:  Movie Name (2024)/Movie Name (2024).mkv
             Movie Name (2024)/Behind The Scenes/making_of.mkv
    TV:      Show Name/Season 01/Show Name - S01E01 - Pilot.mkv
             Show Name/Featurettes/bonus_feature.mkv
""")

if __name__ == "__main__":
    build()

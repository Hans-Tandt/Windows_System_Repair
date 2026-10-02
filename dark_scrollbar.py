"""Dark-themed ttk scrollbar — standalone, drop-in, zero non-stdlib deps.

Two variants are registered:

  "Vertical.TScrollbar" / "Horizontal.TScrollbar"
      The classic look from System Repair Assistant: visible up/down (or
      left/right) arrow buttons, flat colours, amber highlight on
      hover/press. Use the plain ttk.Scrollbar default style name — nothing
      extra to pass in.

  "Dark.Vertical.TScrollbar" / "Dark.Horizontal.TScrollbar"
      An upgraded flat variant: the arrow buttons are removed entirely (a
      layout swap, not just hidden) for a cleaner, more modern look — a
      thin trough with a pill-shaped thumb that lights up on hover and
      brightens further while dragging. Pass style=DARK_VERTICAL /
      DARK_HORIZONTAL when constructing the ttk.Scrollbar.

Usage
-----
    import tkinter as tk
    from tkinter import ttk
    from dark_scrollbar import apply_dark_scrollbar_style, DARK_VERTICAL

    root = tk.Tk()
    apply_dark_scrollbar_style(root)   # call once, before building scrollbars

    frame = tk.Frame(root, bg="#12141a")
    text = tk.Text(frame, bg="#12141a", fg="#e8e9ec", relief="flat")
    scroll = ttk.Scrollbar(frame, style=DARK_VERTICAL, command=text.yview)
    text.configure(yscrollcommand=scroll.set)
    text.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")

Run this file directly for a side-by-side preview of both variants.
"""
import tkinter as tk
from tkinter import ttk

# ---- palette (override via apply_dark_scrollbar_style's kwargs) -----------
BG      = "#1b1d23"   # window/app background
FIELD   = "#12141a"   # scrollable-content background (e.g. a Text widget)
TROUGH  = "#31343f"   # classic-variant thumb / flat-variant resting thumb
ACCENT  = "#f0a020"   # hover/active highlight
ACCENT_DARK = "#1b1d23"   # arrow-glyph colour when the thumb is lit up (classic variant)
MUTED   = "#9aa0ab"   # resting arrow-glyph colour (classic variant)

CLASSIC_VERTICAL = "Vertical.TScrollbar"
CLASSIC_HORIZONTAL = "Horizontal.TScrollbar"
DARK_VERTICAL = "Dark.Vertical.TScrollbar"
DARK_HORIZONTAL = "Dark.Horizontal.TScrollbar"


def apply_dark_scrollbar_style(widget, *, bg=BG, field=FIELD, trough=TROUGH,
                               accent=ACCENT, accent_dark=ACCENT_DARK, muted=MUTED):
    """Register both scrollbar variants against `widget`'s ttk.Style.

    Call once per Tk root/Toplevel (styles are per-interpreter, so calling
    it again is harmless but redundant). `widget` just needs to be any
    widget belonging to the root you want styled — ttk.Style(widget) reads
    its interpreter, it doesn't restyle `widget` itself.
    """
    style = ttk.Style(widget)
    try:
        # ttk's other built-in themes ("winnative", "vista", "xpnative") draw
        # scrollbars natively and mostly ignore style.configure() — "clam" is
        # the one that actually honours these colours and the arrow-free
        # layout swap below.
        style.theme_use("clam")
    except tk.TclError:
        pass

    # ---- classic variant: same as System Repair Assistant ships today ----
    for orient in ("Vertical", "Horizontal"):
        name = f"{orient}.TScrollbar"
        style.configure(name,
                        troughcolor=field, background=trough,
                        bordercolor=field, arrowcolor=muted,
                        relief="flat", width=12, gripcount=0)
        style.map(name,
                  background=[("active", accent), ("pressed", accent)],
                  arrowcolor=[("active", accent_dark), ("pressed", accent_dark)])

    # ---- upgraded flat variant: no arrow buttons, pill thumb, two-tone ----
    # Layout swap: keep only the trough + thumb elements, drop the
    # uparrow/downarrow (or leftarrow/rightarrow) buttons entirely. This is
    # a genuine element removal, not a 0-width hack — the buttons simply
    # aren't in the widget's layout tree, so there's no dead click-zone left
    # behind.
    style.layout(DARK_VERTICAL, [
        ("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
            ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"}),
        ]}),
    ])
    style.layout(DARK_HORIZONTAL, [
        ("Horizontal.Scrollbar.trough", {"sticky": "we", "children": [
            ("Horizontal.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"}),
        ]}),
    ])
    for name in (DARK_VERTICAL, DARK_HORIZONTAL):
        style.configure(name,
                        troughcolor=bg, background=_lerp(trough, accent, 0.18),
                        bordercolor=bg, borderwidth=0,
                        relief="flat", width=8)
        # three-stage feedback: a subtly warm-tinted resting thumb (not flat
        # grey — a whisper of the accent colour) -> hover -> pressed/
        # dragging, instead of the classic variant's single on/off highlight
        style.map(name,
                  background=[("pressed", accent),
                              ("active", _lerp(trough, accent, 0.55))])

    return style


def _lerp(c_from, c_to, t):
    """Linear-interpolate two '#rrggbb' colours at t in [0, 1]."""
    def rgb(c):
        return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)
    r1, g1, b1 = rgb(c_from)
    r2, g2, b2 = rgb(c_to)
    r = round(r1 + (r2 - r1) * t)
    g = round(g1 + (g2 - g1) * t)
    b = round(b1 + (b2 - b1) * t)
    return f"#{r:02x}{g:02x}{b:02x}"


# ----------------------------------------------------------------------------
if __name__ == "__main__":
    root = tk.Tk()
    root.title("Dark scrollbar preview")
    root.geometry("520x640")
    root.minsize(360, 480)
    root.configure(bg=BG)
    apply_dark_scrollbar_style(root)

    tk.Label(root, text="Classic (arrows, amber highlight)", bg=BG, fg=MUTED,
             font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=12, pady=(12, 2))
    row1 = tk.Frame(root, bg=BG)
    row1.pack(fill="both", expand=True, padx=12, pady=(0, 10))
    # width=1: a Text widget's default request (~80 columns) can exceed a
    # small demo window, and since it's packed with fill="both"/expand=True
    # BEFORE the scrollbar, it would otherwise claim the whole cavity and
    # squeeze the scrollbar down to 0px. Passing an explicit small width
    # avoids that — irrelevant once expand="True" stretches it in a real,
    # normally-sized window.
    txt1 = tk.Text(row1, width=1, bg=FIELD, fg="#c9ccd4", relief="flat",
                   insertbackground="#e8e9ec", highlightthickness=1,
                   highlightbackground=TROUGH)
    sb1 = ttk.Scrollbar(row1, style=CLASSIC_VERTICAL, command=txt1.yview)
    txt1.configure(yscrollcommand=sb1.set)
    txt1.pack(side="left", fill="both", expand=True)
    sb1.pack(side="right", fill="y")

    tk.Label(root, text="Upgraded (no arrows, pill thumb, hover -> press)",
             bg=BG, fg=MUTED, font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=12)
    row2 = tk.Frame(root, bg=BG)
    row2.pack(fill="both", expand=True, padx=12, pady=(0, 12))
    txt2 = tk.Text(row2, width=1, bg=FIELD, fg="#c9ccd4", relief="flat",
                   insertbackground="#e8e9ec", highlightthickness=1,
                   highlightbackground=TROUGH)
    sb2 = ttk.Scrollbar(row2, style=DARK_VERTICAL, command=txt2.yview)
    txt2.configure(yscrollcommand=sb2.set)
    txt2.pack(side="left", fill="both", expand=True)
    sb2.pack(side="right", fill="y")

    sample = "\n".join(f"Line {i}" for i in range(1, 60))
    txt1.insert("1.0", sample)
    txt2.insert("1.0", sample)

    root.mainloop()

#!/usr/bin/env python3
"""
Live-Tank CT  -  Bill of Materials generator (Tkinter)

Calculation logic follows the "CT CALCULATION DESIGN" workbook
(sheets CORE WEIGHT and COIL DIME.) and the SWG copper table.

Run:  python3 ct_bom.py
"""
import csv
import math
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

# --------------------------------------------------------------------------
# Constants (all taken from the workbook unless marked ASSUMPTION)
# --------------------------------------------------------------------------
CORE_FACTOR_CRGO = 7.41      # CORE WEIGHT!G4  (density incl. stacking factor)
NANO_DIVISOR = 1.1           # CORE WEIGHT!H4  (Nano = CRGO / 1.1)
TAPE_RADIAL = 2.5            # COIL DIME.!E10  core taping, each side (mm)
WIRE_PITCH_GAP = 0.05        # COIL DIME.!E14  added to dia for turns per layer
LAYER_GAP = 0.15             # COIL DIME.!E15  added to dia for layer height
SEC_INSULATION = 25.0        # COIL DIME.!J33  insulation thickness (mm)
CORE_GAP = 0.5               # COIL DIME.!J31  gap added per core width (mm)
ID_FACTOR = 0.75             # COIL DIME.!L36  (ID - ins) * 75 / 100
DIAG_FACTOR = 0.92           # COIL DIME.!J45  final diagonal = 92 % of avg
STEEL_DENSITY = 7.85         # COIL DIME.!F58  g/cc
TANK_SHELL_T = 3.0           # COIL DIME.!F58  shell thickness (mm)
TANK_PLATE_T = 5.0           # COIL DIME.!F58  top/bottom plate thickness (mm)
TANK_PLATE_EXTRA = 85.0      # COIL DIME.!F58  plate dia = tank dia + 85
TANK_H_EXTRA = 20.0          # COIL DIME.!F58  shell length = H + 20
TANK_FITTINGS_KG = 4.0       # COIL DIME.!J58  hood / base / fittings
TANK_HEIGHT_EXTRA = 120.0    # COIL DIME.!J49  OD + 20 + 100
COPPER_DENSITY = 8.89        # g/cc  (from SWG table: 18.46 kg/km / 2.0773 mm2)

# ASSUMPTIONS - not in the workbook, adjust to your shop practice
TANK_DIA_CLEARANCE = 40.0    # tank dia = final diagonal + this, nearest 10 mm
TANK_ROUND = 10.0            # round tank dia / height to this step (mm)
PRIMARY_EXTRA_LEN = 100.0    # primary length per turn = tank height + this (mm)

# SWG, dia (mm), conductor weight (kg per 1000 m)  - from Copper_Table.pdf
SWG_TABLE = {
    11: (2.946, 60.598), 12: (2.642, 48.737), 13: (2.337, 38.134),
    14: (2.032, 28.830), 15: (1.829, 23.357), 16: (1.626, 18.460),
    17: (1.422, 14.119), 18: (1.219, 10.375), 19: (1.016, 7.207),
    20: (0.914, 5.833),  21: (0.813, 4.615),  22: (0.711, 3.530),
    23: (0.610, 2.598),  24: (0.559, 2.182),  25: (0.508, 1.802),
    26: (0.457, 1.458),  27: (0.417, 1.214),  28: (0.376, 0.987),
    29: (0.345, 0.831),  30: (0.315, 0.693),  31: (0.295, 0.608),
    32: (0.274, 0.524),  33: (0.254, 0.450),  34: (0.234, 0.382),
    35: (0.213, 0.317),  36: (0.193, 0.260),  37: (0.173, 0.209),
    38: (0.152, 0.161),  39: (0.132, 0.122),  40: (0.122, 0.104),
    41: (0.112, 0.088),  42: (0.102, 0.073),  43: (0.091, 0.058),
    44: (0.081, 0.046),  45: (0.071, 0.035),  46: (0.061, 0.026),
    47: (0.051, 0.018),  48: (0.041, 0.012),
}


# --------------------------------------------------------------------------
# Calculation (no GUI dependencies)
# --------------------------------------------------------------------------
def core_weight(width, idia, odia, grade="CRGO (M-4)"):
    """CORE WEIGHT!G4 : kg for one core. Dimensions in mm."""
    f = (idia + odia) * 0.157
    w = (odia - idia) * width * f * CORE_FACTOR_CRGO / 200000.0
    if grade.startswith("Nano"):
        w /= NANO_DIVISOR
    return w


def design_core(width, idia, odia, turns, swg, strands=1, grade="CRGO (M-4)"):
    """Winding build-up and weights for one core (COIL DIME. rows 9-28)."""
    d, kg_per_km = SWG_TABLE[swg]
    # after radial taping
    w1, id1, od1 = width + 2 * TAPE_RADIAL, idia - 2 * TAPE_RADIAL, odia + 2 * TAPE_RADIAL
    # layers = turns / (turns per layer);  height = layers * 2 * (d + 0.15)
    turns_per_layer = (id1 * math.pi) / ((d + WIRE_PITCH_GAP) * strands)
    layers = turns / turns_per_layer
    h = layers * 2 * (d + LAYER_GAP)
    h_r = math.ceil(h - 1e-9)                       # workbook "≈" (round up)
    w2, id2, od2 = w1 + h_r, id1 - h_r, od1 + h_r   # after winding
    # mean length of turn at mid-build
    mlt = 2 * w1 + (od1 - id1) + 2 * h              # mm
    cu_kg = turns * strands * (mlt / 1000.0) * kg_per_km / 1000.0
    return dict(
        core_kg=core_weight(width, idia, odia, grade), cu_kg=cu_kg,
        layers=layers, wind_h=h, mlt=mlt, wire_d=d,
        taped=(w1, id1, od1), wound=(w2, id2, od2))


def design_ct(cores, rates, primary_area=120.0, primary_turns=1,
              grade="CRGO (M-4)", insulation=SEC_INSULATION):
    """
    cores : list of dicts(width, id, od, turns, swg, strands)
    rates : dict(copper, core, steel)  - price per kg
    """
    res = [design_core(c["width"], c["id"], c["od"], c["turns"], c["swg"],
                       c.get("strands", 1), grade) for c in cores]

    # combined coil (COIL DIME. rows 31-36)
    w_sum = sum(r["wound"][0] + CORE_GAP for r in res)
    id_min = min(r["wound"][1] for r in res)
    od_max = max(r["wound"][2] for r in res)
    od_min = min(r["wound"][2] for r in res)
    final_w = w_sum + insulation
    final_id = (id_min - insulation) * ID_FACTOR
    final_od = od_max + insulation

    # diagonal (rows 39-45)
    diag = math.hypot((od_min + (od_max - od_min) / 2) + insulation,
                      w_sum + insulation)
    final_diag = diag * DIAG_FACTOR

    # tank (rows 47-49, 58)
    ceil_to = lambda v, s: math.ceil(v / s - 1e-9) * s
    tank_dia = round((final_diag + TANK_DIA_CLEARANCE) / TANK_ROUND) * TANK_ROUND
    tank_len = ceil_to(final_od + TANK_HEIGHT_EXTRA, TANK_ROUND)
    plates = ((tank_dia + TANK_PLATE_EXTRA) ** 2 * math.pi * TANK_PLATE_T
              * STEEL_DENSITY * 2 / 4000.0)
    shell = (tank_dia * (tank_len + TANK_H_EXTRA) * math.pi * TANK_SHELL_T
             * STEEL_DENSITY / 1000.0)
    tank_body = (plates + shell) / 1000.0
    tank_kg = tank_body + TANK_FITTINGS_KG

    # primary conductor (assumption: tank height + allowance, per turn)
    prim_len_m = primary_turns * (tank_len + PRIMARY_EXTRA_LEN) / 1000.0
    prim_kg = primary_area * prim_len_m * COPPER_DENSITY / 1000.0

    core_kg = sum(r["core_kg"] for r in res)
    cu_kg = sum(r["cu_kg"] for r in res)

    bom = [
        ("Core (%s)" % grade, core_kg, rates["core"]),
        ("Secondary copper winding", cu_kg, rates["copper"]),
        ("Primary conductor (%g sq mm x %g T)" % (primary_area, primary_turns),
         prim_kg, rates["copper"]),
        ("Tank (mild steel)", tank_kg, rates["steel"]),
    ]
    return dict(cores=res, core_kg=core_kg, cu_kg=cu_kg, prim_kg=prim_kg,
                prim_len_m=prim_len_m, tank_kg=tank_kg, tank_dia=tank_dia,
                tank_len=tank_len,
                final_dims=(final_w, final_id, final_od), diag=final_diag,
                bom=[(n, q, r, q * r) for n, q, r in bom])


# --------------------------------------------------------------------------
# GUI
# --------------------------------------------------------------------------
class App(tk.Tk):
    MAX_CORES = 4

    def __init__(self):
        super().__init__()
        self.title("CT Bill of Materials")
        self.geometry("900x720")
        self.minsize(820, 640)
        if self.tk.call("info", "patchlevel") < "8.6":
            messagebox.showwarning(
                "Old Tk", "Tk %s is too old and may show a blank window.\n"
                "Use Python from python.org or 'brew install python-tk'."
                % self.tk.call("info", "patchlevel"))
        self.last = None
        self._build()
        self._rebuild_core_rows()
        self.update_idletasks()

    # ---- layout ----------------------------------------------------------
    def _build(self):
        pad = dict(padx=6, pady=3)
        top = ttk.LabelFrame(self, text="Inputs")
        top.pack(fill="x", padx=10, pady=(10, 4))

        ttk.Label(top, text="Number of cores").grid(row=0, column=0, sticky="w", **pad)
        self.n_cores = tk.IntVar(value=1)
        sp = ttk.Spinbox(top, from_=1, to=self.MAX_CORES, width=5,
                         textvariable=self.n_cores, command=self._rebuild_core_rows)
        sp.grid(row=0, column=1, sticky="w", **pad)
        sp.bind("<Return>", lambda e: self._rebuild_core_rows())
        sp.bind("<FocusOut>", lambda e: self._rebuild_core_rows())

        ttk.Label(top, text="Core grade").grid(row=0, column=2, sticky="e", **pad)
        self.grade = tk.StringVar(value="CRGO (M-4)")
        ttk.Combobox(top, textvariable=self.grade, width=12, state="readonly",
                     values=["CRGO (M-4)", "Nano"]).grid(row=0, column=3, sticky="w", **pad)

        # per-core table
        self.core_frame = ttk.Frame(top)
        self.core_frame.grid(row=1, column=0, columnspan=8, sticky="w", padx=4, pady=4)

        # rates
        rf = ttk.Frame(top)
        rf.grid(row=2, column=0, columnspan=8, sticky="w", padx=4, pady=(6, 2))
        self.rate = {}
        for i, (key, label, default) in enumerate([
                ("copper", "Copper price (per kg)", "800"),
                ("core", "Core price (per kg)", "250"),
                ("steel", "Mild steel price (per kg)", "70")]):
            ttk.Label(rf, text=label).grid(row=0, column=2 * i, sticky="e", padx=(8, 3))
            v = tk.StringVar(value=default)
            ttk.Entry(rf, textvariable=v, width=9).grid(row=0, column=2 * i + 1)
            self.rate[key] = v

        # primary
        pf = ttk.Frame(top)
        pf.grid(row=3, column=0, columnspan=8, sticky="w", padx=4, pady=(4, 6))
        ttk.Label(pf, text="Primary conductor area (sq mm)").grid(row=0, column=0, padx=(8, 3))
        self.p_area = tk.StringVar(value="120")
        ttk.Entry(pf, textvariable=self.p_area, width=8).grid(row=0, column=1)
        ttk.Label(pf, text="Primary turns").grid(row=0, column=2, padx=(14, 3))
        self.p_turns = tk.StringVar(value="1")
        ttk.Entry(pf, textvariable=self.p_turns, width=6).grid(row=0, column=3)

        bf = ttk.Frame(self)
        bf.pack(fill="x", padx=10, pady=4)
        ttk.Button(bf, text="Generate BOM", command=self.generate).pack(side="left")
        ttk.Button(bf, text="Export CSV", command=self.export).pack(side="left", padx=6)
        self.status = ttk.Label(bf, text="", foreground="#b00020")
        self.status.pack(side="left", padx=12)

        # results
        out = ttk.LabelFrame(self, text="Results")
        out.pack(fill="both", expand=True, padx=10, pady=(4, 10))

        self.summary = tk.Text(out, height=11, state="disabled", relief="flat",
                               font=("Consolas", 10), background=self.cget("background"))
        self.summary.pack(fill="x", padx=6, pady=(6, 2))

        cols = ("item", "qty", "rate", "amount")
        self.tree = ttk.Treeview(out, columns=cols, show="headings", height=6)
        for c, t, w, a in [("item", "Item", 340, "w"), ("qty", "Weight (kg)", 110, "e"),
                           ("rate", "Rate / kg", 110, "e"), ("amount", "Amount", 130, "e")]:
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor=a)
        self.tree.pack(fill="both", expand=True, padx=6, pady=(2, 6))

    def _rebuild_core_rows(self):
        try:
            n = max(1, min(self.MAX_CORES, int(self.n_cores.get())))
        except (tk.TclError, ValueError):
            n = 1
        self.n_cores.set(n)
        old = getattr(self, "core_vars", [])
        for w in self.core_frame.winfo_children():
            w.destroy()
        heads = ["Core", "Width (mm)", "ID (mm)", "OD (mm)", "Turns",
                 "Cu gauge (SWG)", "Strands"]
        for j, h in enumerate(heads):
            ttk.Label(self.core_frame, text=h, font=("TkDefaultFont", 9, "bold")
                      ).grid(row=0, column=j, padx=4)
        defaults = ["90", "95", "171", "300", "16", "1"]
        self.core_vars = []
        for i in range(n):
            ttk.Label(self.core_frame, text="Core-%d" % (i + 1)).grid(row=i + 1, column=0, padx=4)
            vs = []
            for j in range(6):
                v = tk.StringVar(value=old[i][j].get() if i < len(old) else defaults[j])
                if j == 4:
                    w = ttk.Combobox(self.core_frame, textvariable=v, width=14,
                                     values=["%d  (%.3f mm)" % (k, SWG_TABLE[k][0])
                                             for k in SWG_TABLE])
                    if v.get().isdigit():
                        v.set("%s  (%.3f mm)" % (v.get(), SWG_TABLE[int(v.get())][0])
                              if int(v.get()) in SWG_TABLE else v.get())
                else:
                    w = ttk.Entry(self.core_frame, textvariable=v, width=10 if j < 4 else 8)
                w.grid(row=i + 1, column=j + 1, padx=4, pady=1)
                vs.append(v)
            self.core_vars.append(vs)

    # ---- actions ---------------------------------------------------------
    def _read(self):
        cores = []
        for i, vs in enumerate(self.core_vars, 1):
            try:
                swg = int(vs[4].get().split()[0])
                c = dict(width=float(vs[0].get()), id=float(vs[1].get()),
                         od=float(vs[2].get()), turns=float(vs[3].get()),
                         swg=swg, strands=int(vs[5].get()))
            except (ValueError, IndexError):
                raise ValueError("Core-%d: check that all fields are numbers" % i)
            if swg not in SWG_TABLE:
                raise ValueError("Core-%d: SWG must be 11-48" % i)
            if c["od"] <= c["id"]:
                raise ValueError("Core-%d: OD must be greater than ID" % i)
            if min(c["width"], c["turns"], c["strands"]) <= 0:
                raise ValueError("Core-%d: width, turns, strands must be > 0" % i)
            cores.append(c)
        try:
            rates = {k: float(v.get()) for k, v in self.rate.items()}
            pa, pt = float(self.p_area.get()), float(self.p_turns.get())
        except ValueError:
            raise ValueError("Check the price rates and primary fields")
        return cores, rates, pa, pt

    def generate(self):
        self.status.config(text="")
        try:
            cores, rates, pa, pt = self._read()
        except ValueError as e:
            self.status.config(text=str(e))
            return
        r = design_ct(cores, rates, pa, pt, self.grade.get())
        self.last = r

        L = []
        for i, c in enumerate(r["cores"], 1):
            w, i_, o = c["wound"]
            L.append("Core-%d  weight %.3f kg | copper %.3f kg | winding build %.2f mm "
                     "| after winding %g x %g x %g" % (i, c["core_kg"], c["cu_kg"],
                                                      c["wind_h"], w, i_, o))
        fw, fi, fo = r["final_dims"]
        L += ["",
              "Core weight (total)       : %.3f kg" % r["core_kg"],
              "Copper weight (secondary) : %.3f kg" % r["cu_kg"],
              "Final dimensions W x ID x OD : %.0f x %.0f x %.0f mm  (after insulation)" % (fw, fi, fo),
              "Tank diameter             : %.0f mm" % r["tank_dia"],
              "Tank length (inside ht)   : %.0f mm" % r["tank_len"],
              "Tank weight               : %.3f kg" % r["tank_kg"],
              "Primary conductor weight  : %.3f kg  (%.3f m)" % (r["prim_kg"], r["prim_len_m"])]
        self.summary.config(state="normal")
        self.summary.delete("1.0", "end")
        self.summary.insert("end", "\n".join(L))
        self.summary.config(state="disabled")

        self.tree.delete(*self.tree.get_children())
        total = 0.0
        for n, q, rt, a in r["bom"]:
            self.tree.insert("", "end", values=(n, "%.3f" % q, "%.2f" % rt, "%.2f" % a))
            total += a
        self.tree.insert("", "end", values=("TOTAL MATERIAL COST", "", "", "%.2f" % total))

    def export(self):
        if not self.last:
            messagebox.showinfo("Export", "Generate a BOM first.")
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv",
                                            filetypes=[("CSV", "*.csv")],
                                            initialfile="ct_bom.csv")
        if not path:
            return
        r = self.last
        with open(path, "w", newline="") as f:
            wr = csv.writer(f)
            wr.writerow(["Item", "Weight (kg)", "Rate / kg", "Amount"])
            for n, q, rt, a in r["bom"]:
                wr.writerow([n, "%.3f" % q, "%.2f" % rt, "%.2f" % a])
            wr.writerow(["TOTAL", "", "", "%.2f" % sum(b[3] for b in r["bom"])])
            wr.writerow([])
            wr.writerow(["Final dims W x ID x OD (mm)", "x".join("%.0f" % v for v in r["final_dims"])])
            wr.writerow(["Tank diameter (mm)", "%.0f" % r["tank_dia"]])
            wr.writerow(["Tank length (mm)", "%.0f" % r["tank_len"]])


if __name__ == "__main__":
    import sys
    print("Python", sys.version.split()[0], "| Tk", tk.TkVersion)
    App().mainloop()
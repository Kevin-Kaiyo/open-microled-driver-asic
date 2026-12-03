"""Read licensed frequency data and locate the first violating bit in frozen receiver waveforms."""
import csv
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/array8_microled"))
from analyze import raw_vectors, rx, score
from slow_array import PARENT
from bench import BUILD as PARENT_RAW
sys.path.insert(0, str(ROOT / "scripts/microled_dynamic_20261029"))
from extract import workbook

RAW = ROOT / "build/array8-active-optics"
EV = ROOT / "evidence/array8-active-optics"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def table_write(path, records):
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=tuple(records[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(records)


def frequency():
    archive = ROOT / "build/led-fit/lin2026-source-data.zip"
    source = archive.read_bytes()
    lock = json.loads((ROOT / "analog/models/measured-led/source-lock.json").read_text())
    assert digest(source) == lock["archive_sha256"]
    with zipfile.ZipFile(io.BytesIO(source)) as z:
        member = z.read("yellow20_s21_bandwidths.xlsx")
    sheets = workbook(member)
    freq_rows = sheets["Shifted_Curves"]
    f = np.array([float(r["A"]) / 1000 for r in freq_rows[1:]])  # MHz to GHz
    bias_cols = {round(float(v.rstrip("A")) * 1e6, 5): k for k, v in freq_rows[0].items() if k != "A"}
    assert len(f) == 2001 and np.isclose(f[0], .03) and np.isclose(f[-1], 3)
    result = []
    curves = []
    for current in (25, 50, 60, 80, 100):
        db = np.array([float(r[bias_cols[current]]) for r in freq_rows[1:]])
        row = next(r for r in sheets["Bandwidths"][1:] if np.isclose(float(r["A"])*1e6, current))
        values = []
        for boundary, col in ((-3, "C"), (-6, "D")):
            i = np.flatnonzero((db[:-1] > boundary) & (db[1:] <= boundary))[0]
            cross = f[i] + (f[i+1]-f[i])*(boundary-db[i])/(db[i+1]-db[i])
            assert abs(cross - float(row[col])/1000) < 1e-8
            values.append(cross)
        result.append(dict(bias_uA=current, J_A_cm2=current / 4, minus3_GHz=values[0], minus6_GHz=values[1],
                           norm_dB_at_0p925GHz=float(np.interp(.925, f, db)), norm_dB_at_1p85GHz=float(np.interp(1.85, f, db))))
        curves.append(db)
    prior = np.genfromtxt(ROOT/"evidence/microled-dynamic-20261029/yellow20-s21-selected.csv", delimiter=",", skip_header=1)
    assert np.max(np.abs(np.column_stack([f*1e9, *curves]) - prior)) < 1e-5
    table_write(RAW/"frequency.csv",result)
    return dict(source_sha256=digest(source), xlsx_sha256=digest(member), doi="10.5281/zenodo.20034288",
                rows=result, full_curves_verified=5, points_per_curve=len(f))


def upper_limit(t, direct, interference, bits, slots, phase, ui):
    """For each zero, constrain the sample amplitude and every linear segment of its timing guard.

    Added optical background is nonnegative. Ones can only improve, provided the baseline passes.
    Each ratio of affine functions is monotone inside a segment, so endpoints suffice.
    """
    if np.min(interference) < -1e-6:
        raise ValueError("The additive optical input must be nonnegative")
    winner = (np.inf, None, None, None)
    for bit in slots[bits[slots] == 0]:
        sample = (bit+phase)*ui
        a, b = sample-.37*ui, sample+.37*ui
        lo, hi = t.searchsorted([a,b])
        times = np.r_[a, t[lo:hi], b, sample]
        y = np.r_[np.interp(a,t,direct), direct[lo:hi], np.interp([b,sample],t,direct)]
        z = np.r_[np.interp(a,t,interference), interference[lo:hi], np.interp([b,sample],t,interference)]
        limit = np.full(times.size,62.5)
        limit[-1] -= 7.5
        bound = np.divide(limit-y,z,out=np.full_like(z,np.inf),where=z>1e-12)
        at = bound.argmin()
        if bound[at] < winner[0]:
            winner = (float(bound[at]),int(bit),"amplitude" if at==len(y)-1 else "timing",float((times[at]-sample)/ui))
    k, bit, cause, offset = winner
    assert k > 0
    for scale, expected in [(0.999, True),(1.001,False)]:
        v = score(t,direct+k*scale*interference,bits,slots,phase,ui)
        assert v["pass_screen"] == expected,(v,k,bit,cause)
    return dict(k=k,power_dB=float(10*np.log10(k)),limiting_bit=bit,constraint=cause,offset_UI=offset)


def edges(i, j):
    return sorted((abs(i//8-j//8),abs(i%8-j%8)))


def array_limits():
    folder = PARENT_RAW / "array-1.6G-n64-independent"
    cols,m = raw_vectors(folder)
    prior=json.loads((ROOT/'evidence/array8-microled/summary.json').read_text())
    phase=prior['rate_training_phases_UI']['1.6']
    ui,t=m['UI_s'],cols["time"]
    direct=[rx(t,cols[f"i(v.x{i}.vsense)"]) for i in range(64)]
    rows=[]
    for i,original in enumerate(direct):
        bits=np.array(m['codewords'][str(i)])
        slots=np.arange(32,120)
        assert score(t,original,bits,slots,phase,ui)['pass_screen']
        orth=sum(direct[j] for j in range(64) if edges(i,j)==[0,1])
        diagonal=sum(direct[j] for j in range(64) if edges(i,j)==[1,1])
        for factor in (0,.25):
            bound=upper_limit(t,original,orth+factor*diagonal,bits,slots,phase,ui)
            rows.append(dict(lane=i,row=i//8,col=i%8,diagonal_to_orth=factor,**bound))
    table_write(RAW/"all-lane-limits.csv",rows)
    return dict(wave_sha256=m["waveform_sha256"],rows=rows)


def slow():
    folder=PARENT_RAW/"slow-fault-1.6G-n64"
    c,m=raw_vectors(folder)
    ui=m["UI_s"]
    cut=4736*ui
    phase=json.loads((ROOT/'evidence/array8-microled/slow-hot-array.json').read_text())['frozen_phase_UI']
    bits=np.array(json.loads((PARENT/"stimulus.json").read_text())["bits"])
    sel=np.arange(576,4672)
    y=rx(c['time'],c["i(vsense)"])
    use=(c['time']>cut)&(c['time']<2*cut)
    t=np.r_[0,c['time'][use]-cut,cut]
    y=np.r_[np.interp(cut,c['time'],y),y[use],np.interp(2*cut,c['time'],y)]
    assert score(t,y,bits,sel,phase,ui)['pass_screen']
    rows=[dict(diagonal_to_orth=factor,**upper_limit(t,y,(4+4*factor)*y,bits,sel,phase,ui)) for factor in (0,.25)]
    return dict(wave_sha256=m['waveform_sha256'],rows=rows)


if __name__=="__main__":
    for p in (EV, RAW):
        p.mkdir(exist_ok=True, parents=True)
    result=dict(frequency=frequency(), typical=array_limits(), slow=slow())
    (EV/"limits.json").write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+"\n")
    print(result['frequency']['rows'])
    for factor in (0,.25):
        print(min((r for r in result['typical']['rows'] if r['diagonal_to_orth']==factor),key=lambda r:r['k']))
    print(result['slow'])

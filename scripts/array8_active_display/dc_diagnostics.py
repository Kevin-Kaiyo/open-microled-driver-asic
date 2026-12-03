"""Archive the DC solver counterexamples and independent settled full-array readback."""
import json

import numpy as np

from run import ROOT, WORK, EV, sha, save


def inspect(folder):
    manifest = json.loads((folder / 'manifest.json').read_text())
    trace = folder / 'trace.txt.gz'
    assert sha(trace) == manifest['wave_sha256']
    assert sha(folder / 'ngspice.log') == manifest['log_sha256']
    assert sha(folder / 'bench.spice') == manifest['input_sha256']
    data = np.loadtxt(trace, ndmin=2)
    return data, dict(path=str(folder.relative_to(ROOT)), trace_sha256=sha(trace),
                      monitor_initial_uA=data[0, 67] * 1e6,
                      monitor_end_uA=data[-1, 67] * 1e6)


def main():
    diagnostics = {}
    for key, candidate, settled in (
        ('cap_off', 'diagnostic-cap-transient-op-50ua/off', 'cap/off'),
        ('r3_full', 'r3/full', 'r3-settle-check/full'),
    ):
        op, first = inspect(WORK / candidate)
        tran, last = inspect(WORK / settled)
        assert len(op) == 1 and len(tran) > 100
        assert .99e-4 < tran[-1, 0] < 1.01e-4
        assert abs(op[-1, 67] - tran[-1, 67]) * 1e6 > 25
        assert abs(tran[-1, 67] * 1e6 - 100) < 2
        tail = tran[tran[:, 0] > 80e-6]
        last['last_20us_pixel_drift_uA'] = float(np.max(np.ptp(tail[:, 1:65], axis=0)) * 1e6)
        last['last_20us_monitor_drift_uA'] = float(np.ptp(tail[:, 67]) * 1e6)
        assert last['last_20us_pixel_drift_uA'] < .01
        diagnostics[key] = dict(single_op=first, constant_code_100us=last)

    # A second DC homotopy configuration reached the same physical full/row/off levels
    # as the sustained-pattern transient. Hash the raw results for independent comparison.
    grid = json.loads((EV / 'r3-steady.json').read_text())
    for pattern in ('full', 'row3', 'off'):
        folder = WORK / 'diagnostic-r3-dc-relax' / pattern
        point = np.loadtxt(folder / 'run.tmp')
        row = np.array(grid['cases'][pattern]['current_uA'])
        delta = float(np.max(np.abs(point[1:65] * 1e6 - row)))
        assert delta < .03, (pattern, delta)
        diagnostics['r3_relaxed_op_' + pattern] = dict(relative_tolerance=1e-4,
            path=str(folder.relative_to(ROOT)), maximum_pixel_delta_from_steady_uA=delta,
            monitor_uA=point[67] * 1e6, deck_sha256=sha(folder/'bench.spice'), trace_sha256=sha(folder/'run.tmp'))
    save(EV / 'dc-diagnostics.json', diagnostics)


if __name__ == '__main__':
    main()

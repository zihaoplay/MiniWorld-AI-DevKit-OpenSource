"""Fit per-model ADS translation from comparable game captures."""

import argparse
import json
import math
from pathlib import Path


def vector(values, count, label):
    if not isinstance(values, (list, tuple)) or len(values) != count:
        raise ValueError(f"{label} requires {count} numbers.")
    if not all(type(value) in (int, float) and math.isfinite(value) for value in values):
        raise ValueError(f"{label} requires finite numbers.")
    return tuple(float(value) for value in values)


def pixel(values, size, label):
    point = vector(values, 2, label)
    if not all(0 <= value < limit for value, limit in zip(point, size)):
        raise ValueError(f"{label} is outside the viewport.")
    return point


def subtract(a, b):
    return tuple(first - second for first, second in zip(a, b))


def accumulate(origin, deltas, weights):
    return tuple(value + sum(delta[i] * weight for delta, weight in zip(deltas, weights))
                 for i, value in enumerate(origin))


def solve_columns(columns, target, label):
    if len(columns) == 1:
        component = columns[0][0]
        if abs(component) < 1e-9:
            raise ValueError(f"{label} has no measurable response.")
        return (target[0] / component,)
    (ax, ay), (bx, by) = columns
    determinant = ax * by - ay * bx
    scale = math.hypot(ax, ay) * math.hypot(bx, by)
    if scale < 1e-12 or abs(determinant) <= scale * 1e-6:
        raise ValueError(f"{label} requires two independent changes.")
    x, y = target
    return ((x * by - y * bx) / determinant, (ax * y - ay * x) / determinant)


def viewport(doc):
    size = vector(doc["viewport_px"], 2, "viewport_px")
    if not all(dimension.is_integer() and dimension >= 2 for dimension in size):
        raise ValueError("viewport_px requires integer width and height.")
    return size


def fit(doc, axes):
    size = viewport(doc)
    target = pixel(doc["target_px"], size, "target_px")
    samples = doc["samples"]
    selected = tuple("xy".index(axis) for axis in axes)
    if len(samples) != 1 + len(selected):
        raise ValueError("Provide one baseline and one probe per selected axis.")
    offsets, fronts, rears = [], [], []
    for sample in samples:
        if "viewport_px" in sample and viewport(sample) != size:
            raise ValueError("All captures must have the same viewport.")
        offsets.append(vector(sample["offset"], 3, "offset"))
        fronts.append(pixel(sample["front_px"], size, "front_px"))
        if "rear_px" in sample:
            rears.append(pixel(sample["rear_px"], size, "rear_px"))
    if rears and len(rears) != len(samples):
        raise ValueError("Provide the rear marker for every capture or for none.")

    offsets_delta = [subtract(probe, offsets[0]) for probe in offsets[1:]]
    front_delta = [subtract(probe, fronts[0]) for probe in fronts[1:]]
    for delta in offsets_delta:
        if any(abs(delta[i]) > 1e-9 for i in range(3) if i not in selected):
            raise ValueError("A probe changed a locked axis.")
    input_columns = [tuple(delta[i] for i in selected) for delta in offsets_delta]
    solve_columns(input_columns, (1.0, 0.0)[:len(selected)], "Offset probes")
    screen_columns = [tuple(delta[i] for i in selected) for delta in front_delta]
    error = subtract(target, fronts[0])
    weights = solve_columns(screen_columns, tuple(error[i] for i in selected), "Screen response")
    predicted_front = accumulate(fronts[0], front_delta, weights)
    report = {
        "axes": axes,
        "offset": accumulate(offsets[0], offsets_delta, weights),
        "predicted_front_px": predicted_front,
        "predicted_front_error_px": subtract(predicted_front, target),
        "probe_offset_delta": offsets_delta,
        "probe_front_delta_px": front_delta,
        "outside_probe_region": any(weight < -1e-9 for weight in weights) or sum(weights) > 1 + 1e-9,
        "client_test": "pending",
    }
    if rears:
        rear_delta = [subtract(probe, rears[0]) for probe in rears[1:]]
        predicted_rear = accumulate(rears[0], rear_delta, weights)
        report["predicted_rear_px"] = predicted_rear
        report["predicted_rear_error_px"] = subtract(predicted_rear, target)
    return report


def verify(doc, tolerance_px):
    size = viewport(doc)
    target = pixel(doc["target_px"], size, "target_px")
    if not math.isfinite(tolerance_px) or tolerance_px <= 0:
        raise ValueError("Tolerance must be a positive number of pixels.")
    errors = {"front": subtract(pixel(doc["front_px"], size, "front_px"), target)}
    if "rear_px" in doc:
        errors["rear"] = subtract(pixel(doc["rear_px"], size, "rear_px"), target)
    aligned = all(math.hypot(*error) <= tolerance_px for error in errors.values())
    return {
        "measured_error_px": errors,
        "tolerance_px": tolerance_px,
        "capture_aligned": aligned,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_subparsers(dest="mode", required=True)
    solve = mode.add_parser("fit", help="Estimate an offset from comparable ADS captures")
    solve.add_argument("file", type=Path)
    solve.add_argument("--axes", choices=("x", "y", "xy"), required=True)
    test = mode.add_parser("verify", help="Check the measured markers in one final capture")
    test.add_argument("file", type=Path)
    test.add_argument("--tolerance-px", type=float, required=True)
    args = parser.parse_args()
    try:
        doc = json.loads(args.file.read_text(encoding="utf-8"))
        if args.mode == "fit":
            report = fit(doc, args.axes)
        else:
            report = verify(doc, args.tolerance_px)
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2, allow_nan=False))
    return 2 if report.get("capture_aligned") is False else 0


if __name__ == "__main__":
    raise SystemExit(main())

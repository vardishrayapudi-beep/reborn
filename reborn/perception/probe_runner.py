"""Local UIA diagnostics; exported JSON omits text and identifiers by default."""
from datetime import datetime, timezone
from pathlib import Path
from time import sleep
import json
import math
from .uia_tree import Snapshot, TreeReader, WalkLimits, walk


class ProbeError(Exception):
    pass


def run_probe(reader: TreeReader, title: str, expect: list[str], limits: WalkLimits,
              *, warmup=True, warmup_seconds=2.0, pick=1, environment="n/a"):
    if not title.strip() or pick < 1 or not math.isfinite(warmup_seconds) or warmup_seconds < 0:
        raise ProbeError("Invalid title, pick, or warmup duration")
    try:
        matches = [w for w in reader.list_windows() if title.casefold() in w.title.casefold()]
        if pick > len(matches):
            raise ProbeError(f"No matching window at index {pick}; found {len(matches)}")
        window = matches[pick - 1]
        cold = walk(reader, window, limits)
        if warmup:
            sleep(warmup_seconds)
            final = walk(reader, window, limits)
        else:
            final = cold
    except ProbeError:
        raise
    except Exception as exc:
        raise ProbeError(f"UIA read failed ({type(exc).__name__})") from exc
    phrases = [p for p in expect if p.strip()]
    text = "\n".join(e.name + "\n" + e.value for _, e in final.elements if e.offscreen is not True).casefold()
    found = [p.casefold() in text for p in phrases]
    verdict = ("GOOD" if all(found) else "PARTIAL" if any(found) else "POOR") if phrases else "UNASSESSED"
    if verdict == "GOOD" and (final.truncated or final.errors):
        verdict = "PARTIAL"
    report = dict(window=window.title, environment=environment, verdict=verdict,
                  expected=phrases, found=found, elements=len(final.elements), errors=final.errors,
                  truncated=final.truncated, seconds=round(final.seconds, 3), cold_elements=len(cold.elements),
                  positioned=sum(bool(e.bounds and e.bounds[2] > e.bounds[0] and e.bounds[3] > e.bounds[1]) and e.offscreen is not True for _, e in final.elements))
    return report, final


def default_output_path(directory: Path, title: str) -> Path:
    # Do not embed private titles in filenames, or accept path components from UI text.
    return directory / ("uia-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f") + ".json")


def to_json(report: dict, final: Snapshot, include_text=False) -> str:
    safe_report = dict(report)
    if not include_text:
        safe_report.pop("window", None)
        safe_report.pop("expected", None)
    rows = []
    for depth, e in final.elements:
        row = dict(depth=depth, control_type=e.control_type, bounds=e.bounds, enabled=e.enabled,
                   offscreen=e.offscreen, password=e.password, name_length=len(e.name), value_length=len(e.value))
        if include_text:
            row.update(name=e.name, value=e.value, automation_id=e.automation_id)
        rows.append(row)
    return json.dumps(dict(report=safe_report, elements=rows), ensure_ascii=False, indent=2)


def format_report(report: dict, path: Path) -> str:
    lines = [f"Window: {report['window']!r}", f"Verdict: {report['verdict']}",
             f"Elements: {report['elements']} (cold: {report['cold_elements']}); positioned: {report['positioned']}",
             f"Errors: {report['errors']}; truncated: {report['truncated']}; seconds: {report['seconds']}"]
    lines.extend(f"{'FOUND' if ok else 'MISSING'}: {phrase!r}" for phrase, ok in zip(report['expected'], report['found']))
    lines.append(f"JSON: {path}")
    return "\n".join(lines)

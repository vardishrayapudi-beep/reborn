"""Local UIA diagnostics; exported JSON omits text and identifiers by default."""
from datetime import datetime, timezone
from pathlib import Path
from time import sleep
import json
import math
from .uia_tree import Snapshot, TreeReader, WalkLimits, walk
from .probe_analysis import diagnostics, find_expected, summarize


class ProbeError(Exception):
    pass


def run_probe(reader: TreeReader, title: str, expect: list[str], limits: WalkLimits,
              *, warmup=True, warmup_seconds=2.0, pick=1, environment="n/a",
              process=None, handle=None):
    if not (title.strip() or process or handle is not None) or pick < 1 or not math.isfinite(warmup_seconds) or warmup_seconds < 0:
        raise ProbeError("Invalid title, pick, or warmup duration")
    try:
        matches = [w for w in reader.list_windows()
                   if (not title or title.casefold() in w.title.casefold())
                   and (not process or w.process_name.casefold() == process.casefold())
                   and (handle is None or w.handle == handle)]
        if pick > len(matches):
            raise ProbeError(f"No matching window at index {pick}; found {len(matches)}. Run the windows command to list titles, processes and handles.")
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
    found = find_expected(final, phrases)
    summary = summarize(final)
    verdict = ("GOOD" if all(found) else "PARTIAL" if any(found) else "POOR") if phrases else "UNASSESSED"
    if verdict == "GOOD" and (final.truncated or final.errors):
        verdict = "PARTIAL"
    report = dict(window=window.title, environment=environment, verdict=verdict,
                  expected=phrases, found=found, elements=len(final.elements), errors=final.errors,
                  truncated=final.truncated, seconds=round(final.seconds, 3), cold_elements=len(cold.elements),
                  positioned=sum(bool(e.bounds and e.bounds[2] > e.bounds[0] and e.bounds[3] > e.bounds[1]) and e.offscreen is not True for _, e in final.elements))
    report.update(summary=summary, cold_summary=summarize(cold),
                  notes=diagnostics(window.class_name, summary, len(cold.elements), len(final.elements)),
                  error_samples=list(dict.fromkeys(cold.error_samples + final.error_samples)))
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
    for i, (depth, e) in enumerate(final.elements):
        row = dict(index=i, parent=final.parents[i] if i < len(final.parents) else -1, depth=depth, control_type=e.control_type, bounds=e.bounds, enabled=e.enabled,
                   offscreen=e.offscreen, password=e.password, name_length=len(e.name), value_length=len(e.value))
        if include_text:
            row.update(name=e.name, value=e.value, automation_id=e.automation_id)
        rows.append(row)
    return json.dumps(dict(report=safe_report, elements=rows), ensure_ascii=False, indent=2)


def format_report(report: dict, path: Path) -> str:
    lines = [f"Window: {report['window']!r}", f"Verdict: {report['verdict']}",
             f"Elements: {report['elements']} (cold: {report['cold_elements']}); positioned: {report['positioned']}",
             f"Errors: {report['errors']}; truncated: {report['truncated']}; seconds: {report['seconds']}"]
    summary = report["summary"]
    lines.append(f"Scope: {summary['scope']}; documents: {summary['document_count']}; named: {summary['named_ratio']:.0%}")
    lines.append(f"Interactive controls: {summary['interactive_total']}; enabled with on-screen bounds: {summary['interactive_positioned']}")
    lines.append("Types: " + ", ".join(f"{k}={v}" for k, v in summary["by_type"].items()))
    lines.extend("Note: " + n for n in report["notes"])
    lines.extend("Guarded error: " + n for n in report["error_samples"])
    lines.extend(f"{'FOUND' if ok else 'MISSING'}: {phrase!r}" for phrase, ok in zip(report['expected'], report['found']))
    lines.append(f"JSON: {path}")
    return "\n".join(lines)

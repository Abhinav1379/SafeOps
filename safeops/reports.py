"""Local TXT/CSV/JSON report rendering; export still goes through confirmation."""
import csv
from dataclasses import asdict, is_dataclass
import io
import json
from pathlib import Path

from safeops.common import json_default, json_text, utc_now
from safeops.safety import OperationPlan, PlannedAction, SafetyError


def normalize(data):
    return json.loads(json_text(data))


def flatten(data, prefix=""):
    if isinstance(data, dict):
        for key, value in data.items():
            yield from flatten(value, f"{prefix}.{key}" if prefix else str(key))
    elif isinstance(data, list):
        if not data:
            yield prefix, "[]"
        for index, value in enumerate(data):
            yield from flatten(value, f"{prefix}[{index}]")
    else:
        yield prefix, "Unavailable" if data is None else str(data)


def csv_safe(value):
    # Prevent exported filenames/paths from becoming spreadsheet formulas.
    text = str(value)
    if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n")):
        return "'" + text
    return text


def render_report(kind, data, format="JSON") -> bytes:
    format = format.upper()
    envelope = {"application": "SafeOps", "report": kind, "generated_at": utc_now(),
                "read_only_by_default": True, "data": normalize(data)}
    if format == "JSON":
        return (json_text(envelope) + "\n").encode("utf-8")
    if format == "TXT":
        text = "SafeOps | " + kind + "\nGenerated: " + envelope["generated_at"] + "\n\n"
        text += "\n".join(f"{key}: {value}" for key, value in flatten(envelope["data"]))
        return (text + "\n").encode("utf-8")
    if format == "CSV":
        stream = io.StringIO(newline="")
        writer = csv.writer(stream)
        writer.writerow(["report", "generated_at", "field", "value"])
        for key, value in flatten(envelope["data"]):
            writer.writerow([csv_safe(kind), envelope["generated_at"], csv_safe(key), csv_safe(value)])
        return stream.getvalue().encode("utf-8-sig")
    raise ValueError("Choose TXT, CSV or JSON.")


def plan_export(destination, payload, validator):
    destination = validator.destination(Path(destination))
    plan = OperationPlan("Export local report", (PlannedAction("export", destination=str(destination), payload=payload),),
                         str(destination.parent), warnings=("The report can contain local paths, process names and IP addresses. Review before sharing.",
                                                            "Existing reports are never overwritten; select a new filename."))
    validator.validate(plan)
    return plan

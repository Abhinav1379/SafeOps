"""Analyze first. Planning never creates directories or moves files."""
from dataclasses import dataclass
from pathlib import Path

from safeops.safety import OperationPlan, PlannedAction, SafetyError, SafetyValidator, plan_move_action


CATEGORIES = {
    "Documents": {".pdf", ".doc", ".docx", ".txt", ".rtf", ".odt", ".md", ".csv", ".xls", ".xlsx", ".ppt", ".pptx"},
    "Images": {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".svg", ".heic"},
    "Video": {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v"},
    "Audio": {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg"},
    "Archives": {".zip", ".7z", ".rar", ".tar", ".gz", ".bz2"},
}


@dataclass
class OrganizationAnalysis:
    plan: OperationPlan
    skipped: list[dict]


def plan_organization(source, *, mode="category", rules=None, validator=None, cancel=None):
    validator = validator or SafetyValidator()
    root = validator.path(Path(source), must_exist=True, directory=True)
    if mode not in {"category", "extension", "rules"}:
        raise SafetyError("Choose category, extension or custom rules.")
    rules = rules or {}
    if mode == "rules" and not isinstance(rules, dict):
        raise SafetyError("Rules must be a JSON object mapping extensions to folder names.")
    clean_rules = {}
    for extension, folder in rules.items():
        if not isinstance(extension, str) or not extension.startswith(".") or not isinstance(folder, str):
            raise SafetyError("Each rule must map an extension such as .pdf to a folder name.")
        if not folder or len(Path(folder).parts) != 1 or "/" in folder or "\\" in folder:
            raise SafetyError("Rule destinations must be single folder names inside the source.")
        validator.path(root / folder, directory=True)
        clean_rules[extension.lower()] = folder
    actions, skipped, destinations = [], [], set()
    for file in sorted(root.iterdir(), key=lambda path: path.name.casefold()):
        if cancel and cancel.is_set():
            raise SafetyError("Analysis cancelled. No changes were made.")
        if file.is_dir() and not file.is_symlink():
            continue
        try:
            path, info = validator.file(file)
            extension = path.suffix.lower()
            if mode == "extension":
                folder = extension[1:].upper() if extension else "No extension"
            elif mode == "rules":
                folder = clean_rules.get(extension)
                if folder is None:
                    skipped.append({"path": str(file), "reason": "No matching custom rule"})
                    continue
            else:
                folder = next((name for name, extensions in CATEGORIES.items() if extension in extensions), "Other")
            destination = validator.destination(root / folder / file.name)
            validator.path(destination.parent, directory=True)
            key = str(destination).casefold()
            if key in destinations:
                raise SafetyError("Case-insensitive destination collision.")
            destinations.add(key)
            actions.append(plan_move_action(path, destination, info))
        except (OSError, SafetyError) as exc:
            skipped.append({"path": str(file), "reason": str(exc)})
    warnings = ("Only ordinary files directly inside the selected folder are organized.",
                "Existing files are never overwritten. Application and executable files are protected.")
    return OrganizationAnalysis(OperationPlan("Organize selected files", tuple(actions), str(root), warnings=warnings), skipped)


def plan_duplicate_moves(paths, root, destination_folder, validator=None):
    """User chooses every file; no preferred copy is selected by the app."""
    validator = validator or SafetyValidator()
    root = validator.path(root, must_exist=True, directory=True)
    destination_folder = validator.path(destination_folder, directory=True)
    if not destination_folder.is_relative_to(root) or destination_folder == root:
        raise SafetyError("The review folder must be inside the scanned folder.")
    actions = []
    for path in paths:
        source, info = validator.file(path)
        if not source.is_relative_to(root) or source.is_relative_to(destination_folder):
            raise SafetyError("Selected duplicate is outside the scan or already in the review folder.")
        # Preserve relative paths, avoiding collisions between equal basenames.
        target = validator.destination(destination_folder / source.relative_to(root))
        actions.append(plan_move_action(source, target, info))
    plan = OperationPlan("Move selected duplicates to a review folder", tuple(actions), str(root),
                         warnings=("No files are deleted. Choose which copies to retain yourself.",))
    if actions:
        validator.validate(plan)
    return plan

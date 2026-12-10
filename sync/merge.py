"""Conservative three-way merge of Taskfern backup-format records."""

KEY_FIELDS = {
    "taskLists": ("id",), "tasks": ("id",), "subtasks": ("id",), "reminders": ("id",),
    "occurrenceLog": ("id",), "shoppingLists": ("id",), "shoppingItems": ("id",),
    "itemMemory": ("nameKey",), "routines": ("id",), "routineSteps": ("id",),
    "routineChecks": ("stepId", "date"), "templates": ("id",), "focusSessions": ("id",),
    "universityLessons": ("id",),
}
REFERENCES = {
    "tasks": (("listId", "taskLists"), ("sourceTaskId", "tasks")),
    "subtasks": (("taskId", "tasks"),),
    "reminders": (("taskId", "tasks"),),
    "occurrenceLog": (("taskId", "tasks"),),
    "shoppingItems": (("listId", "shoppingLists"),),
    "routineSteps": (("routineId", "routines"),),
    "routineChecks": (("routineId", "routines"), ("stepId", "routineSteps")),
    "focusSessions": (("taskId", "tasks"),),
}
MISSING = object()


class MergeConflict(ValueError):
    pass


def choose(base, local, remote):
    if local == remote or remote == base:
        return local
    if local == base:
        return remote
    raise MergeConflict()


def merge_row(base, local, remote):
    try:
        return choose(base, local, remote)
    except MergeConflict:
        if not all(isinstance(row, dict) for row in (base, local, remote)):
            raise
        if any(row.get("deletedAt") != base.get("deletedAt") for row in (local, remote)):
            raise
    merged = {}
    for field in dict.fromkeys((*base, *local, *remote)):
        values = tuple(row.get(field, MISSING) for row in (base, local, remote))
        if field == "updatedAt" and all(type(value) is int for value in values):
            value = max(values)
        else:
            value = choose(*values)
        if value is not MISSING:
            merged[field] = value
    return merged


def index(rows, fields):
    if rows is None or rows is MISSING:
        return {}
    if not isinstance(rows, list):
        raise MergeConflict()
    result = {}
    for row in rows:
        if not isinstance(row, dict):
            raise MergeConflict()
        key = tuple(row.get(field) for field in fields)
        if any(type(value) not in (int, str) for value in key) or key in result:
            raise MergeConflict()
        result[key] = row
    return result


def merge_snapshots(base, local, remote):
    result = {}
    for collection in dict.fromkeys((*base, *remote, *local)):
        versions = tuple(document.get(collection, MISSING) for document in (base, local, remote))
        if collection not in KEY_FIELDS:
            value = choose(*versions)
        else:
            try:
                value = choose(*versions)
            except MergeConflict:
                old, ours, theirs = (index(rows, KEY_FIELDS[collection]) for rows in versions)
                value = []
                for key in dict.fromkeys((*old, *theirs, *ours)):
                    row = merge_row(*(rows.get(key, MISSING) for rows in (old, ours, theirs)))
                    if row is not MISSING:
                        value.append(row)
        if value is not MISSING:
            result[collection] = value
    validate_references(result)
    return result


def validate_references(snapshot):
    for collection, references in REFERENCES.items():
        rows = index(snapshot.get(collection), KEY_FIELDS[collection])
        for field, parent in references:
            target = index(snapshot.get(parent), KEY_FIELDS[parent])
            if any(row.get(field) is not None and (row[field],) not in target
                   for row in rows.values()):
                raise MergeConflict()

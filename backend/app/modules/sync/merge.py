def merge_append_only(revisions: list[dict]) -> list[dict]:
    return list(revisions)


def merge_union_checked(revisions: list[dict]) -> dict:
    merged = {}
    for rev in revisions:
        for key, value in rev.items():
            if key == "checked":
                merged["checked"] = merged.get("checked", False) or bool(value)
            else:
                merged[key] = value
    return merged


def merge_lww(revisions: list[dict], timestamp_field: str = "updated_at") -> dict:
    merged = {}
    for rev in sorted(revisions, key=lambda r: r.get(timestamp_field, "")):
        merged.update(rev)
    return merged


MERGE_STRATEGIES = {
    "append_only": merge_append_only,
    "union_checked": merge_union_checked,
    "lww": merge_lww,
}

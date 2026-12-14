from app.modules.sync.merge import merge_append_only, merge_lww, merge_union_checked


def test_append_only_keeps_all():
    revs = [{"_id": "a", "amount": 10}, {"_id": "a", "amount": 20}]
    assert merge_append_only(revs) == revs


def test_union_checked():
    revs = [{"checked": False, "name": "Zahnbürste"}, {"checked": True, "name": "Zahnbürste"}]
    merged = merge_union_checked(revs)
    assert merged["checked"] is True
    assert merged["name"] == "Zahnbürste"


def test_lww():
    revs = [
        {"title": "alt", "updated_at": "2024-01-01T10:00:00"},
        {"title": "neu", "updated_at": "2024-01-02T10:00:00"},
    ]
    merged = merge_lww(revs)
    assert merged["title"] == "neu"

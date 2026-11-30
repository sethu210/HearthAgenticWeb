from datetime import date

import pytest

from hearth.schema import empty_doc
from hearth.store import Store

TODAY = date(2026, 11, 26)          # a Thursday


def family(**sections):
    """An empty household with 2 adults and 2 children, plus any sections given."""
    doc = empty_doc()
    doc["members"] = [
        {"id": "m1", "firstName": "Maya", "role": "child", "birthYear": 2019},
        {"id": "m2", "firstName": "Leo", "role": "child", "birthYear": 2022},
        {"id": "m3", "firstName": "Sam", "role": "adult", "birthYear": 1988},
        {"id": "m4", "firstName": "Alex", "role": "adult", "birthYear": 1989},
    ]
    doc.update(sections)
    return doc


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "test.db")

"""The golden questions are trustworthy: reference SQL agrees with pandas; presets agree too."""

import pandas as pd
import pytest

from analyst.nlq import load_presets
from analyst.store import DataStore
from golden_questions import UNANSWERABLE, load, matches

NAMES = ["retail_sales.csv", "saas_subscriptions.csv"]


@pytest.fixture(scope="module")
def frames(retail: tuple, saas: tuple) -> dict[str, pd.DataFrame]:
    return {"retail_sales.csv": retail[0], "saas_subscriptions.csv": saas[0]}


@pytest.mark.parametrize("name", NAMES)
def test_reference_sql_matches_pandas(name: str, frames: dict) -> None:
    df, questions = frames[name], load(name)
    assert len(questions) >= 15
    store = DataStore(df)
    for g in questions:
        expected = g.expected(df)
        if g.sql is None:
            assert expected == UNANSWERABLE
            continue
        assert matches(store.run_sql(g.sql), expected), g.question


@pytest.mark.parametrize("name", NAMES)
def test_presets_are_golden_questions(name: str, frames: dict) -> None:
    golden = {g.question: g for g in load(name)}
    store = DataStore(frames[name])
    for preset in load_presets()[name]:
        g = golden[preset["question"]]
        assert matches(store.run_sql(preset["sql"]), g.expected(frames[name]))


def test_matcher_rejects_wrong_answers() -> None:
    result = pd.DataFrame({"region": ["North", "South"], "total": [10.0, 5.0]})
    assert matches(result, "North") and not matches(result, "South")
    assert matches(result, 5.0) and not matches(result, 6.0)
    assert matches(result, {"North": 10.0, "South": 5.0})
    assert not matches(result, {"North": 10.0, "South": 6.0})
    assert matches(result, ["North", "South"]) and not matches(result, ["South", "North"])
    assert matches(pd.DataFrame({"rate": [0.25]}), 25.0)  # fraction vs percent
    assert matches(pd.DataFrame({"m": [pd.Timestamp("2025-05-01")]}), pd.Timestamp("2025-05-01"))
    assert matches(pd.DataFrame({"y": [2025], "m": [5]}), pd.Timestamp("2025-05-01"))
    assert not matches(None, 1.0)

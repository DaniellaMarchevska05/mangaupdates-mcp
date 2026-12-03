from evaluation.run import match_rank, summarize
from mangaupdates_mcp.models import Series
from tests.fixtures import SERIES


def test_evaluation_does_not_count_wrong_type_or_partial_titles():
    case = {"expected_titles": ["海辺の約束"], "type": "Manga"}
    wrong_type = Series(**{**SERIES, "type": "Novel"})
    partial = Series(**{**SERIES, "title": "海辺の約束 sequel"})
    right = Series(**SERIES)
    assert match_rank(case, [wrong_type, partial]) is None
    assert match_rank(case, [wrong_type, partial, right]) == 3


def test_metrics_include_errors_and_misses_in_denominator():
    result = summarize([{"rank": 1}, {"rank": 2}, {"rank": None}, {"error": "offline"}])
    assert result["top1_accuracy"] == 0.25
    assert result["sample_coverage_at_25"] == 0.5
    assert result["mean_reciprocal_rank"] == 0.375
    assert result["errors"] == 1

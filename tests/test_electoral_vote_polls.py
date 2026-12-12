import pytest

from scripts.extract_electoral_vote_polls import parse


def fixture():
    return b"""<h4><a href="/evp2024/Items/Oct03-10.html">Today's Presidential Polls</a></h4>
<table><tr><td>State</td><td>Kamala Harris</td><td>Donald Trump</td><td>Start</td><td>End</td><td>Pollster</td></tr>
<tr><td>Arizona</td><td>50%</td><td>48%</td><td>Sep 19</td><td>Sep 25</td><td>Example Pollster</td></tr></table>
<h4>Today's Senate Polls</h4><table><tr><td>not presidential</td></tr></table>"""


def test_only_presidential_section_and_report_date_are_used():
    polls, status = parse(fixture(), "2024-10-03")
    assert status == "parsed"
    assert len(polls) == 1
    assert polls[0]["end_date"] == "2024-09-25"
    assert polls[0]["report_date"] == "2024-10-03"
    assert polls[0]["sample_size"] is None


def test_wrong_report_link_or_candidate_is_rejected():
    with pytest.raises(ValueError, match="linkage"):
        parse(fixture(), "2024-10-04")
    with pytest.raises(ValueError, match="candidate"):
        parse(fixture().replace(b"Kamala Harris", b"Joe Biden"), "2024-10-03")


def test_fieldwork_after_observable_report_is_rejected():
    with pytest.raises(ValueError, match="Future"):
        parse(fixture().replace(b"Sep 25", b"Oct 04"), "2024-10-03")


def test_unrelated_footer_table_is_not_a_second_poll_table():
    body = fixture().split(b"<h4>Today's Senate Polls")[0]
    body += b"<table><tr><td>Search this site</td></tr></table>"
    assert len(parse(body, "2024-10-03")[0]) == 1

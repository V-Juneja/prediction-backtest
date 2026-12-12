from scripts.extract_nba_brackets import extract


def test_only_first_round_seeds_not_later_winners_are_extracted():
    text = """Finals
(1) Cleveland vs. (2) Denver
First round
Eastern Conference
(1) Cleveland vs. (8) Miami
(2) Boston vs. (7) Orlando
(3) New York vs. (6) Detroit
(4) Indiana vs. (5) Milwaukee
Western Conference
(1) Oklahoma City vs. (8) Memphis
(2) Houston vs. (7) Golden State
(3) Los Angeles Lakers vs. (6) Minnesota
(4) Denver vs. (5) LA Clippers
"""
    seeds = extract(text)
    assert seeds["East"]["1"] == "CLE"
    assert seeds["West"]["4"] == "DEN"
    assert extract(text.replace("Cleveland vs. (2) Denver", "Miami vs. (2) Houston")) == seeds

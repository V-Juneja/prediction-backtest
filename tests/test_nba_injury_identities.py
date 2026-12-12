import pytest

from scripts.nba_injury_player_inputs import name_key


@pytest.mark.parametrize("printed,box", [("Doncic,Luka", "Luka Dončić"), ("O'Neale,Royce", "Royce O'Neale"), ("PorterJr.,Michael", "Michael Porter Jr."), ("JonesGarcia,David", "David Jones Garcia")])
def test_official_surname_first_names_match_prior_box_identity(printed, box):
    assert name_key(printed, surname_first=True) == name_key(box)

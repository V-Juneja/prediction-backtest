import json

import pandas as pd
import pytest

from pp.demo import run


def test_demo_reproduces_predictions_and_does_not_open_project_holdout(tmp_path):
    a = run(tmp_path / 'a', contracts=120, n_boot=19)
    b = run(tmp_path / 'b', contracts=120, n_boot=19)
    assert a == b
    assert a['data_kind'] == 'SYNTHETIC_ENGINEERING_DEMO'
    assert a['common_test_rows'] > 0
    assert len(a['metrics']) == 3
    predictions = pd.read_csv(tmp_path / 'a/predictions.csv')
    assert not predictions.duplicated(['contract_id', 'snapshot_ts', 'horizon_h']).any()
    for column in ['market', 'base_rate', 'logistic_recalibration']:
        assert predictions[column].between(0, 1).all()
    assert not list(tmp_path.rglob('HOLDOUT_USED.json'))
    assert json.loads((tmp_path / 'a/metrics.json').read_text()) == a
    assert (tmp_path / 'a/calibration.png').stat().st_size > 1000


def test_demo_rejects_insufficient_sample(tmp_path):
    with pytest.raises(ValueError):
        run(tmp_path, contracts=1)

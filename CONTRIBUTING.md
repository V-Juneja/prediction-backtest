# Contributing

Install with `python -m pip install -e '.[dev]'`. Run `python -m pytest -q` from the repository root. Tests should use offline fixtures or temporary directories; network tests must carry the `network` marker. Keep labels out of current model inputs and include an availability-time check for any new feature.

The default demo is `python -m pp.demo`. Research collectors and historical replay scripts are separate, opt-in workflows requiring local data. Do not add credentials, raw exchange exports or generated run copies to git.

For a new strategy, document the ex-ante input set, exact payoff semantics, entry/exit rules, fees, dependence structure and execution assumptions before inspecting its evaluation outcomes. Preserve negative results and never describe assumed fills as verified trades.

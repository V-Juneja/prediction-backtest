"""Build a 100-item evidence ledger, without converting missing tests into wins."""

import ast
import csv
import json
from pathlib import Path

OUT = Path("reports/kalshi/evidence_suite_v1")


def main():
    tree = ast.parse(Path("scripts/kalshi_strategy_tournament.py").read_text())
    expr = next(
        n.value
        for n in tree.body
        if isinstance(n, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "names" for t in n.targets)
    )
    names = ast.literal_eval(expr.func.value).split("|")
    manifest = json.loads((OUT / "manifest.json").read_text())
    results = json.loads((OUT / "results.json").read_text())
    tests = {
        1: "yes_no_complement",
        2: "complete_yes",
        3: "complete_no",
        4: "nested_cpi",
        7: "complete_yes",
        8: "nested_cpi",
        14: "exclusive_pair",
        15: "constraint_solver",
        24: "spread_reversion",
    }
    assert names[61] == "Rest travel" and names[62] == "Sports weather"
    requirements = {}
    for ids, text in [
        (range(1, 16), "Verified payoff relations, synchronized multi-leg quotes, depth and fees"),
        (
            range(16, 26),
            "Historical book messages, queue positions, order size and latency; rewards if applicable",
        ),
        (
            range(26, 41),
            "Exact station observations, issued forecast vintages, uncertainty calibration and settlement rules",
        ),
        (
            range(41, 56),
            "First-release economic vintages, timestamped consensus/component forecasts and exact release definitions",
        ),
        (
            range(56, 71),
            "Timestamped historical sportsbook odds, no-vig benchmark, official lineups/injuries and sport rules",
        ),
        (
            range(71, 81),
            "Timestamped polls/results/fundamentals, correlated scenario model and settlement definitions",
        ),
        (
            range(81, 91),
            "Point-in-time company/regulatory/announcement data and an independently calibrated event model",
        ),
        (
            range(91, 98),
            "Timestamped quotes, resolved-prior training data and relevant news/linked-market inputs",
        ),
        (
            range(98, 101),
            "Validated base predictions and executable price history; portfolio overlays are not standalone alpha",
        ),
    ]:
        for i in ids:
            requirements[i] = text
    specifics = {
        5: "Equivalent event at multiple deadlines; verified implication and common quotes",
        6: "Range and threshold contracts with algebraically identical outcomes and common quotes",
        9: "Second venue archive, identical resolution semantics, synchronized executable quotes and fees",
        10: "Duplicate payoff definitions and contemporaneous purchase prices",
        11: "Winner and qualification contracts with verified implication",
        12: "Majority and control definitions with verified implication",
        13: "Union-event and constituent contracts with proven coverage",
        16: "Order-level resting limit fills and queue model",
        17: "Inside-spread queue/fill replay",
        18: "Historical depth at every price level",
        19: "Market impact and replenishment during sliced orders",
        20: "Order-book message replay, queue, adverse selection and inventory model",
        21: "Same market-making inputs plus inventory-dependent quotes",
        22: "Scheduled news calendar and resting-order cancellation latency",
        23: "Verified public release timestamps and subsecond/second book replay",
        25: "Historical reward eligibility, rules, rewards and adverse selection",
        95: "Verified public news timestamps aligned to subsequent prices",
        96: "Independent fair-value model and verified information-change labels; price reversal alone is insufficient",
        97: "Aligned linked-market time series and realistic feed/execution delays",
    }
    requirements.update(specifics)
    ledger = []
    for i, name in enumerate(names, 1):
        status = "not_testable_with_current_inputs"
        count = 0
        artifact = ""
        verdict = "No performance conclusion"
        if i in tests:
            count = manifest["structural_checks"].get(tests[i], 0)
            status = "diagnostic_screen_on_available_subset"
            artifact = "manifest.json; results.json"
            verdict = (
                "No qualifying cost-buffered bundle"
                if i in (1, 2, 3, 4, 7, 8, 14, 15)
                else "Spread-reversion proxy loses; absence of news not verified"
            )
        if i in (91, 92, 93):
            status = "exploratory_price_or_calibration_screen"
            artifact = "results.json; trades.json"
            verdict = {
                91: "Cell calibration loses; global calibration may produce zero trades",
                92: "Buying longshots loses; opposite-side favorite variants are diagnostics, not a validated adaptive bias strategy",
                93: "Some weather favorites positive only under optimistic cost assumptions; no validated edge",
            }[i]
        if i == 8:
            artifact += "; ../mve_quote_audit.json"
            verdict += "; additional 20 AND-combo parents have zero eligible minute-close quotes; trade prints are not executable asks"
        if i == 10:
            status = "exact_definition_scan_and_common_quote_diagnostic"
            artifact = "../duplicate_payoff_scan_v1/manifest.json; ../duplicate_payoff_replay_v1/results.json; ../duplicate_minute_audit.json"
            verdict = "1247 candidate groups; 18 resolved active pairs, 20 matched hours; tiny gaps fail 1-cent-per-leg buffer and single-unit fee audit"
        if i == 5:
            status = "exact_template_payoff_diagnostic"
            artifact = "../deadline_replay_v1/manifest.json; relations.json; results.json"
            verdict = "17 admitted Fed contracts, 36 logical relations, 2623 pair-hour checks; no under-one bundle before fees"
        if i == 97:
            status = "online_lead_lag_proxy_with_delayed_entry"
            artifact = "../lead_lag_replay_v1/manifest.json; results.json; unpriced_entries.json"
            verdict = "105 priced signals lose in available samples; 23 entries have missing exit data, so profitability remains unverified"
        if i in (26, 36, 37):
            status = "forecast_ensemble_update_or_disagreement_proxy"
            artifact = "../weather_variant_replay_v1/results.json; paired_controls.json; capacity_sensitivity.json"
            verdict = {
                26: "Two-model ensemble loses in later sample; probability calibration not validated",
                36: "Frozen replication: 22 bets +$68.08, +$24.08 at 2-cent stress; 12h entry loses, paired score intervals cross zero; original later sample positive",
                37: "Disagreement-conditioned variance does not establish a profitable later-period improvement",
            }[i]
        if i in (28, 29, 38, 39, 40):
            status = "intraday_observation_or_climatology_proxy"
            artifact = "../intraday_weather_v2/results.json; source_alignment.json; ../intraday_weather_initial_selected/results.json"
            verdict = {
                28: "Noon high-temperature ridge versions lose in later sample",
                29: "Frozen low-nowcast replication: 21 bets +$68.21, +$26.21 at 2-cent stress; original earlier sample lost; timing/fill validation incomplete",
                38: "Historical-normal blend tested using prior forecast errors; no consistent edge established",
                39: "Wind-conditioned observation gaps tested with earlier same-regime targets; small dependent samples, no validated advantage",
                40: "Frozen low-gap replication: 25 bets +$53.25, only +$3.25 at 2-cent stress; earlier losses and source discrepancies prevent validation",
            }[i]
        if i in (27, 30, 31):
            status = "walk_forward_forecast_replay_or_boundary_control"
            artifact = "../weather_model_replay_v1/results.json; predictions.json; manifest.json"
            verdict = "Station-error, bracket and rounding model family loses on later dates; single-model proxy, not ensemble validation"
        if i == 42:
            status = "exploratory_calendar_and_rounding_replay"
            artifact = (
                "../cpi_rounding_replay_v2/results.json; ../cpi_rounding_replay_v1/results.json"
            )
            verdict = "Trailing-release rounding model: 12 later monthly bets, all variants lose; v1 had no usable predictions"
        if i == 62:
            status = "walk_forward_forecast_replay"
            artifact = "../nba_model_replay_v1/results.json; predictions.json; manifest.json"
            verdict = "Rest/travel: +38.60% on 19 later 2026 bets, but -15.35% earlier. 2025 replication: +2.06% on 36 bets, -3.40% with 2-cent stress; underperforms Elo control"
        if i == 59:
            status = "pregame_injury_proxy_not_status_change_strategy"
            artifact = "../nba_model_replay_v1/results.json; manifest.json"
            verdict = "Timestamp mask enforced; later playoff sample has no injury input, so later PnL cannot validate original strategy"
        if i == 11:
            status = "conditional_title_implication_screen_with_exception_rejection"
            count = 29005
            artifact = "../winner_qualification_v1/REPORT.md; price_verification.json; relations.json"
            verdict = "60 NBA pairs, 29005 common-hour checks; no bundle below the conditional $1 payout after fees. Current title re-entry exceptions invalidate an unconditional guarantee; strict policy has zero entries"
        if i == 12:
            artifact = "../implication_catalog_v1/majority_control_exclusions.json"
            verdict = "Four queried control namespaces returned no resolved legs; 46 seat contracts contain cohort-dependent early-settlement amendments. Versioned rules and eligibility cashflows required; no performance conclusion"
        if i == 6:
            status = "boundary_certified_range_payoff_and_minute_quote_screen"
            artifact = "../range_replication_v2/REPORT.md; certificate_verification.json; quote_checks.json"
            count = 380
            verdict = "80 payoff certificates, 380 common minute checks; two tiny bulk-fee gaps but none with one-cent-per-leg buffer or single-unit fees. Unsafe range-YES direction rejected without cent-rounding assumption"
        if i == 32:
            status = "single_model_pop_rain_occurrence_proxy"
            artifact = "../rain_occurrence_v1/REPORT.md; results.json; scores.json"
            verdict = "Single-MOS calibrated rain proxy loses $154.74 on 28 earlier bets and $22.47 on 10 later bets; both controls lose and market Brier is better. True ensemble and exact daily-window alignment remain unsupported"
        if i == 48:
            status = "first_release_claims_calendar_proxy"
            artifact = "../claims_calendar_v1/REPORT.md; metrics.json; scores.json; vintage_verification.json"
            verdict = "Calendar model: 12 later bets, 3 wins, +$58.73 (+$34.73 with 2-cent stress), but 10 earlier bets lose $268.36 with no wins; autoregressive control has better later Brier. Calendar value unproven"
        if i == 54:
            status = "holiday_avoidance_overlay_not_book_alpha"
            artifact = "../holiday_filter_v1/REPORT.md; results.json; excluded_signals.json"
            verdict = "Six signals excluded across fixed cohorts; weather worsens, unemployment later improves on only two removed losses, CPI remains negative. No consistent holiday advantage"
        if i == 44:
            status = "settled_label_unemployment_baseline"
            artifact = "../unemployment_v1/REPORT.md; results.json; metrics.json"
            verdict = "Last-settled-rate model: 8 later bets, 5 wins, +$88.24 (+$72.24 at 2-cent stress); 10 earlier bets also positive. Small sample, retrospective metadata and fallback risks; no macro nowcast claim"
        if i == 45:
            status = "archived_gdpnow_quarter_end_proxy"
            artifact = "../gdpnow_v1/REPORT.md; metrics.json; INPUT_AUDIT.md"
            verdict = "GDPNow: 7 earlier bets +$97.66; 4 later bets, 3 wins, +$199.23 (+$191.23 at 2-cent stress). Last-advance control also earns $185.43 later. Only 15 quarterly events; no independent replication or executable size proof"
        if i == 46:
            status = "dated_lagged_ppi_proxy_one_priced_event"
            artifact = "../ppi_model_v2/REPORT.md; metrics.json; forecast_verification.json"
            verdict = "438 dated index snapshots and 80 BLS headline supplements support a causal lagged-input model; three admitted events, only one priced event. Both fitted models abstain on insufficient edge; last-change control loses $49.75 on one trade. No model profit-per-trade estimate; contemporaneous commodity inputs and broad quote coverage unproven"
        if i == 49:
            status = "dated_index_cpi_base_effects_nowcast_proxy"
            artifact = "../cpi_base_effects_v1/REPORT.md; metrics.json; forecast_verification.json"
            verdict = "Seasonal/momentum index bridge: 25 earlier trades lose $131.60; 10 later trades lose $95.40 (-$9.54 per trade, -$115.40 at 2-cent stress). Both controls also lose later. Dated snapshots and first-release labels audited; no consensus or component-nowcast claim"
        if i == 69:
            status = "reconstructed_nba_remaining_games_proxy"
            artifact = "../nba_series_v1/REPORT.md; metrics.json; INPUT_AUDIT.md"
            verdict = "Updated Elo: 13 earlier trades +$441.78; 17 later trades across eight series +$279.84 (+$246.04 at 2-cent stress). Fair-game control earns more later; Elo later Brier slightly worse than market. Reused histories, assumed receipt timing, no validated model alpha"
        if i == 13:
            status = "disjoint_series_score_union_conditional_diagnostic"
            artifact = "../series_union_v1/REPORT.md; certificate.json; verification.json"
            verdict = "24 disjoint exact-score/winner unions, 862 common-hour direction checks; one conditional 5-leg trade +$2.23, -$0.27 at 2-cent stress. Strict policy abstains because truncated/fractional payouts break universal equivalence. General overlapping OR untested"
        if i == 65:
            status = "reconstructed_nba_championship_path_proxy"
            artifact = "../championship_progression_v1/REPORT.md; metrics.json; forecast_verification.json"
            verdict = "Updated Elo: 6 earlier trades +$164.46, 12 later trades +$100.80 (+$75.85 at 2-cent stress). Fair-game control earns $195.72 later; each period has only one correlated title outcome. Reused histories and assumed publication timing; no validated model alpha"
        if i == 33:
            status = "not_testable_with_current_inputs"
            artifact = "../rain_amount_v1/REPORT.md; input_audit.json; forecast_scores.json; verification.json"
            verdict = "106 daily amount brackets across 89 dates requested; no eligible exact 07:00 entry quote. Forecast-only QPF proxy scores 83 dates but is worse than PoP-only control. No supported trading PnL; full issued distribution and eligible quote inputs remain missing"
        if i in (71, 73):
            status = "not_testable_with_current_inputs"
            artifact = "../presidential_inputs_v1/REPORT.md; poll_input_audit.json"
            verdict = "24 contracts across ten events audited; preserved 2024 averages end September 12, before all queried market openings. Rating inputs lack 2024 toplines and publication vintages; survey inventory lacks vote shares. Zero date-overlap contracts; another verified publisher/archive is still needed, not a global absence claim"
        if i == 71:
            status = "dated_state_poll_proxy_single_election"
            artifact = "../poll_aggregation_v1/REPORT.md; metrics.json; forecast_verification.json"
            verdict = "Two corrected-model state trades, both profitable, +$79.22 total / $39.61 per trade (+$73.11 total at 2-cent stress); uncorrected control +$66.01 on three trades. One correlated 2024 election, no independent trading holdout; equal sample weights, assumed publication lag and candle fills. Not an established expected profit"
        if i == 73:
            status = "archived_ingestion_proxy_joint_popular_vote_model"
            artifact = "../joint_poll_v1/REPORT.md; metrics.json; verification.json"
            verdict = "Three correlated-election trades profit $113.15 / $37.72 per order (+$107.02 total with 2-cent stress and four resized orders); diagonal-error control +$75.05. 97 exact-rule contracts, 28 joint forecasts, source/PSD/workbook/raw-price/cash checks pass. Post-election ingestion proxy and one election do not establish expected live profit or original-vintage validity"
        if i == 72:
            status = "national_polls_fundamentals_subset_single_election"
            artifact = "../poll_fundamentals_v1/REPORT.md; metrics.json; verification.json"
            verdict = "Fixed quarter-fundamentals blend loses $70.50 on one order (-$72.50 at 2-cent stress); matched national polls-only control profits $66.47 on one order (+$64.47 stressed). Six earlier elections calibrate errors, two pre-election captures establish conservative economic-forecast availability. One reused election, poll ingestion proxies and candle fills do not establish expected live profit; economic blend not promoted."
        if i == 64:
            status = "nba_pre_round_tournament_subset"
            artifact = "../tournament_rounds_v1/REPORT.md; metrics.json; forecast_verification.json"
            verdict = "Five pre-round decisions across two reused NBA seasons, three overlap/delay exclusions, 32 title quote windows. Updated Elo earns $77.04 on two earlier orders but loses $6.40 on one later order (-$8.40 stressed). Frozen Elo and fair-game controls reverse across seasons. No stable model edge, broader tournament replication or executable capacity established."
        if i == 63:
            status = "chicago_airport_weather_game_winner_subset"
            artifact = "../mlb_weather_v1/REPORT.md; metrics.json; model_verification.json; source_verification.json"
            verdict = "482 older Chicago games fit fixed models; 150 exact original-start 2026 home contracts and all entry windows qualified. Weather earns $147.43 on 65 orders ($2.27/order), versus weather-free control $413.31 on 40 ($10.33/order). Weather loses earlier and earns $312.70 later, only $5.25 above control; later two-cent stress favors control. Airport forecast proxy, assumed delivery/result delays and retrospective unambiguous-game selection limit generalization. Weather overlay not promoted."
        if i == 55:
            status = "first_report_combined_payroll_revision_subset"
            artifact = "../payroll_revisions_v1/REPORT.md; metrics.json; forecast_verification.json"
            verdict = "Three report targets, fifteen exact combined-revision contracts, 144 PAYEMS vintages and 273 calibrated forecasts. Only one report has eligible entry quotes: ridge and both controls choose the same losing order, -$13.80 (-$15.80 stressed). Two quote-missing reports leave no later trading observation. Six any-update contracts excluded. No evidence to promote revision prediction."
        if i == 58:
            status = "official_nba_availability_downgrade_subset"
            artifact = "../nba_injury_v1/REPORT.md; metrics.json; source_verification.json; model_verification.json"
            verdict = "33 exact named-date game contracts after role/timing gates; all windows collected. Updated availability earns $334.95 on 19 orders ($17.63/order, 13 wins), below earlier-report control $448.10 on 19 ($23.58/order, 14 wins). Two-cent totals $296.95/$410.10; both positive in both January slices. Prior strengths, status probabilities, source extraction and role arithmetic audited. One month, shared teams, eight-day calibration and assumed delivery limit inference. Injury update not promoted; control merits independent replication."
        if i == 67:
            status = "nba_points_role_rate_no_play_bound_subset"
            artifact = "../nba_props_v1/REPORT.md; metrics.json; source_verification.json; model_verification.json"
            verdict = "Fixed ten-player prior-minute cohort, 334 qualified contracts in 60 games; eleven games lack valid entry quotes. Role/rate model loses $402.75 on 21 orders (-$19.18/order), versus historical-points control +$174.69 on nine ($19.41/order, six profitable). Two-cent totals -$444.75/+$156.69. Fifteen nonentry fractional settlements retained; no actual baseline order has a fractional payout. Independent source/role/distribution audits pass. One reused month and small control sample; role overlay not promoted."
        if i == 79:
            status = "candidate_incumbency_poll_correction_open_race_subset"
            artifact = "../incumbency_poll_v1/REPORT.md; metrics.json; verification.json"
            verdict = "Prior-six-election cycle-weighted correction earns $66.01 on three 2024 state orders ($22.00/order), below matched polling control $87.10 on two ($43.55/order). Two-cent totals $61.10/$80.06. Current candidate-incumbency flag is zero, so this is open-race conditional bias/uncertainty only, not direct incumbent-candidate trading validation. One reused correlated election; correction not promoted."
        if i == 43:
            status = "versioned_calendar_consensus_empirical_error_proxy"
            artifact = "../payroll_consensus_v1/REPORT.md; metrics.json; verification.json"
            verdict = "Three 2026 events, forty-five normal PAYROLLS contracts and forty-four earlier matched forecast errors. Consensus earns $36.75 on three orders ($12.25/order), but later order loses $10.63; control loses $66.36 total. Two-cent consensus total $30.75. Current Git versions predate decisions; older exports and 37-39 month calibration gap limit inference. Expiration-time correction risk remains; no reliable live-profit claim."
        if i == 53:
            status = "gdp_survey_dispersion_variance_subset"
            artifact = "../spf_dispersion_v1/REPORT.md; metrics.json; verification.json"
            verdict = "Fifteen advance-GDP events/164 quote windows; two events unpriced. Dispersion and mean-only control choose identical13 positions: eight earlier losses total -$111.89, five later positions +$50.45, pooled -$61.44. Two-cent pooled -$87.44. Official participant/dispersion source and constrained variance arithmetic verified; conservative survey availability and reused outcomes limit inference. No added trading value established."
        if i == 94:
            status = "expiry_conditioned_calibration_proxy"
            artifact = "../expiry_calibration_v1/REPORT.md; results.json; predictions.json"
            verdict = "Past-only expiry calibration: 18 later high-temperature bets lose $46.03; price-cell control also loses. Final close schedule vintages remain unverified"
        if i == 100:
            status = "fixed_forecast_blend_with_matched_controls"
            artifact = "../forecast_blend_v1/REPORT.md; results.json; scores.json"
            verdict = "Fixed 50/50 ridge-gap blend: high loses; low positive but underperforms ridge on both reused later periods. No independent validation or added-value evidence"
        if i in (98, 99):
            status = "historical_portfolio_overlay_replay_not_alpha"
            artifact = "../portfolio_overlay_replay_v1/results.json; trades.json; tests/test_research_replay.py"
            verdict = "Historical quarter-Kelly and event-cap sensitivities tested; exposure changes do not establish a forecasting edge"
        ledger.append(
            {
                "id": i,
                "name": name,
                "status": status,
                "checks": count,
                "requirements": requirements[i],
                "evidence": artifact,
                "verdict": verdict,
            }
        )
    (OUT / "strategy_ledger.json").write_text(json.dumps(ledger, indent=2))
    with (OUT / "strategy_ledger.csv").open("w") as f:
        w = csv.DictWriter(f, fieldnames=ledger[0])
        w.writeheader()
        w.writerows(ledger)
    # Research priority, explicitly NOT ten tested profitable strategies.
    shortlist = [
        (
            36,
            "Conditional forecast-update timing",
            "22 frozen replication bets +$68.08, +$24.08 with 2-cent stress; 12h entry loses and paired score interval crosses zero",
        ),
        (
            10,
            "Exact duplicate-payoff contracts",
            "Tiny bulk-fee gas gaps fail single-unit fees and a 1-cent-per-leg buffer; no verified fills",
        ),
        (
            58,
            "NBA availability model and earlier-report control",
            "Earlier-report control earns $448.10 on 19 orders ($23.58/order, 14 wins), $410.10 stressed, positive in both January slices. Afternoon update underperforms. One month and eight-day calibration require independent replication",
        ),
        (
            29,
            "Early-morning low-temperature nowcast",
            "21 frozen replication bets +$68.21, +$26.21 with 2-cent stress; earlier period loses, timing and size unverified",
        ),
        (
            40,
            "Observation-to-settlement gap",
            "25 frozen replication bets +$53.25, only +$3.25 with 2-cent stress; earlier losses and correlated signals remain",
        ),
        (
            71,
            "Dated state-poll aggregation",
            "Two correlated state trades from one election earn $79.22 ($39.61/trade), $73.11 at 2-cent stress. No independent election validation; missing sample weights and historical receipt proof",
        ),
        (
            69,
            "Remaining-games NBA series model",
            "17 later trades across eight series, +$279.84; fair-game control earns more and later market Brier is slightly better; timing/fills unverified",
        ),
        (
            45,
            "Quarter-end GDPNow forecast",
            "4 later bets, 3 wins, +$199.23 after generic fees; control also positive, only 15 quarterly events and retrospective archive availability assumed",
        ),
        (
            73,
            "Joint national/state popular-vote model",
            "Three trades in one correlated election profit $113.15 ($37.72/order), +$107.02 with 2-cent stress; archived ingestion proxy and no independent trading holdout",
        ),
        (
            44,
            "Last-settled unemployment rate",
            "8 later bets, 62.5% wins, +$11.03 per bet after generic fees (+$9.03 at 2-cent stress); only 8 observations and no independent replication",
        ),
    ]
    ranking = [45, 44, 58, 69, 29, 36, 71, 73, 40, 10]
    shortlist.sort(key=lambda item: ranking.index(item[0]))
    rules = {
        58: "On the fixed official afternoon non-Out-to-Out availability trigger, project minutes using only older boxes and prior-season player strengths; compare updated statuses with the same later-decision role model retaining the earlier report. At the first delayed hourly quote before printed tip, buy one home-contract side only for five cents net edge, with $100 event exposure and at most 100 units. Current control results merit replication; the update itself underperforms.",
        73: "At daily noon UTC in the fixed 2024 window, form sample/age-weighted polls available under a next-midnight ingestion proxy, update a Gaussian national/state margin model using prior-cycle error covariance and state leans, and buy the strongest five-cent net edge at the first delayed hourly quote. Cap national and state positions together at $100; exclude split allocations and unsupported rules. Hold to settlement.",
        71: "At daily noon UTC October 22-November 4, aggregate only state polls visible in an earlier dated report, with a next-New-York-midnight availability lag, fixed age weights and earlier-election house corrections. Buy the strongest five-cent net-edge side at the first delayed hourly quote, at most one order per state, and cap all positions together at $100 for the election. Hold to settlement.",
        69: "At the fixed pre-series cutoff and after results become available under a 36-hour delay, reconstruct prior-result-only Elo strengths, enumerate remaining best-of-seven scores with the 2-2-1-1-1 home schedule, and buy the best five-cent net-edge side at the first eligible quote within 24 hours. Cap all related contract families at $100 open cash exposure per series.",
        45: "At noon UTC on the first day after the quarter, select the latest available GDPNow update, calibrate bias and volatility from twenty prior released quarters, and buy the best side only with at least five cents modeled net edge at the first eligible hourly quote in seven days. Hold to settlement; reject conflicting settlement and original-rule definitions.",
        6: "Verify identical source, observation time and fallback rules. If the lower strict threshold is below the inclusive range floor and the upper threshold is at least the range cap, buy range NO plus lower-threshold YES plus upper-threshold NO only when all asks, fees and a one-cent-per-leg buffer total less than the certified 2-dollar minimum payout. Reject any unproved boundary equivalence.",
        44: "At noon UTC on the first day after the target month, use the latest settled unemployment rate as the forecast mean and the last thirteen consecutive settled monthly rates to estimate change volatility, with a 0.1-point floor. At the first eligible hourly quote at least one hour later within seven days, buy the best side only with 5 cents net modeled edge; otherwise abstain. Hold to settlement.",
        29: "At 06:00 New York time, fit the frozen ridge on older resolved daily minima and forecast/station features available with a 30-minute observation lag. At 07:00, buy the single bracket side with largest modeled probability minus ask minus generic fee if at least 5 cents; hold to settlement.",
        36: "When target-day 00Z GFS high differs from prior-day 12Z by at least 2 F, use its forecast-error distribution from older settled dates. Assume six-hour availability and buy at 07:00 UTC only when probability minus ask minus fee is at least 5 cents; hold to settlement. Twelve-hour lag is a separate sensitivity.",
        40: "At 06:00 New York time with a 30-minute observation lag, add historical official-minimum minus same-time observed-minimum gaps to the current observed minimum. At 07:00, buy the best bracket side only with at least a 5-cent modeled net edge; hold to settlement.",
        93: "Buy the first eligible weather NO quote costing 98 to less than 99.1 cents, once per contract, and hold to settlement. Require positive candle volume, spread at most 5 cents, and quote before close. This is a price-band hypothesis; stress turns it negative.",
        10: "For verified identical binary payoffs, buy YES in one contract and NO in the other only if total asks plus rounded fees plus a 1-cent-per-leg buffer are below the guaranteed 1-dollar combined payout.",
        4: "For same-release nested thresholds, buy YES on the easier threshold and NO on the harder threshold only when total acquisition cost including fees and buffer is below 1 dollar.",
        15: "Encode verified settlement scenarios in a payoff matrix, solve nonnegative holdings that pay at least 1 dollar in every scenario, and enter only if simultaneous asks plus fees and buffer cost less than 1 dollar.",
        2: "Verify that listed brackets are mutually exclusive and exhaustive. Buy equal units of every YES only if total asks plus fees and execution buffer are below the 1-dollar basket settlement payout.",
        14: "For verified mutually exclusive binary events, buy NO in both only if total asks plus fees and buffer are below their minimum combined payout of 1 dollar.",
        5: "For the same event with nested deadlines, buy YES on the later deadline and NO on the earlier deadline only if total asks plus fees and buffer are below the minimum combined payout of 1 dollar.",
    }
    assert len(shortlist) == 10 and len({i for i, _, _ in shortlist}) == 10
    research = [
        {
            "priority": j,
            "id": i,
            "name": name,
            "basis": basis,
            "rule": rules[i],
            "tested": i in tests or i in (5, 6, 10, 29, 36, 40, 44, 45, 62, 69, 71, 73, 93),
        }
        for j, (i, name, basis) in enumerate(shortlist, 1)
    ]
    (OUT / "research_shortlist.json").write_text(
        json.dumps(
            {"label": "Research priorities, not ten profitable backtests", "candidates": research},
            indent=2,
        )
    )
    rows = [
        "# Kalshi strategy evaluation — exploratory evidence",
        "",
        "**No ten validated profitable strategies have been established.** This report preserves all 100 original IDs, distinguishes missing-input ideas from actual tests, and supplies a research-priority shortlist.",
        "",
        f"Usable archive: {manifest['contracts']} contracts, {manifest['events']} events. Required quotes: positive volume, spread <=5 cents, before close and settlement. Full input hashes and exclusions are in manifest.json.",
        "",
        "## Later-date replay results",
        "",
        "Results below are hypotheses with hypothetical candle fills, generic fees and $100 maximum committed cash per event. Two-cent stress is an execution sensitivity, not a price Kalshi necessarily quotes. Later dates were previously explored; confidence intervals are unadjusted.",
        "",
        "| Rule | Events | Baseline ROI | ROI with +2 cents/leg |",
        "|---|---:|---:|---:|",
    ]
    for r in sorted(
        (
            r
            for r in results
            if r["split"] == "later_evaluation" and r["slippage_per_leg"] == 0 and r["events"] >= 20
        ),
        key=lambda r: r["roi"],
        reverse=True,
    ):
        stress = next(
            x
            for x in results
            if x["strategy"] == r["strategy"]
            and x["split"] == r["split"]
            and x["slippage_per_leg"] == 0.02
        )
        rows.append(
            f"| {r['strategy']} | {r['events']} | {100 * r['roi']:.2f}% | {100 * stress['roi']:.2f}% |"
        )
    rows += [
        "",
        "## Ten research priorities",
        "",
        "| Priority | Original ID | Candidate | Evidence / next gate |",
        "|---|---:|---|---|",
    ]
    rows += [f"| {j} | {i} | {name} | {basis} |" for j, (i, name, basis) in enumerate(shortlist, 1)]
    rows += ["", "### Concrete shortlist rules", ""]
    rows += [f"- **#{i} {name}:** {rules[i]}" for i, name, _ in shortlist]
    rows += [
        "",
        "Directional simulations use at most 100 contracts and $100 per event. Basket rules need synchronized fills and verified definitions; a passing price inequality alone does not prove execution. The three leading weather candidates share station and forecast inputs and are not independent sources of profit.",
    ]
    rows += [
        "",
        "## All 100 original ideas",
        "",
        "| ID | Idea | Status | Evidence / missing inputs |",
        "|---|---|---|---|",
    ]
    rows += [
        f"| {r['id']} | {r['name']} | {r['status']} | {r['verdict']}; needs: {r['requirements']} |"
        for r in ledger
    ]
    rows += [
        "",
        "## Reproduce",
        "",
        "Run `.venv/bin/python scripts/kalshi_evidence_suite.py`, then `.venv/bin/python scripts/kalshi_favorite_minute_audit.py`, then `.venv/bin/python scripts/kalshi_evaluation_report.py`. The minute audit makes bounded public API requests only for cache misses. No funded account is connected.",
        "",
        "The broader catalog is not fully downloaded and lacks full price histories. Do not equate catalog size with backtest coverage. Market-making, news and most forecasting ideas remain untested until the listed historical inputs are available.",
    ]
    for directory, label in [
        ("deadline_replay_v1", "Nested-deadline diagnostic"),
        ("lead_lag_replay_v1", "Delayed lead-lag proxy"),
    ]:
        folder = OUT.parent / directory
        if (folder / "manifest.json").exists():
            m = json.loads((folder / "manifest.json").read_text())
            rows += ["", "## " + label, "", m["scope"]]
            if directory == "deadline_replay_v1":
                rows += [
                    "",
                    f"Admitted contracts: {m['admitted_contracts']}; relations: {m['relations']}; pair-hour checks: {m['pair_hour_checks']}; qualifying signals: {m['qualifying_signals']}. No realized payoff contradiction was found. This is not a fill guarantee.",
                ]
            else:
                rows += [
                    "",
                    f"Priced signals: {m['signals']}; entries with missing future exit data: {m['unpriced_entries']}. Missing exits never cause the strategy to choose a different entry. Observed priced returns are negative, but incomplete exits prevent an unconditional profitability conclusion.",
                ]
    duplicate = OUT.parent / "duplicate_minute_audit.json"
    if duplicate.exists():
        a = json.loads(duplicate.read_text())
        q = a["rows"]
        rows += [
            "",
            "## Duplicate-payoff quote audit",
            "",
            f"Across {len(q)} selected hourly gaps, {sum(x['positive_after_fees_100_unit_minutes'] for x in q)} minute observations remain positive under estimated 100-unit fees; {sum(x['positive_after_fees_1_unit_minutes'] for x in q)} remain positive under single-unit fee rounding, and {sum(x['positive_with_1_cent_per_leg_buffer'] for x in q)} survive a 1-cent-per-leg execution buffer. These are quote observations, not independent fills.",
        ]
    mve = OUT.parent / "mve_quote_audit.json"
    if mve.exists():
        q = json.loads(mve.read_text())
        rows += [
            "",
            "## Combination-quote audit",
            "",
            f"Selected AND-combo parents: {q['parents']}; eligible minute-close quote observations: {q['eligible_parent_minutes']}. "
            + q["conclusion"],
        ]
    coverage = OUT.parent / "compact_catalog_coverage.json"
    if coverage.exists():
        c = json.loads(coverage.read_text())
        rows += [
            "",
            "## Broader catalog coverage",
            "",
            f"The compact index contains {c['contracts']:,} non-combo contract descriptions, not price histories. Collection checkpoints remain incomplete; current API traversal encountered a 504 timeout, and the recorded cursor permits resumption. Categories: "
            + ", ".join(f"{k}: {v:,}" for k, v in c["categories"].items()),
        ]
    forecast = OUT / "FORECAST_RESULTS.md"
    if forecast.exists():
        rows += ["", forecast.read_text()]
    for folder in (
        "expiry_calibration_v1",
        "forecast_blend_v1",
        "unemployment_v1",
        "gdpnow_v1",
        "nba_series_v1",
        "series_union_v1",
        "championship_progression_v1",
        "rain_amount_v1",
        "holiday_filter_v1",
        "claims_calendar_v1",
        "rain_occurrence_v1",
        "range_replication_v2",
        "winner_qualification_v1",
    ):
        extra = OUT.parent / folder / "REPORT.md"
        if extra.exists():
            rows += ["", extra.read_text()]
    replication = OUT.parent / "weather_replication_v1/REPORT.md"
    if replication.exists():
        rows += ["", replication.read_text()]
    rows += [
        "",
        "All 100 concrete rules and the input-readiness audit are in ../strategy_readiness_v1/RULES_AND_READINESS.md. Proposed rules are not completed backtests.",
        "Net-dollar profit per trade is compared separately in ../profit_per_trade_v1/REPORT.md, with trade counts and actual entry costs. The settlement-PnL proxy in ../settlement_risk_v1/REPORT.md is not a validated mark-to-market Sharpe ranking.",
    ]
    (OUT / "REPORT.md").write_text("\n".join(rows) + "\n")
    assert len(ledger) == 100 and {r["id"] for r in ledger} == set(range(1, 101))
    print(
        json.dumps(
            {
                "ledger_rows": len(ledger),
                "research_priorities": len(research),
                "validated_profitable": 0,
            }
        )
    )


if __name__ == "__main__":
    main()

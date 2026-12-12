"""Join all 100 explicit rules to measured evidence and workspace input audit.

This inventories source types, not every raw payload's semantic correctness.
A missing-input verdict means absent from the audited workspace, not globally
unavailable. Catalog descriptions, prints and live snapshots are not book replay.
"""

import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

OUT = Path("reports/kalshi/strategy_readiness_v1")
RULES = Path("experiments/registry/strategy_rules_v1.json")
LEDGER = Path("reports/kalshi/evidence_suite_v1/strategy_ledger.json")

# Each dependency is a concrete historical data product, not merely a label.
DEPENDENCIES = {
    6: ["verified_range_threshold_payoff_map", "synchronized_related_contract_quotes"],
    9: [
        "second_venue_historical_quotes",
        "cross_venue_rule_equivalence",
        "cross_venue_fees_and_latency",
    ],
    11: ["winner_qualification_rule_map", "synchronized_related_contract_quotes"],
    12: [
        "versioned_majority_control_rules",
        "cohort_eligibility_and_amendment_cashflows",
        "resolved_control_leg_quote_history",
    ],
    13: ["or_constituent_scenario_rules", "synchronized_related_contract_quotes"],
    16: ["historical_book_messages", "own_order_queue_positions"],
    17: ["historical_book_messages", "own_order_queue_positions", "independent_fair_value"],
    18: ["historical_full_depth", "independent_fair_value"],
    19: ["historical_book_messages", "replenishment_and_impact", "independent_fair_value"],
    20: ["historical_book_messages", "own_order_queue_positions", "independent_fair_value"],
    21: ["historical_book_messages", "own_order_queue_positions", "independent_fair_value"],
    22: ["historical_book_messages", "scheduled_release_publication_calendar", "cancel_latency"],
    23: [
        "historical_book_messages",
        "verified_news_publication_times",
        "feed_order_latency",
        "independent_fair_value",
    ],
    25: [
        "historical_reward_rules_and_payouts",
        "historical_book_messages",
        "own_order_queue_positions",
    ],
    32: ["issued_precipitation_ensemble_vintages", "rain_contract_quotes_and_station_rules"],
    33: ["issued_quantitative_precipitation_vintages", "rain_amount_contract_quotes_and_labels"],
    34: ["issued_snowfall_ensemble_vintages", "snow_contract_quotes_and_measurement_rules"],
    35: ["issued_gust_wind_ensemble_vintages", "wind_contract_quotes_and_measurement_rules"],
    41: [
        "first_release_cpi_components",
        "asof_expenditure_weights",
        "timestamped_component_nowcasts",
    ],
    43: ["timestamped_payroll_consensus", "earlier_first_print_consensus_errors"],
    45: ["advance_gdp_component_vintages", "timestamped_gdp_nowcast_inputs"],
    46: ["first_release_ppi_history", "timestamped_energy_intermediate_inputs"],
    47: ["first_release_retail_sales", "timestamped_card_auto_fuel_inputs"],
    48: [
        "first_print_weekly_claims_labels",
        "release_calendar_and_holiday_history",
        "claims_quote_adapter",
    ],
    49: [
        "asof_cpi_index_levels",
        "timestamped_current_month_nowcast",
        "yoy_contract_quote_adapter",
    ],
    50: ["timestamped_futures_ois_quotes", "target_rate_payoff_conversion"],
    51: ["timestamped_futures_ois_quotes", "joint_meeting_path_model"],
    52: ["verified_release_first_print_times", "linked_market_fast_quotes", "feed_order_latency"],
    53: ["timestamped_economist_forecast_panel", "first_print_consensus_errors"],
    54: ["federal_holiday_calendar_adapter", "existing_exported_signal_logs"],
    55: ["economic_release_revision_vintages", "revision_contract_rule_map_and_quotes"],
    56: ["timestamped_sportsbook_two_sided_odds", "sport_market_rule_equivalence"],
    57: ["timestamped_multi_book_odds", "sport_market_rule_equivalence"],
    58: ["official_lineup_publication_times", "player_strength_history"],
    60: ["confirmed_pitcher_change_times", "pitcher_bullpen_history"],
    61: ["confirmed_goalie_change_times", "goalie_strength_history"],
    63: [
        "outdoor_sport_pregame_features",
        "issued_venue_weather_vintages",
        "outdoor_game_quote_history",
    ],
    64: [
        "asof_official_tournament_bracket",
        "tournament_team_strength_history",
        "progression_quotes",
    ],
    65: ["asof_completed_game_updates", "championship_path_rules", "championship_quote_adapter"],
    66: ["synchronized_inplay_states", "historical_live_quotes", "feed_order_latency"],
    67: ["timestamped_expected_minutes_roles", "player_prop_definition_map", "player_prop_quotes"],
    68: ["overtime_inclusion_rule_map", "regulation_sportsbook_odds", "overtime_probability_model"],
    69: ["asof_series_states", "remaining_game_strength_model", "series_contract_quotes"],
    70: ["timestamped_public_betting_fractions", "timestamped_sportsbook_two_sided_odds"],
    71: [
        "poll_publication_vintages",
        "historical_house_effect_calibration",
        "election_quote_adapter",
    ],
    72: ["poll_publication_vintages", "asof_economic_fundamentals", "prior_cycle_targets"],
    73: ["state_national_poll_vintages", "correlated_swing_calibration", "state_national_quotes"],
    74: ["state_race_poll_vintages", "senate_control_tie_rules", "correlated_race_model"],
    75: ["delegate_update_publication_times", "party_state_allocation_rules", "nomination_quotes"],
    76: [
        "registration_early_vote_asof_vintages",
        "prior_cycle_turnout_targets",
        "turnout_definition_map",
    ],
    77: ["official_result_feed_history", "outstanding_vote_composition", "fast_election_quotes"],
    78: [
        "race_call_certification_rule_map",
        "timestamped_call_certification_history",
        "matched_contract_quotes",
    ],
    79: ["asof_polls_fundamentals", "prior_cycle_incumbency_features", "election_quote_adapter"],
    80: ["asof_poll_seat_vintages", "coalition_formation_rules", "coalition_contract_quotes"],
    81: [
        "timestamped_eps_consensus",
        "first_reported_eps_definition_history",
        "earnings_contract_quotes",
    ],
    82: [
        "timestamped_revenue_eps_consensus",
        "joint_first_reported_financials",
        "joint_contract_rule_map",
    ],
    83: ["timestamped_product_milestones", "prior_launch_timing_history", "product_launch_quotes"],
    84: [
        "public_docket_milestone_vintages",
        "prior_regulatory_case_timing",
        "regulatory_contract_quotes",
    ],
    85: [
        "timestamped_deal_filings_approvals",
        "prior_deal_completion_history",
        "merger_contract_quotes",
    ],
    86: [
        "original_filing_publication_times",
        "predefined_filing_extractor",
        "filing_event_quote_history",
    ],
    87: [
        "official_announcement_publication_times",
        "independent_fact_to_probability_model",
        "fast_announcement_quotes",
    ],
    88: [
        "older_event_censoring_histories",
        "timestamped_hazard_covariates",
        "hazard_contract_quotes",
    ],
    89: [
        "verified_program_milestone_vintages",
        "older_launch_delay_targets",
        "launch_deadline_quotes",
    ],
    90: [
        "timestamped_company_feature_vintages",
        "prior_event_targets",
        "matched_event_quote_adapter",
    ],
    95: ["verified_news_publication_times", "independent_news_probability_model"],
    96: ["verified_news_publication_times", "independent_fair_value_update_model"],
}


def source_inventory(root=Path("data")):
    sources = []
    for folder in sorted((root / "raw").iterdir()):
        if not folder.is_dir():
            continue
        if folder.name == "kalshi_full":
            sources.append(
                {
                    "source": folder.name,
                    "scope": "Large partial market-description collector; intentionally not rehashed or reindexed in this input-type audit",
                    "artifact": "data/kalshi_full/catalog.sqlite",
                }
            )
            continue
        endpoints = Counter()
        count = 0
        for path in folder.glob("*/*.meta.json"):
            meta = json.loads(path.read_text())
            parsed = urlsplit(meta["url"])
            address = parsed.netloc + parsed.path
            if "/candlesticks" in address:
                address = parsed.netloc + "/.../candlesticks"
            elif "/orderbook" in address:
                address = parsed.netloc + "/.../orderbook"
            endpoints[address] += 1
            count += 1
        sources.append(
            {"source": folder.name, "metadata_sidecars": count, "endpoints": dict(endpoints)}
        )
    derived = []
    for path in sorted((root / "derived").rglob("*.csv")):
        with path.open() as f:
            reader = csv.reader(f)
            columns = next(reader)
            count = sum(1 for _ in reader)
        derived.append(
            {
                "path": str(path),
                "rows": count,
                "columns": columns,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
        )
    derived_json = []
    for path in sorted((root / "derived").rglob("*.json")):
        doc = json.loads(path.read_text())
        tables = (
            {
                key: sorted(value[0])
                for key, value in doc.items()
                if isinstance(value, list) and value and isinstance(value[0], dict)
            }
            if isinstance(doc, dict)
            else {}
        )
        derived_json.append(
            {
                "path": str(path),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "table_schemas": tables,
            }
        )
    return {
        "derived_json_schemas": derived_json,
        "raw_sources": sources,
        "derived_csvs": derived,
        "scope": "Workspace raw provenance sidecars and derived CSV/JSON schemas only; live book snapshots and trades are not historical book message streams; no machine-wide absence claim",
    }


def cards(ledger, rules):
    lookup = {r["id"]: r["rule"] for r in rules["rules"]}
    if (
        len(lookup) != 100
        or set(lookup) != set(range(1, 101))
        or len(ledger) != 100
        or {r["id"] for r in ledger} != set(lookup)
    ):
        raise ValueError("Original 100-ID coverage mismatch")
    result = []
    for row in ledger:
        i = row["id"]
        unsupported = row["status"] == "not_testable_with_current_inputs"
        if unsupported and i not in DEPENDENCIES:
            raise ValueError(f"Missing explicit dependency audit for #{i}")
        if i == 54 and unsupported:
            readiness = "implementation_gap_existing_signals_plus_public_calendar"
            reason = "Exported signal logs exist. A validated federal-calendar adapter and overlay replay remain to implement; no historical book depth claim is possible."
        elif i == 12 and unsupported:
            readiness = "missing_historical_inputs_or_verified_relations"
            reason = row["verdict"]
        elif i == 33 and unsupported:
            readiness = "verified_entry_quote_gap_and_distribution_proxy_only"
            reason = row["verdict"]
        elif i == 47 and unsupported:
            readiness = "verified_definition_and_forecast_overlap_gap"
            reason = "Retail source study produced 61 own-cutoff vectors and 19 calibrated target months. All 85 catalog labels agree numerically, but 80 newer contracts lack explicit Census advance definitions and current series sources conflict. Five verified legacy contracts precede calibrated forecasts. No trading result; see retail_nowcast_v1/REPORT.md."
        elif i in (56, 57) and unsupported:
            readiness = "verified_local_odds_timing_and_provider_gap"
            reason = "One immutable local legacy file contains 22 observations and ten two-sided DraftKings prices, but no separate response-receipt timestamps. Timed six-hour signals remain uncertified; three-independent-book consensus also lacks a bookmaker panel. No trading PnL; see sports_odds_feasibility_v1/REPORT.md."
        elif i == 67 and unsupported:
            readiness = "prior_role_point_forecasts_present_replay_unqualified"
            reason = "Fixed prior-minute top-ten cohort yields 116 points player-game forecasts across 81 January games. All 466 current/historical event queries exhausted, preserving 3,613 contracts. No-play terms require fair-price payouts; side-specific worst-payout bounds are implemented. Exact player/rule matching, one-minute quotes, scalar replay and independent audits remain; no performance claim. See nba_props_v1/SOURCE_AUDIT.md."
        elif i == 58 and unsupported:
            readiness = "official_injury_reports_present_lineup_model_unqualified"
            reason = "All 62 fixed official January reports yield 117 corrected candidate transitions; 105 across 58 games pass timing/prior-identity checks. Fixed strengths fit 73,433 stints from 3,129 older games; 479 earlier observations calibrate status playing probabilities. Role projection, uncertainty, exact contract/quote replay and independent source audits remain unqualified. Current realized lineups are excluded. Availability updates are not confirmed starter changes; see nba_injury_v1/SOURCE_AUDIT.md."
        elif i == 61 and unsupported:
            readiness = "official_goalie_previews_present_change_versions_missing"
            reason = "Two preserved official NHL projected-lineup articles contain publication/modification times, but no certified before/after confirmed-starter change sequence. Expected starters and final participation cannot replace announcement history. Prior-fitted goalie/team strengths, matched rules and delayed quotes remain unimplemented; see nhl_goalie_feasibility_v1/REPORT.md."
        elif i in (81, 82) and unsupported:
            readiness = "gaap_earnings_catalog_present_consensus_panel_missing"
            reason = "All 364 current/historical endpoint queries for a fixed 182-series GAAP EPS/revenue directory exhausted, preserving 122 contracts across 12 events. Local stock features contain 5,491 filing-state rows across 86 symbols, but no analyst-consensus field; their standardized EPS change is year-over-year reported growth, not a consensus surprise. GAAP matching, dated forecasts and older first-report errors remain unqualified; #82 additionally requires joint revenue/EPS errors. No PnL; see earnings_feasibility_v1/REPORT.md."
        elif i in (50, 51) and unsupported:
            readiness = "documented_fedwatch_source_not_collected"
            reason = "CME documents historical downloads and an API, but no timed probability panel has been collected. The public page was preserved; its embedded tool route is disallowed by the ordinary client's robots policy. Path-dependent #51 additionally needs an explicit joint model, since meeting marginals do not identify paths. See fedwatch_feasibility_v1/REPORT.md; no PnL estimate."
        elif i == 60 and unsupported:
            readiness = "historical_pregame_feed_present_change_model_unverified"
            reason = "All 233 pre-start MLB archive versions for a fixed 93-game week were collected; 186 pass pregame status/play checks and 47 were already live. All 186 pregame-status responses nevertheless contain positive game duration, so whole-response historical vintage is unverified. No probable-pitcher transitions were observed, but that is only an archive diagnostic. First versions begin 0.48-4.40 hours before scheduled start. Original publication, confirmed-change semantics, prior-fitted pitcher/bullpen probabilities and matched entries remain unverified. No PnL; see mlb_pitcher_week_feasibility_v1/REPORT.md."
        elif i == 71 and unsupported:
            readiness = "implementation_gap_dated_state_polls_present"
            reason = row["verdict"]
        elif i == 73 and unsupported:
            readiness = "implementation_gap_archived_poll_timestamp_proxy"
            reason = row["verdict"]
        elif i == 48 and unsupported:
            readiness = "targeted_collection_and_adapter_gap"
            reason = "Claims catalog metadata exists in economics_inventory_v1, including settlement labels; fixed-cutoff quote history and the calendar-aware model adapter are not yet collected/implemented."
        elif unsupported:
            readiness = "missing_historical_inputs_or_verified_relations"
            reason = "The required products below are not implemented/verified in the audited workspace; candle prices and catalog descriptions cannot substitute for them."
        else:
            readiness = "existing_evidence_with_scope_limits"
            reason = row["verdict"]
        result.append(
            {
                "id": i,
                "name": row["name"],
                "rule": lookup[i],
                "evidence_status": row["status"],
                "readiness": readiness,
                "reason": reason,
                "required_unimplemented_products": DEPENDENCIES.get(i, []) if unsupported else [],
                "existing_evidence": row["evidence"],
                "remaining_full_rule_inputs": {
                    67: [
                        "independent_player_month_and_season_replication",
                        "original_expected_role_and_report_delivery_vintages",
                        "broader_participation_and_point_distribution_calibration",
                        "authenticated_rule_fee_versions_and_cancellation_model",
                        "historical_executable_depth_and_fractional_fill_validation",
                    ],
                    58: [
                        "independent_month_and_season_replication",
                        "original_announcement_and_public_response_receipts",
                        "confirmed_starting_lineup_definition_and_vintages",
                        "broader_status_and_uncertainty_calibration",
                        "original_rule_fee_versions_and_executable_depth",
                    ],
                    63: [
                        "independent_park_season_and_regime_replication",
                        "original_forecast_delivery_and_game_schedule_receipts",
                        "unconditional_postponement_cancellation_and_fair_price_model",
                        "venue_weather_proxy_calibration_and_executable_depth",
                    ],
                    53: [
                        "original_survey_publication_receipts_and_workbook_versions",
                        "broader_independent_release_and_daily_panel_replication",
                        "validated_dispersion_to_error_probability_calibration",
                        "executable_quote_depth_and_historical_fees",
                    ],
                    43: [
                        "authenticated_original_consensus_values_and_receipts",
                        "recent_calibration_and_broader_independent_report_events",
                        "original_expiration_correction_and_fee_rules",
                        "executable_quote_depth",
                    ],
                    79: [
                        "independent_elections_with_incumbent_candidates",
                        "authenticated_original_poll_and_publication_vintages",
                        "broader_past_only_calibration_clusters",
                        "original_contract_rules_and_executable_depth",
                    ],
                    55: [
                        "broader_revision_contract_and_quote_coverage",
                        "original_release_calendars_and_publication_receipts",
                        "separate_any_update_and_annual_revision_models_if_requested",
                        "executable_depth_and_historical_rule_fee_versions",
                    ],
                    64: [
                        "independent_seasons_and_other_tournament_types",
                        "original_bracket_schedule_and_result_receipts",
                        "exact_finals_home_court_and_exception_rules",
                        "executable_quote_depth_and_historical_fees",
                    ],
                    72: [
                        "authenticated_original_poll_values_and_receipts",
                        "broader_independent_election_trading_validation",
                        "original_contract_rules_and_executable_quote_depth",
                        "state_or_electoral_college_extension_if_requested",
                    ],
                    13: [
                        "verified_overlapping_or_constituent_payoff_relations",
                        "authenticated_original_rule_versions_and_exception_payouts",
                        "simultaneous_executable_five_leg_book_depth",
                    ],
                    11: [
                        "historical_title_rule_versions",
                        "cancellation_reentry_and_original_market_linkage",
                    ],
                    7: ["separate_adjacent_union_payoff_contracts_and_common_quotes"],
                    32: [
                        "archived_precipitation_ensemble_members",
                        "exact_daily_reporting_cycle_alignment",
                    ],
                    73: [
                        "authenticated_predecision_poll_values_and_update_vintages",
                        "original_historical_electoral_rule_versions_and_exception_tails",
                        "broader_independent_election_trading_validation",
                        "full_electoral_college_presidency_model_if_requested",
                    ],
                    71: [
                        "sample_size_and_population_vintages_for_full_weighted_rule",
                        "authenticated_original_publication_and_rule_receipts",
                        "broader_independent_election_trading_validation",
                    ],
                    46: [
                        "contemporaneous_timestamped_commodity_price_inputs",
                        "broader_eligible_pre_release_quote_history",
                        "authenticated_historical_rule_versions_and_receipt_times",
                    ],
                    54: ["historical_holiday_book_messages_for_a_liquidity_edge_claim"],
                    59: ["official_injury_change_publication_feed", "change_trigger_quote_replay"],
                    99: ["estimated_cross_event_correlation_model_and_cluster_caps"],
                }.get(i, []),
                "limitations": row["requirements"],
            }
        )
    return result


def main():
    ledger = json.loads(LEDGER.read_text())
    rules = json.loads(RULES.read_text())
    registry = cards(ledger, rules)
    inventory = source_inventory()
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {
        "scope": rules["scope"],
        "registry_sha256": hashlib.sha256(RULES.read_bytes()).hexdigest(),
        "audit_code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "ledger_sha256": hashlib.sha256(LEDGER.read_bytes()).hexdigest(),
        "counts": dict(Counter(row["readiness"] for row in registry)),
        "defaults": rules["unsupported_rule_defaults"],
    }
    for name, data in [("manifest", manifest), ("cards", registry), ("input_inventory", inventory)]:
        (OUT / (name + ".json")).write_text(json.dumps(data, indent=2))
    lines = [
        "# All 100 strategy rules and readiness",
        "",
        rules["scope"],
        "",
        "This audit distinguishes measured experiments, partial proxies, implementation gaps and missing historical inputs. It does not turn proposed rules or missing data into completed profitable tests. The rule registry was written after prior exploratory work; it does not retroactively preregister existing experiments. Named experiment specifications remain authoritative for actual replay parameters.",
        "",
        f"Readiness counts: {manifest['counts']}.",
        "",
        "The two initially identified feasible follow-ups, #54 holiday avoidance and #48 claims-calendar forecasting, are now tested. Remaining gaps require the specific historical products or verified payoff relations listed below; their availability is not inferred from catalog size.",
        "",
    ]
    for row in registry:
        lines += [
            f"## {row['id']}. {row['name']}",
            "",
            row["rule"],
            "",
            f"Evidence: **{row['evidence_status']}**. Readiness: **{row['readiness']}**.",
            "",
            row["reason"],
        ]
        if row["required_unimplemented_products"]:
            lines += [
                "",
                "Required products: " + ", ".join(row["required_unimplemented_products"]) + ".",
            ]
        if row["remaining_full_rule_inputs"]:
            lines += [
                "",
                "Remaining inputs to test the full original rule beyond the current proxy/overlay: "
                + ", ".join(row["remaining_full_rule_inputs"])
                + ".",
            ]
        if row["existing_evidence"]:
            lines += ["", "Existing artifact(s): " + row["existing_evidence"] + "."]
        lines += [""]
    (OUT / "RULES_AND_READINESS.md").write_text("\n".join(lines) + "\n")
    print(json.dumps(manifest["counts"]))


if __name__ == "__main__":
    main()

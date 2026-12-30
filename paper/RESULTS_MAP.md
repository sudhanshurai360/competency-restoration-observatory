# Where each result comes from

File names are in `outputs/`; the part after the file name is the key inside it. Each file is written by the script of
the same row in `README.md`. "Monthly tables" means the value can be read directly from `data/derived/`.

## Main text

| Part | Result | Source |
|---|---|---|
| Method, Data | Records and orders covered | `supporting_numbers.json` levels/panel_rows, levels/completed_orders_total |
| Method, Measures | Share of completions that were admissions | `case_records.json` completions |
| Method, Data quality | Months without a long-wait count | `supporting_numbers.json` monthly/long_wait_months |
| Method, Analysis | 74 candidate months | `spec_table_results.json` extras/n_candidate_breaks_rule |
| Method, Analysis | Month chosen at each end date | `model_checks_results.json` realtime |
| Method, Analysis | p-values before and after correction for 13 searches | `model_checks_results.json` multiplicity |
| Results, before the improvement | Averages and highest value; long-wait counts | `supporting_numbers.json` levels, monthly/values |
| Results, long-wait count | Monthly counts and longest wait | Monthly tables; `supporting_numbers.json` monthly |
| Results, long-wait count | Searches of the count and its log | `model_checks_results.json` backlog |
| Results, median wait | Peak and monthly values | Monthly tables; `supporting_numbers.json` monthly |
| Results, median wait | Gradual change against a single drop | `its_results.json` robustness/ramp_vs_step |
| Results, on-time share | Averages from April 2024 | `supporting_numbers.json` levels |
| Results, on-time share | Case-level waits | `case_records.json` wait_to_admission |
| Results, on-time share | 80.0 and 71.3 points and their intervals | `its_results.json` primary_pct_within_7day; `model_checks_results.json` models/single_break |
| Results, on-time share | Range across models; break placed one month later | `model_checks_results.json` models |
| Results, comparison | Difference between services | `model_checks_results.json` comparator |
| Results, capacity and demand | Orders and completions by period | `supporting_numbers.json` demand, throughput |
| Results, capacity and demand | County association | `case_records.json` county_measures |
| Discussion, erosion | Colorado averages; on-time share by period | `supporting_numbers.json` colorado, levels/periods |
| Discussion, erosion | Oregon readings | Monthly tables (`or_osh.parquet`: `waitlist_stock_avg_days` for people still waiting, `avg_wait_days` for people admitted) |
| Discussion, reporting change | Range left if part of the change is a reporting artifact | `model_checks_results.json` comparator/by_baseline_window, comparator/artifact_share_surviving_pct |
| Limitations | Largest revision in 2018-2019; months left out around April 2024; reports that mention the Bed Management System | `report_checks.json` revisions; `model_checks_results.json` comparator/excluding_months_around_break; `bms_attribution.json` |
| Figure 1 | Three measures | `figures/Figure_1.pdf` |
| Figure 2 | Oregon | `figures/fig_or.pdf` |
| Table 1 | On-time share by service | `supporting_numbers.json` levels/services, delays; `model_checks_results.json` comparator |
| Table 2 | Monthly values beside each event; fall in orders | Monthly tables; `supporting_numbers.json` monthly, demand/orders_fall_winter_2022_pct |

## Supplement

| Part | Result | Source |
|---|---|---|
| Appendix A | Revisions between reports. The files also count November and December 2017, before the study; the key `of_these_from_january_2018` leaves them out | `vintage_stability.json`; `report_checks.json` revisions |
| Appendix A | Simulated 95th percentiles with no break | `stability_results.json` null_percentiles |
| Appendix A | November 2018, printed as 0% | `supporting_numbers.json` november_2018; `report_checks.json` revisions/restoration/first_and_latest_printed_2018_2019 |
| Appendix A | The August 2018 change of data system | `supporting_numbers.json` data_system_2018; `report_checks.json` revisions/restoration/first_and_latest_printed_2018_2019 |
| Table A2 and Appendix A | Other dates; averages by period | `placebo_results.csv`; `supporting_numbers.json` comparison_dates, levels/periods |
| Table A1 | Thirteen searches, with the p-value multiplied by 13 (`p_adjusted_for_13_searches`) | `model_checks_results.json` multiplicity, backlog |
| Table A1, note | Second break, leaving out six months at each end | `model_checks_results.json` multiplicity/second_break_leaving_out_six_months |
| Appendix A | Jail and inpatient evaluation at the months found | `its_results.json` robustness/evaluation_services |
| Appendix B | Second break | `further_checks_results.json` second_break; `supporting_numbers.json` search_nulls/second_break_series_ending_may_2026 |
| Appendix B | Level and trend changes | `its_results.json` primary_pct_within_7day, secondary_median_days; `supporting_numbers.json` segmented |
| Appendix B | Interval coverage | `coverage_results.json`; `spec_table_results.json` rows |
| Appendix B | Odds-ratio (logit) version | `its_results.json` robustness/logit_scale_primary; `supporting_numbers.json` data_system_2018/odds_ratio_classical |
| Appendix B | Precision of the break month | `spec_table_results.json` extras/break_selection_simulation, extras/bai_break_date |
| Appendix B | p-values across random seeds; median wait with autocorrelation estimated from the model with the break | `stability_results.json` aggregates, median_wait_segmented_calibration |
| Appendix B | Higher autocorrelation | `rho_sensitivity.json` |
| Appendix B | Step against gradual change | `its_results.json` robustness/ramp_vs_step; `supporting_numbers.json` shapes |
| Appendix B | Several level shifts | `multi_break_results.json` |
| Tables B1, B2 | Specifications and error structures | `spec_table_results.json`; `model_checks_results.json` models |
| Table B3 | Other break months | `its_results.json` primary_pct_within_7day/level_change_sensitivity_byBreakMonth; `model_checks_results.json` models |
| Appendix B | Bandwidths | `stability_results.json` hac_bandwidth_sweep |
| Table B4 | Series ended earlier | `model_checks_results.json` realtime; `break_truncation_results.csv` |
| Appendix C | Delay reasons | `further_checks_results.json` bed_availability_delays; `supporting_numbers.json` delays |
| Appendix C | Jail and inpatient evaluation | `its_results.json` robustness/evaluation_services; `supporting_numbers.json` segmented, search_nulls |
| Appendix C | Search-adjusted p-value for jail evaluation | `model_checks_results.json` multiplicity/searches |
| Table C1 | Scales for comparing the two services | `supporting_numbers.json` comparator, levels/services, segmented; `model_checks_results.json` comparator |
| Table D3 and Appendix D | Facility classes and their share of completions | `supporting_numbers.json` levels/facilities; `its_results.json` robustness/per_facility_decomposition_break2024_04; `further_checks_results.json` rtf_share |
| Table D3, note | Averages of the monthly medians, all facilities | Monthly tables |
| Appendix D | Completions around the ward openings; waits at WSH by month | `supporting_numbers.json` throughput |
| Appendix D | Long-wait count by month; new orders before the improvement | `supporting_numbers.json` monthly, demand |
| Appendix D | Admission waits by offense, facility and county; share admitted on each day | `case_records.json` wait_to_admission, counties, wait_by_day_feb_jul_2025 |
| Appendix D | County association | `case_records.json` county_measures |
| Appendix D | Months with no long waits; net flow against the long-wait count | `further_checks_results.json` tail, net_flow; `supporting_numbers.json` demand |
| Appendix D | Median wait in December 2024 by month of order and of completion | `case_records.json` median_wait_december_2024 |
| Appendix D | Orders at April 2024 | `further_checks_results.json` bed_management_checks; `supporting_numbers.json` demand |
| Appendix D | Bed Management System; jail evaluation across the March to October 2024 reports | `bms_attribution.json`; `report_checks.json` dashboard_mentions, reports_naming_the_forensic_data_system, reports_naming_it_with_navigator, reports_naming_bed_management_as_a_data_source, jail_evaluation_reports_march_to_october_2024 |
| Table D2 | Leaving out months around April 2024 | `model_checks_results.json` comparator/excluding_months_around_break; `bms_window_results.csv`; `supporting_numbers.json` window |
| Appendix D | Month chosen by each rule | `supporting_numbers.json` search_nulls/month_by_rule_on_time, search_nulls/month_by_rule_median |
| Appendix E | Completion types and match to the monthly tables | `case_records.json` completions, against_monthly_table |
| Appendix E | Outpatient program completions and on-time share | `further_checks_results.json` ocrp; `supporting_numbers.json` demand/completions_april_2024_to_march_2026 |
| Table E1 | Three definitions of the deadline | `its_results.json` definition_sensitivity; `supporting_numbers.json` levels/deadline_definitions |
| Appendix E | Share left after a reporting artifact | `model_checks_results.json` comparator/by_baseline_window, comparator/artifact_share_surviving_pct |
| Appendix E | Restoration minus jail evaluation | `further_checks_results.json` restoration_minus_jail; `model_checks_results.json` comparator, multiplicity/searches; `supporting_numbers.json` segmented; `stability_results.json` aggregates |
| Table G2 | Oregon waits, still waiting and recently admitted | Monthly tables (`or_osh.parquet`) |
| Tables H1, H2 | Colorado averages and models | `co_its_results.json`; `supporting_numbers.json` colorado |
| Appendix H | Colorado waits for single periods, through April 2026 | Monthly tables (`co_special_master.parquet`) |

## Not computed here

These are quoted from the source named beside them in the paper:

- Bed counts, ward openings, costs, fines, staffing, dates and terms of court orders and settlements.
- Combined counts of people waiting (515, 537 and 438) and outpatient-program enrollment (491 and 273), from the state's
  reports and court orders.
- Other Oregon figures in Appendix G, Colorado waitlist counts, and Colorado waits after April 2026, from court filings.
  (`supporting_numbers.py` types in those later Colorado waits to repeat the model with them; the file says so.)
- Five of the averages for people recently admitted in Table G2 (marked there), read from the neutral expert's reports.
- Legal deadlines in Table 3 and Table G1, and the COVID-19 measures in Appendix F.
- Long-wait counts for May to August 2026 (all zero), read from the July to October 2026 reports. The table ends in April 2026.
- The check of extracted values against images of the report pages. It is described in the paper's Method and was not done by
  a script.

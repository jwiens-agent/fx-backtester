# TEST_REPORT — T14: Run config and run planning (card t_6a0d4db5)

Reviewer: tester (independent verification, round 1, artifact lens).
Branch: `feat/t14-config-plan`, head commit `aa3c2bbc27fc2ee6bae06718316b64b8cd1f8877`.
PR: https://github.com/jwiens-agent/fx-backtester/pull/16 (draft).

## Setup

```
cd /Users/jwiens/hermes-workspace/repos/fx-backtester/.worktrees/t_6a0d4db5
.venv/bin/pip install -e ".[dev]"
```
(venv already present in the worktree; packages installed with no errors.)

## Commands run and results

```
.venv/bin/ruff check .
```
→ `All checks passed!` (exit 0)

```
.venv/bin/ruff format --check .
```
→ `72 files already formatted` (exit 0)

```
.venv/bin/pytest -q
```
→ `1053 passed in 12.19s` — matches the handoff's claimed count exactly.

```
.venv/bin/pytest -q tests/test_config.py tests/test_plan.py
```
→ `81 passed` (51 in `test_config.py` + 30 in `test_plan.py`), matching the handoff.

## Cold read of the artifact

Read `src/fxbt/config.py`, `src/fxbt/batch.py`, `src/fxbt/discovery.py` (for the
`AlgoRegistry`/`AlgoInfo` contract `plan()` depends on), `tests/test_config.py`,
and `tests/test_plan.py` in full before reading the handoff narrative, against
`docs/PLAN.md` §3.10/§3.12 and the T14 "Build"/"Acceptance" bullets (§8).

Findings:
- `git diff origin/main..HEAD --stat` touches exactly the six files the card
  allows: `src/fxbt/config.py`, `src/fxbt/batch.py`, `tests/test_config.py`,
  `tests/test_plan.py`, and the two docs files. No frozen file, `src/fxbt/report/`,
  or T9 file is touched.
- `load_config` dispatches strictly on `.yaml`/`.yml`/`.json` suffix and uses
  `yaml.safe_load` only (verified by reading the code, and by the test that
  monkeypatches `yaml.safe_load` to raise and checks `load_config` actually
  calls it).
- `_run_config_from_dict` is the single funnel both `load_config` and
  `config_from_args` go through, so the YAML/JSON/flags-equal-RunConfig
  acceptance criterion is structurally guaranteed, not just tested by
  coincidence.
- Unknown-key / unknown-algorithm / unknown-param / bad-instrument /
  bad-granularity / `from >= to` validation all produce `ConfigError`
  messages that start with the field path, matching the §3.10 contract
  verbatim example style.
- `plan()` correctly separates concerns: structural validation (no registry
  needed) lives in `config.py`; algorithm/param validation (registry-backed)
  lives in `batch.py`, matching the §3.12 split and the T13 carry-over note
  that a missing/broken *requested* algorithm is a config error while an
  unused broken user file is not.
- `_resolve_algo_source` resolves user file sources to absolute paths via
  `Path(info.source).resolve()`, while leaving `BUILTIN_SOURCE` untouched —
  matches the T13 architect carry-over exactly. `AlgoInfo.source` itself is
  never mutated (confirmed in `discovery.py`).
- `_run_id` format is `{index:03d}-{algo}-{instrument}-{granularity}-{YYYYMMDD}-{YYYYMMDD}`,
  built only from already-validated components, so it cannot contain `/`,
  `..`, or `\`.
- `_resolve_spread` implements "mapping looked up by instrument, then
  `default`, then 0" exactly as specified, and is called per-algorithm with
  that algorithm's own override-or-top-level spread value (not resolved once
  for the whole config) — `test_mixed_algorithm_overrides` specifically
  checks this is per-algorithm.
- `workers` default is `min(4, os.cpu_count() or 1)`, matching the §3.10
  default and the T14 acceptance bullet; the `or 1` additionally guards
  against `os.cpu_count()` returning `None`.
- `RunSpec` and `RunConfig`/`AlgorithmConfig`/`DataConfig`/`RangeConfig` are
  all frozen dataclasses with value equality; `RunSpec` is built from plain
  JSON-safe values plus a `numpy.datetime64` scalar, consistent with the
  pickle-round-trip acceptance criterion.
- Tests are not vacuous: `test_cartesian_count_and_nested_order` asserts the
  full ordered tuple sequence (would fail under a loop-nesting-swap mutant,
  not just a length check); `test_mixed_algorithm_overrides` would fail
  under a "resolve spread once for the whole config" mutant;
  `test_yaml_loader_is_safe_load_only` would fail under a
  `yaml.load`/`yaml.unsafe_load` mutant; `test_run_ids_are_unique` and
  `test_run_id_has_no_path_traversal_characters` directly check the safety
  properties named in the card body. No `assert ... or True` or
  snapshot-only assertions found.
- The PR body (verified via `gh pr view 16`) is in fact the OWNER_GUIDE
  content (not the TEST_HANDOFF content) but its claims (`1053 passed`,
  file list, "no execution yet") are accurate against the exact head.

No defects found during the cold read or execution.

## Test cases vs. acceptance criteria (PLAN.md §8 T14)

| # | Acceptance criterion | Covered by | Result |
|---|---|---|---|
| 1 | YAML and JSON forms of the same config give equal `RunConfig`s | `test_yaml_and_json_forms_give_equal_run_configs` | PASS |
| 2 | The flags form gives the same result as the file form | `test_flags_form_matches_file_form` | PASS |
| 3 | Cartesian count and order are right (2×2×2×1=8, nested order) | `test_cartesian_count_and_nested_order` (asserts exact ordered tuple sequence) | PASS |
| 4 | `run_id` values are unique and stable | `test_run_ids_are_unique`, `test_run_id_format_and_stability`, `test_run_id_index_matches_plan_position` | PASS |
| 5 | `run_id` safe as a directory name (no path traversal) | `test_run_id_has_no_path_traversal_characters` | PASS |
| 6 | Spread resolution: top-level number, mapping+default, per-algo override | `test_spread_top_level_number`, `test_spread_mapping_with_default`, `test_spread_mapping_no_default_falls_back_to_zero`, `test_per_algorithm_spread_override_wins_over_top_level`, `test_algorithm_without_override_uses_top_level`, `test_mixed_algorithm_overrides` | PASS |
| 7 | Unknown top-level/nested keys → error with field path | `test_unknown_top_level_key`, `test_unknown_data_key`, `test_unknown_algorithm_entry_key`, `test_unknown_range_key` | PASS |
| 8 | Unknown algorithm → error with field path (+ valid list) | `test_unknown_algorithm_raises_with_field_path`, `test_unknown_algorithm_lists_valid_names` | PASS |
| 9 | Unknown param → error with field path (+ valid list) | `test_unknown_param_raises_with_field_path`, `test_unknown_param_lists_valid_params`, `test_unknown_param_index_matches_which_algorithm` | PASS |
| 10 | Bad granularity → error with field path | `test_bad_granularity` | PASS |
| 11 | `from >= to` → error with field path | `test_from_not_before_to`, `test_from_equal_to_is_rejected` | PASS |
| 12 | Bad instrument format → error with field path | `test_bad_instrument_format`, `test_spread_pips_mapping_bad_instrument_key`, `test_flags_bad_instrument_still_validated` | PASS |
| 13 | Workers default is `min(4, cpu_count)` | `test_workers_default_is_min_4_cpu_count` | PASS |
| 14 | `RunSpec` survives a pickle round trip | `test_run_spec_survives_pickle_round_trip` | PASS |
| 15 | (carry-over) `algo_source` resolved to absolute path for user files, cwd-independent; builtins keep sentinel | `test_user_algo_source_is_resolved_to_an_absolute_path`, `test_user_algo_source_resolution_is_independent_of_relative_registry_path`, `test_builtin_algo_source_is_the_builtin_sentinel` | PASS |
| 16 | (carry-over) missing/broken requested algorithm is a config error; unused broken file is only a warning | `test_requesting_the_broken_algorithm_itself_is_a_config_error`, `test_broken_unused_user_file_does_not_block_planning` | PASS |
| 17 | (carry-over) YAML loaded with `yaml.safe_load` only | `test_yaml_loader_is_safe_load_only` | PASS |

No acceptance criterion from the card or §8 T14 is uncovered.

## Full suite result

`1053 passed` (`pytest -q`, 12.19s), `ruff check` and `ruff format --check`
both clean, on commit `aa3c2bb` in the worktree checked out from
`origin/feat/t14-config-plan`.

## CI (exact head `aa3c2bbc27fc2ee6bae06718316b64b8cd1f8877`)

`gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=<sha>"` →
run id `46472661785`, workflow `CI`, conclusion `success`. Jobs
(`gh api .../runs/46472661785/jobs`):

| Job | Conclusion |
|---|---|
| lint | success |
| test (3.11) | success |
| test (3.13) | success |
| ci | success |

All four required checks are green on the exact PR head.

## Handoff accuracy

The developer's `TEST_HANDOFF.md` and `OWNER_GUIDE.md` claims (test counts,
file list, "no execution yet", CI run id) were all independently reproduced
and found accurate. One minor, non-blocking observation: the PR body (as
returned by `gh pr view 16`) contains the `OWNER_GUIDE.md` text rather than
the `TEST_HANDOFF.md` text; this does not affect correctness since both
documents' factual claims match the exact head, but a future PR could prefer
putting the tester-facing handoff in the PR body if that is the intended
convention.

## Verdict

Approve. All acceptance criteria are covered by passing, non-vacuous tests;
the implementation matches §3.10/§3.12 and the T13 carry-over notes; no
frozen files were touched; CI is green on the exact head.

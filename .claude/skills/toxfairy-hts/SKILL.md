---
name: toxfairy-hts
description: Work with the toxfairy library - the HTS data container, the readers (plain and template-based), the normalization/dose-response/TOX5 scoring classes, and the NeXus export. Use when reading or changing anything under toxfairy/src/toxfairy, when a widget or pipeline task calls into it, when running its tests, or when an import of it fails.
---

# The toxfairy library

Installed from `toxfairy/` as an editable package (`-e toxfairy` in `environment.yml`,
`-e ../toxfairy` in `toxfairy_workflow/environment.yml`). Source layout is `src/`-style:
`toxfairy/src/toxfairy/{endpoints,calculations,misc}`.

**The package was renamed from `TOX5` to `toxfairy`, and the rename was never finished.**
`from TOX5....` imports are dead — the package does not exist, and several of the modules they
name (`calculations/casp_normalization`, `ctg_normalization`, `dapi_normalization`,
`ohg_h2ax_normalization`) were merged into `cell_viability_normalization` and
`dna_damage_normalization`. Anything importing `TOX5` fails at import:
the whole of `toxfairy/test/` and `fairification/tasks/hts2ambit_norm.py`. `TOX5` survives as a
legitimate *class* name in `toxfairy/src/toxfairy/calculations/tox5.py` — do not rename that.
`toxfairy/examples_with_code/usage.py` is the up-to-date import example.

## HTS: the data container

`toxfairy/src/toxfairy/endpoints/hts_data_container.py` — a dataclass carrying one endpoint's
data through the whole chain. Everything else mutates it in place.

```python
from toxfairy.endpoints.hts_data_container import HTS
ctg = HTS('ctg')          # endpoint is upper-cased in __post_init__ -> 'CTG'
```

- Fields: `endpoint`, `serum_used`, `assay_type` (**only** `"imaging"`, `"viability"` or `None`
  — any other value raises), and five frames: `raw_data_df`, `normalized_df`, `mean_df`,
  `median_df`, `dose_response_df`.
- `metadata` (dict keyed by material/sample column name) and `water_keys` (the control columns)
  are properties: **reading either one re-syncs it against `raw_data_df`'s columns from
  position 3 onward**, dropping entries whose column is gone (it returns early while
  `raw_data_df`, `_metadata` or `_water_keys` is still empty). So a read is not free of side
  effects, and the first three columns (`cells`, `replicates`, `time`) are structural — code
  that reorders or drops them silently empties the metadata.
- `filtrate_data(df, materials=..., cells=...)` returns nothing in any branch. It first narrows
  `self.metadata`, then dispatches on **object identity** (`df is self.raw_data_df`, ...) to
  decide which attribute to filter and write back. Pass the container's own attribute, never a
  copy or a slice: with a copy the frame is left untouched but the metadata is still narrowed,
  which is worse than a no-op.

## The chain, in order

Order matters: each step reads what the previous one wrote into the container.

1. **Metadata** — `MetaDataReader(annot_data, container)` (plain annotation file) or
   `MetaDataReaderTmp(template, container)` (HTS metadata template workbook), then
   `.read_meta_data()`. Optional dose recalculation:
   `recalculate_dose_from_cell_growth(well_volume, cell_growth_area)`,
   `recalculate_dose_from_sbet(well_volume, cell_growth_area)` (SBET values come from the
   template's Materials sheet), `recalculate_dose_from_cell_delivered_dose()`.
2. **Raw data** — `DataReader(raw_data_path, container, sheet=None)` or
   `DataReaderTmp(template, directory, container)`
   (`endpoints/reader.py`, `endpoints/reader_from_tmp.py`). **The two `read_data` signatures
   differ**: `DataReaderTmp.read_data()` takes nothing, while `DataReader.read_data(value)`
   needs the path *again* — it only dispatches on `value` being a workbook or a directory and
   then calls `read_data_excel()` / `read_data_csv()` / `read_data_txt()`, which read the path
   given to the constructor. Pass the same path twice, or call the specific reader directly.
   Result → `raw_data_df`.
3. **Normalization** — one class per assay family, constructed with the container
   (`BasicNormalization(container)`), but **only some of the names below are bound methods**;
   the rest are `@staticmethod` helpers taking a frame or a row, and `percent_of_media_control`
   / `subtract_median_0h` are *decorators*, not steps. Follow the call style in
   `toxfairy/examples_with_code/usage.py` rather than inventing one — e.g.
   `norm.remove_outliers_by_quantiles()` (no argument) but
   `norm.percentage_effect_from_median_control(container.normalized_df)` (frame in).
   - `BasicNormalization`: `remove_outliers_by_quantiles`, `calc_blank_sd`, `calc_mean_median`
     (bound methods, no argument); `percentage_effect_from_median_control`,
     `percentage_of_median_control` (`@staticmethod` wrapped by `@percent_of_media_control`, so
     the row function you read is called with the **frame** and mutates it in place, dropping
     the `median control` column it consumed).
   - `CellViabilityNormalization`: `normalize_data_to_cell_count(*mean_dfs)` (method);
     `subtract_blank`, `subtract_blank_as_percent` (static, wrapped by `@subtract_median_0h`,
     called with the frame — the wrapper also drops the `0H` rows).
   - `DNADamageNormalization`: `clean_dna_raw` (method); `correct_from_dapi`, `correct_dapi`
     (static, frame in) — DAPI correction needs the DAPI endpoint's frames, so build that
     container first.
   Finish with `calc_mean_median()` → `mean_df`, `median_df`.
4. **Dose response** — `DoseResponse(container)`: `calc_p_values`, `calc_2_3_sd_of_blanks`,
   `clean_data_for_auc`, `calc_auc`, `first_significant`, `max_effect`,
   `dose_response_parameters` → `dose_response_df`.
5. **Scoring** — `TOX5(data, cell, manual_names=None, manual_slices=None)`:
   `transform_data`, `generate_auto_slices('by_time_endpoint')`, `add_weight`,
   `calculate_tox5_scores`, `calc_ci`/`calc_ci_slices` (bootstrap, `n_boot=1000`,
   `ci_level=0.95`). Results come off read-only properties (`tox5_scores`, `ci_scores`,
   `ci_ranks`, `results_ci_df`, `transformed_data`).
   `calculations/topsis_ranking.py:topsis_scoring(df)` is the alternative ranking, used by the
   TOX5 flow.
6. **Export and plots** — `misc/hts2nexus.py` (`pynanomapper`): `hts2df(raw_data_df, metadata,
   endpoint, result_type)` melts a frame, `htsdf2ambit(result_df, endpoint, ...)` builds the
   AMBIT records, `add_to_nxs(nxs_file, substance_owner, data_provider, melted_dfs_dict)` writes
   the NeXus file. `misc/utils.py` has `annotate_data`, `generate_annotation_file`,
   `plot_tox_rank_pie`, `plot_tox_rank_pie_interactive`, `plot_ranked_material`, `h_clustering`;
   `misc/pvclust.py` has `PvClust` and `HierarchicalClusteringClusters`.

## Only TOX5 needs R (changed 2026-12-24)

The rpy2 bootstrap used to sit in `calculations/__init__.py` and therefore ran on import of
**any** module in that subpackage: it set `R_HOME` from `CONDA_PREFIX` on Windows, called
`importr("base")`, picked a CRAN mirror and **installed R packages if missing** (`BiocManager`,
`S4Vectors`, `car`, `toxpiR`). So `from toxfairy.calculations.dose_response import DoseResponse`
needed conda, R and a network connection — the "first run downloads R libraries" note in the
root README — even though normalization and dose response contain no R at all.

It now lives at the top of `calculations/tox5.py`, the only module whose R snippets need
`toxpiR` attached (`TxpSlice`, `TxpModel`). `calculations/__init__.py` is deliberately empty.
Consequences:

- `cell_viability_normalization`, `dna_damage_normalization` and `dose_response` import with no
  R anywhere. This is what lets `fairification` run on uv on a machine with no conda — measured:
  all five endpoints (ctg, dapi, casp, h2ax, 8ohg) parse and normalize.
- `TOX5` still needs R, and there is none on this machine, so TOX5 scoring cannot run here.
  `PvClust` (`misc/pvclust.py`) calls `pvclust` through rpy2 and has the same requirement; its
  bootstrap was never in `calculations/`.
- `orange3_toxfairy/__init__.py` pops `R_HOME` from the environment before any of this, so the
  value derived from `CONDA_PREFIX` is the one in force. Neither file says why; state the
  mechanism, not a motive.
- `toxfairy/setup.py` still pins `rpy2~=3.5.0` as a hard dependency, and rpy2 has no Windows
  wheel. That is why `fairification` puts `toxfairy/src` on `PYTHONPATH` instead of installing
  the package.

## Tests

`toxfairy/test/` is `unittest` (not pytest): `TestCase` subclasses, a fresh `HTS` built in
`setUp`, expected frames checked with `assert_frame_equal` against CSVs in `test/test_data/`.
Relative paths like `./test_data/annotation.xlsx` mean **they only run from inside
`toxfairy/test/`**:

```bash
cd toxfairy/test && python -m unittest discover
```

They currently fail at import with `ModuleNotFoundError: No module named 'TOX5'`, and a rename
is **not** enough to revive them: they also construct `CTGNormalization`, `CaspNormalization`,
`DapiNormalization` and `OHGH2AXNormalization`, four classes consolidated away into
`CellViabilityNormalization` / `DNADamageNormalization`, with different constructor arguments
(`CaspNormalization(data, ctg_mean_df, dapi_mean_df)` became `CellViabilityNormalization(data)`
plus a separate `normalize_data_to_cell_count(ctg_mean_df, dapi_mean_df)` call). Reviving them
means rewriting the calls against the current API and then finding out whether the expected CSVs
in `test_data/` still match.

Do not report a green suite without showing the command output, and never delete a test to make
the suite green.

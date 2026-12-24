---
name: ploomber-pipeline
description: Run, debug or extend a Ploomber pipeline in this repo (toxfairy_workflow, fairification, in-vitro2in-vivo_workflow, selfsupervised). Use before any `ploomber build`/`status`/`plot`, before editing a pipeline*.yaml or env*.yaml, and when a task fails, a product is missing or stale, or a grid combination did not run. Covers the per-directory environments, the entry-point to env-file pairing, `{{env}}` vs `[[grid]]`, overrides and partial builds.
---

# Running the pipelines

Four independent Ploomber projects live in subdirectories. **Each has its own interpreter and
its own `pipeline*.yaml`. There is no pipeline at the repository root — never run `ploomber`
there.**

| Directory | Environment | Entry points |
|---|---|---|
| `in-vitro2in-vivo_workflow/` | **uv** — `pyproject.toml` (PEP 621) + `uv.lock`, `.venv/` in the directory, Python 3.11 via `.python-version` | `pipeline.yaml`, `pipeline.new.yaml`, `pipeline.area.yaml`, `pipeline.viability.yaml`, `pipeline.aop.yaml` |
| `selfsupervised/` | Poetry, `.venv/` in the directory; torch installed separately (see its README) | `pipeline.ss.yaml` |
| `toxfairy_workflow/` | Conda env `toxfairy-ploomber` (`environment.yml`), installs `-e ../toxfairy` | `pipeline.yaml` |
| `fairification/` | **uv** — `pyproject.toml` + `uv.lock`, Python 3.12 via `.python-version`. toxfairy is *not* installed (its `setup.py` pins rpy2, no Windows wheel): run with `PYTHONPATH=<repo>/toxfairy/src` | `pipeline.yaml` |

`in-vitro2in-vivo_workflow` is the focus of current work and the first directory on uv
(migrated 2026-12-24): `uv sync` to build the environment, `uv run ploomber ...` to use it.
Its `poetry.lock` and `environtment.yml` (conda, filename typo included) are superseded
leftovers — do not resurrect them, and do not run `poetry` in that directory.
`selfsupervised/` is still Poetry: `poetry run ploomber ...`, or `.venv/Scripts/ploomber.exe`.
Conda directories: `conda activate toxfairy-ploomber` first.

**The numeric stack is pinned with `==` in the uv project** (`scikit-learn`, `xgboost`, `numpy`,
`scipy`, `pandas`, `umap-learn`, `llvmlite`) to the versions the existing products were built
with; a free resolution jumps xgboost to 3.x and scikit-learn to 1.10 and would quietly change
every metric. Treat a bump as an experiment: change the pin, rebuild the affected tasks, compare
metrics, and only then keep it.

Also note: as of 2026-12-24 **no conda installation is on PATH on this machine**, so nothing in
`toxfairy_workflow`, `fairification` or `orange3_toxfairy` can be run here — report those as
unverified rather than implying a check happened.

## The entry point picks the env file

Ploomber pairs `pipeline.<name>.yaml` with `env.<name>.yaml`, and **falls back to `env.yaml`
when `env.<name>.yaml` does not exist**
(`ploomber/util/default.py:path_to_env_from_spec`). So:

- `pipeline.area.yaml` → `env.area.yaml`
- `pipeline.viability.yaml` → `env.viability.yaml`
- `pipeline.aop.yaml` → `env.aop.yaml`
- `pipeline.new.yaml` → **`env.yaml`** (there is no `env.new.yaml`)
- `pipeline.ss.yaml` → `env.ss.yaml`

`PLOOMBER_ENV_FILENAME` overrides the choice. A `pipeline.yaml` in the working directory is the
default entry point, so always pass `-e` explicitly for any other one:

```bash
cd in-vitro2in-vivo_workflow
uv run ploomber status -e pipeline.new.yaml
uv run ploomber build  -e pipeline.new.yaml --log-file build.log
```

Builds are slow (grids expand to dozens of model fits). Run them in the background with
`--log-file` and read the log, or delegate to the `pipeline-runner` agent.

## env*.yaml is local, private and NOT gitignored

`env_example.yaml` is the checked-in template; the real `env*.yaml` holds the owner's absolute
paths (`folder_output`, `in_vitro_folder`, `in_vivo_folder`, `viability_folder`, `aop_file`)
plus the analysis switches (`missingvals`, `nan_treatement`, `power_transform`, `standardized`,
`pca_variance_threshold`, `umap_n_components`, `dataset`, the `in_vitro_*`/`in_vivo_*`
selectors).

**`env_example.yaml` is meant to be copied to `env.yaml`** — that is how a workflow directory
without one is set up. Ploomber has no command for it (`scaffold` creates a whole new project);
it is a plain file copy, after which the paths in it have to point at this machine's data. The
copy is **the owner's call**: ask, do not do it unprompted.

- **Do not edit or create an `env*.yaml` on your own initiative.** It is the owner's machine
  configuration. If a key is missing, say which, and update `env_example.yaml` instead.
- **`--env--<key>` flags only exist when an env file does.** Ploomber builds them from the
  resolved env's keys, so with no `env.yaml` present `ploomber build --env--x y` fails with
  `unrecognized arguments` and there is no way to supply a value on the command line.
  `ploomber status` never accepts them — only `build` does.
- `env.yaml` and `env.*.yaml` are gitignored (added 2026-12-24); `env_example.yaml` is the
  tracked template. Still never `git add -A` here — stage named files only.
  (`selfsupervised/env.ss.yaml` was committed before that rule and stays tracked with absolute
  paths; leave that to the owner.)
- For a one-off change use a CLI override instead of editing the file. Every env key becomes a
  flag: `--env--folder_output <path>`, `--env--dataset xlag_y`, `--env--missingvals drop`.
  `ploomber build --help` lists the flags for the resolved env file.

In `in-vitro2in-vivo_workflow` and `selfsupervised`, `folder_output` points **outside the
repository** (a `D:\nina\DATA\HARMLESS\...` tree): products are not in the working tree, so never
delete or clean that tree, and read them through the `product-inspector` agent. In
`toxfairy_workflow` it is repo-relative (`folder_output: "products"` in `env_example.yaml`) and
notebooks land in `products/` beside the pipeline — check which before assuming.

`env.aop.yaml` holds Solr credentials (`solr_url`, `solr_user`, `solr_pass`, `solr_query`).
Never print, copy or commit its values. (It is now covered by `.gitignore`.)

## Two placeholder syntaxes — do not mix them up

- `{{key}}` — resolved from the env file at load time. Valid in `product` paths and in `params`.
- `[[key]]` — a **grid** value, substituted per expanded task. Valid in `name` and in `product`
  paths. A grid task must declare a `name` containing every `[[key]]`, or the expansions
  collide.

```yaml
  - source: tasks/cluster.py
    name: "cluster-[[cluster_method]]"
    product:
      nb:   "{{folder_output}}/cluster/notebook_[[cluster_method]].ipynb"
      data: "{{folder_output}}/cluster/cluster-[[cluster_method]]"
    grid:
      cluster_method: ["spectral", "kmeans", "agglomerative"]
    params:
      min_cluster_size: 10
      dataset: "x"
```

## Traps seen in this repo

1. **Duplicate `params:` key.** YAML keeps only the last one, silently dropping the earlier
   params — the task then runs with `None` for them. After editing any `pipeline*.yaml`, check
   for repeated keys inside one task entry before building.
2. **Double slashes** (`{{folder_output}}//[[cell]]//...`) are deliberate in the existing grids;
   leave them, they collapse harmlessly, and changing them re-keys every product path so
   everything rebuilds.
3. A commented-out `grid` value is how alternatives are parked. Do not "clean up" those
   comments — they are the record of what has been run.
4. Changing a `product` path or a `params` value invalidates Ploomber's status for that task and
   everything downstream. Before a large rename, run `ploomber status` and say how many tasks
   will rebuild.
5. **`filtrate_by_material` / `filtrate_by_cells` are KEEP lists, not drop lists.**
   `HTS.filtrate_data` (`toxfairy/src/toxfairy/endpoints/hts_data_container.py:61`) retains only
   wells whose material is in the list, plus `water_keys`. The name reads like "filter out", and
   `fairification/env_example.yaml` ships two material names that match nothing in the screens
   5-8 data, so an unmodified copy of it yields exactly one "material" — the vehicle control
   `0.05% BSA water, 30ul EtOH`, 24 wells, one concentration. It also narrows `self.metadata` as
   a side effect, so the loss shows up everywhere downstream. Pass
   `--env--filtrate_by_material ""` to keep everything.
6. **The normalization path no longer needs R** (changed 2026-12-24). The rpy2 bootstrap moved
   from `toxfairy/calculations/__init__.py` into `calculations/tox5.py`, so importing
   `cell_viability_normalization`, `dna_damage_normalization` or `dose_response` costs nothing.
   Only TOX5 scoring needs R, and there is no R on this machine.

## Before proposing a change to a pipeline or a parameter

The analysis choices here are the project owner's decisions. Ask the walk first
(`consult-walk`), propose rather than apply, and record a ruling with `record-decision`.

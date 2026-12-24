---
name: pipeline-task
description: Write or edit a Ploomber task module under a workflow's tasks/ directory in this repo (preprocessing.py, cluster.py, scikit_pipe.py, vae/*.py, hts2ambit_norm.py, ...). Use when adding a step to a pipeline, changing what a task reads or writes, or fixing a task that failed at build time. Covers the parameters cell, the injected `upstream`/`product` globals, and why these files are not ordinary scripts.
---

# Writing a task module

A task under `tasks/` is a **percent/light-format script that Ploomber executes as a notebook**.
It is not a module and not a CLI script: there is no `if __name__ == "__main__"`, no `main()`,
no `argparse`. Everything runs top to bottom at import, with values injected.

## The parameters cell

The first cell declares every injected name and is tagged `parameters`. Ploomber replaces it
with an injected cell at build time.

```python
# + tags=["parameters"]
upstream = ["preprocessing"]   # list of task names this one depends on; [] if none
product = None                 # dict, keyed exactly as in pipeline.yaml
missingvals = None             # one entry per key in the task's `params:`
n_neighbors = None
# -
```

Rules:

- **`upstream` is the dependency declaration.** Ploomber builds the graph from this list, not
  from the YAML. Adding a read from another task's output without listing it here gives a task
  that reads a stale or absent file.
- Every name used later must appear in this cell with a `None`/`[]` default, and every key in
  the task's `params:` must have a matching name here. Mismatches are a frequent cause of a task
  that runs on `None` instead of failing loudly — after editing either side, check the injected
  cell of the product notebook (or `ploomber task <name> --source`) and confirm the value
  actually arrived, rather than assuming the build would have caught it.
- Keep the `# + tags=["parameters"]` / `# -` markers exactly. Do not reformat or reorder that
  cell, and never hand-edit an *executed* product notebook.

## Reading and writing

```python
from pathlib import Path
import pandas as pd

in_vitro_df = pd.read_excel(upstream["preprocessing"]["x"])    # upstream[task][product key]

df.to_excel(product["data"], index=False)
```

- `upstream["<task name>"]["<product key>"]` is a path string. For a grid task the name is the
  expanded one (`"cluster-kmeans"`), not the source file.
- **Write every product declared in the YAML**, including the ones you did not change; a task
  that skips a declared product is reported as failed. Conversely, do not write a file that is
  not declared — Ploomber will not track it and the next build will not know it is stale.
- The `nb` product is the executed notebook. Ploomber writes it; do not touch it.
- **Parent directories of File products are created by Ploomber**
  (`ploomber/tasks/abc.py:_ensure_file_parents_exist`), so most tasks have no `mkdir` at all.
  What you *do* have to create yourself is a product that is itself a **directory** you write
  several files into — `Path(product["data"]).mkdir(parents=True, exist_ok=True)`, as in
  `cluster.py:23`. Some tasks also call `Path(product["nb"]).parent.mkdir(...)` defensively;
  harmless, not required.

## Shared helpers

`in-vitro2in-vivo_workflow/tasks/utils.py` holds the helpers the tasks share (`preprocess`,
`get_material_id`, `get_clusters_range`, ...) and is imported as **`from tasks.utils import
preprocess`** — a package-style import that only resolves when the workflow directory is the
working directory, which is how Ploomber runs them. Keep that import form; `from .utils import`
and `from utils import` both break the build. Put a new helper there rather than duplicating it
across tasks.

## Style of the existing tasks

- Plotting: **a figure that has to survive the run is saved to a declared `product` path** with
  `plt.savefig(...)`. `plt.show()` is fine and common here (`cluster.py`, `models.py`,
  `models_intervals.py`, `vis_cluster.py`, `vae_latent_analysis.py`) — under the notebook kernel
  it renders into the product notebook instead of blocking. What does block is real interaction:
  no `input()`, no `%matplotlib` widget backends, no `plt.pause` loops.
- Print statements are the normal way to leave a record; they land in the product notebook. Take
  out shape-debug prints once a problem is fixed, rather than leaving them in a hot loop.
- Randomness: pass a fixed `random_state` from `params`. A number that cannot be reproduced
  from the committed pipeline plus env file is not reportable.
- `toxfairy` is imported as `from toxfairy.endpoints...` / `from toxfairy.calculations...`.
  **Any `from TOX5....` import is a leftover of the old package name and is broken** — see the
  `toxfairy-hts` skill.

## Wiring it into the pipeline

Add the entry to the right `pipeline*.yaml` (see the `ploomber-pipeline` skill for which):
`source`, `product` (one key per output), optional `name` and `grid`, optional `params`. Then:

```bash
# in-vitro2in-vivo_workflow is on uv; selfsupervised still uses `poetry run`
uv run ploomber status -e <entry point>     # the new task must appear, with the right upstream
uv run ploomber build  -e <entry point> --partially <task name>
```

Build the new task alone with `--partially` before any full build.

## Never

- Never reach for data by absolute path inside a task. Paths come from `params` (fed by
  `{{env}}` keys) or from `upstream`.
- Never write outside `product` — no side outputs, no `tmp/` dumps.
  (`in-vitro2in-vivo_workflow/tmp/` holds untracked `df_*.png` strays from such a task, and
  `lib/` there is pyvis boilerplate that `.gitignore`'s `lib/` rule hides. A repo-relative
  `products/...` path *is* deliberate in `toxfairy_workflow/pipeline.yaml` and
  `pipeline.aop.yaml`, where notebooks land in the working directory.)
- Never add a transient `python -c` check for a number the task should report; make it part of
  the task and read it out of the product.

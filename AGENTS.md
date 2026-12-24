# Rules for agents in orange3-toxfairy-2025

<!-- sciwalk -->
## The walk

This project records its decisions in `docs/WALK.json`. See the skills `consult-walk` and
`record-decision`, and `D:/nina/src/git_idea/sciwalk/docs/model.md`.

- **Ask the walk before proposing.** The hooks do it on every message; by hand it is
  `uv run --project "D:/nina/src/git_idea/sciwalk" sciwalk ask docs/WALK.json "<the question>"`.
- **A proposal is not a decision.** Your suggestion is an alternative until the project
  owner decides. Record it with `record-decision` when they do.
- **Never invent a reason, a decider or a date.** Leave it out; `sciwalk missing` will list
  it, and `sciwalk fill` supplies it later. A reason of your own says so in `note`.
- **Never change or remove what the walk already contains.** A change of mind is a new
  decision result that replaces the old one.
- **Something only there for comparison is a benchmark**, and gets no verdict.

## What is in this repository

Five independent parts, each with its own environment. Read the skill before working in one.

| Part | What it is | Skill |
|---|---|---|
| `toxfairy/` | the library: `HTS` container, readers, normalization, dose response, TOX5 scoring, NeXus export | `toxfairy-hts` |
| `orange3_toxfairy/` + `orange_examples_workflows/` | the Orange3 add-on (`ow_*.py` widgets, `.ows` examples) | `orange-widget` |
| `toxfairy_workflow/` | Ploomber pipeline over the library (conda env `toxfairy-ploomber`, not installed on this machine) | `ploomber-pipeline`, `pipeline-task` |
| `fairification/` | Ploomber pipeline: HARMLESS plates → normalization → the AMBIT model. On **uv** (Python 3.12), toxfairy via `PYTHONPATH`, no R | `ploomber-pipeline`, `pipeline-task` |
| `in-vitro2in-vivo_workflow/` | Ploomber pipeline, in vitro → in vivo modelling — **the current focus**, and the first part on **uv** (`uv sync`, `uv run ploomber ...`) | `ploomber-pipeline`, `pipeline-task` |
| `selfsupervised/` | Ploomber pipeline, VAE over the same features (Poetry `.venv/`, torch installed by hand) | `ploomber-pipeline`, `pipeline-task` |

## Agents for this repository

- `pipeline-runner` — every `ploomber build`/`status`/`plot`. Build logs and product notebooks
  are enormous; they do not belong in the main context.
- `product-inspector` — reading built products (`.ipynb`, `.xlsx`, `.csv`, `.png`) under
  `folder_output`.
- `nexus-inspector` — what is inside a `.nxs` or a pickled AMBIT model: substances, protocol
  categories, `EffectArray` endpointtypes, signal shapes, axis names. A HARMLESS `.nxs` is
  hundreds of megabytes; never open one in the main context.
- `bmd-runner` — `pyambit.bmd` over an AMBIT model. It reports every benchmark concentration
  with its censored fraction, control route and interval width, because a BMD without those
  is not a result.

Reports go to `.scratch/agent-reports/` (gitignored).

## Data, paths and secrets

- `env*.yaml` holds the owner's local absolute data paths, and `env.aop.yaml` holds Solr
  credentials. Never create, edit or print one. `env.yaml`/`env.*.yaml` are gitignored and
  `env_example.yaml` is the tracked template — still never `git add -A`, stage named files only.
- `folder_output` points outside the repository for `in-vitro2in-vivo_workflow` and
  `selfsupervised`. Products are never deleted or "cleaned".
- The numeric stack of `in-vitro2in-vivo_workflow` is `==` pinned so uv reproduces the
  environment its products were built with. Never bump a pin as a side effect of another task.
- The input data (HARMLESS in vitro/in vivo workbooks) is not in this repository and is not
  public. Do not copy values out of it into commits, reports or anything sent off the machine.

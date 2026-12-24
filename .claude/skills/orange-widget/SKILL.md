---
name: orange-widget
description: Add or change an Orange3 widget in orange3_toxfairy/ (ow_*.py), its inputs/outputs, settings, icon or registration. Use for anything shown on the Orange canvas, for the .ows example workflows, and when a widget fails to appear or a signal does not reach the next widget.
---

# Orange3 widgets in this add-on

Package `orange3_toxfairy/`, registered through `setup.py`:
`ENTRY_POINTS = {'orange.widgets': ['ToxFAIRy = orange3_toxfairy']}`. The category's name, icon
and colour come from `orange3_toxfairy/__init__.py` (`NAME`, `DESCRIPTION`, `BACKGROUND`,
`ICON`). That file also does `environ.pop('R_HOME', None)` before anything imports `rpy2`. The
code gives no reason for it and neither should you — keep it first in the module and do not
"clean it up".

One widget per `ow_*.py`, class subclassing `OWWidget`. Run the canvas with `orange-canvas`
inside the `orange3-toxfairy` conda environment; the `.ows` files in
`orange_examples_workflows/` are the working examples.

## The skeleton

Illustrative — a composite of the real widgets, not a copy of one:

```python
from Orange.widgets.widget import OWWidget, Input, Output, Msg
from Orange.widgets import gui
from Orange.widgets.settings import Setting
import Orange.data

class MyToxFairyWidget(OWWidget):
    name = "HTS preprocess"             # the canvas label
    description = "..."
    icon = "icons/print.svg"
    priority = 10
    want_main_area = False               # False = controlArea only

    class Inputs:
        data_container = Input("Data dictionary", dict, auto_summary=False)

    class Outputs:
        data_container_output = Output("Data dictionary", dict, auto_summary=False)

    endpoint = Setting('', schema_only=True)

    class Error(OWWidget.Error):
        no_datafiles_error = Msg("Please, load files with data")
        file_dont_exist = Msg('Error: {}')

    @Inputs.data_container
    def set_data_container(self, data_container):
        ...

    def commit(self):
        self.Outputs.data_container_output.send(self.data_container_copy)
```

Conventions that are load-bearing here:

- **The signal between ToxFAIRy widgets is a plain `dict`, `{endpoint: HTS}`** — endpoint string
  (upper case) to an `HTS` container (see the `toxfairy-hts` skill). Declare it as
  `Input("Data dictionary", dict, auto_summary=False)` / the matching `Output`.
  **Every non-`Table` signal in this add-on passes `auto_summary=False`** (Orange's automatic
  signal summary only handles its own types); copy that for any new `dict` signal.
  Keep the signal *names* ("Data dictionary", "Tox5-scores", "ci_4slices") stable —
  the saved `.ows` workflows bind links by name, and renaming one breaks every example file.
- Data crossing to stock Orange widgets is converted at the boundary with
  `Orange.data.table_from_frame(df, force_nominal=True)` and sent as `Orange.data.Table`.
- An input handler is a method decorated with `@Inputs.<field>`; it must tolerate `None`
  (the link being removed). Outputs go out through `self.Outputs.<field>.send(...)`, and
  `send(None)` when there is nothing valid — never leave the downstream widget holding stale data.
- `Setting(..., schema_only=True)` is the dominant form, so values are saved with the workflow
  but not as a global default. Match it for new settings. (`ow_preprocess_new.py:28-29` has two
  plain `Setting([])`/`Setting(0)`; that is the exception, not a pattern to copy.)
- User-facing problems go through the nested `Error`/`Warning` classes with `Msg` templates, not
  `print` and not exceptions. `UserAdviceMessages` carries the long "how to enter endpoints"
  guidance.
- **Mutating an input is a bug.** The dict and its `HTS` objects are shared with the upstream
  widget, and the toxfairy normalizers mutate the container in place. The four widgets that
  process a container (`ow_combine_data`, `ow_filtrate_hts_data`, `ow_hts2nexus`,
  `ow_preprocess_new`) work on a `data_container_copy`; the others only read. Copy before
  processing.

## Icons

Every widget declares `icon = "icons/print.svg"`, but `orange3_toxfairy/icons/` contains only
`DataSamplerA.svg`, `category_test.svg`, `multifiles.svg`, `test.svg` — **`print.svg` does not
exist**, so all widgets fall back to Orange's default icon. When adding a widget, either add the
SVG to `icons/` (it is shipped by `PACKAGE_DATA`) or point at one that is actually there; do not
copy the broken path onward without saying so.

## Checks

There are no widget tests in this repo, and the `orange3-toxfairy` conda environment is not
always present on the machine (as of 2026-12-24 no conda installation is on PATH here, so
nothing in `orange3_toxfairy/` can be imported or run). Before claiming a widget change works:

- import it (`python -c "import orange3_toxfairy.ow_<name>"` **inside the conda env**) to catch
  syntax and signal-declaration errors;
- launch `orange-canvas` and load the relevant `.ows` only if asked, and say the check was manual.

If the environment is missing, say the change is unverified rather than implying it was tested.
Do not try to pip-install Orange or R to work around it.

Never edit a `.ows` file by hand to make a link fit a renamed signal; change the code back
instead.

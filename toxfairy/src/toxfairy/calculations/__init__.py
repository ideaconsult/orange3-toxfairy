"""Calculations: normalization, dose response and TOX5 scoring.

Deliberately empty. The R/rpy2 bootstrap that used to live here (setting
``R_HOME``, attaching ``base``/``utils`` and installing BiocManager,
S4Vectors, car and toxpiR) now lives in :mod:`toxfairy.calculations.tox5`,
the only module that needs R.

It ran on import of *any* module in this package, so normalization and dose
response - which contain no R at all - could not be imported without a
working R installation, and on Windows without ``CONDA_PREFIX`` set.
"""

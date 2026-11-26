"""Finite binary constraint models, search and propagation."""

from csp import csp
from csp import solver

CSP = csp.CSP
Stats = solver.Stats
AC3Result = solver.AC3Result
backtrack = solver.backtrack
ac3 = solver.ac3
CONFIGS = solver.CONFIGS

__all__ = ["CSP", "Stats", "AC3Result", "backtrack", "ac3", "CONFIGS"]

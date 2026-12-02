"""Per-unit, tamper-evident records of where factory manufacturing steps were performed.

A test or programming station writes one record per unit per step as a side effect of
its normal work. The records are hash-chained per station, and a coverage report checks
them against a cited catalog of which steps a rule requires to happen in the United
States.
"""

__version__ = "0.1.0"
TOOL = f"factory-step-ledger {__version__}"

__all__ = ["TOOL", "__version__"]

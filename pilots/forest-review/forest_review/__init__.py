"""Multidisciplinary forest review pilot (ECO-AG-001).

A local, file-based harness for testing whether independent reviewers with different
responsibilities find consequential errors that a single generalist misses. It prepares
reviewer packets, validates returned responses, reconciles findings claim by claim and writes
reports. It never calls a model, a network service or another agent.
"""

from pathlib import Path

PILOT_VERSION = "0.2.0"
HOME = Path(__file__).resolve().parent.parent  # pilots/forest-review

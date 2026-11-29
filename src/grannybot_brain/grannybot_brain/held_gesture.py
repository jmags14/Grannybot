"""Require a sustained gesture during a single check-in."""
from .brain import HELP, OK


class HeldGesture:
    def __init__(self, hold_s=1.0, max_gap_s=0.8, labels=(HELP, OK)):
        self.hold_s = hold_s
        self.max_gap_s = max_gap_s
        self.labels = labels
        self.label = ""
        self.since = self.last = 0.0

    def update(self, label, now):
        if label not in self.labels:
            label = ""
        if label != self.label or now - self.last > self.max_gap_s:
            self.label, self.since = label, now
        self.last = now
        return label if label and now - self.since >= self.hold_s else None

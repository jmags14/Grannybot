"""Require a sustained gesture during a single check-in."""
from .brain import HELP, OK


class HeldGesture:
    def __init__(self, hold_s=1.0, max_gap_s=0.8, labels=(HELP, OK), blank_grace_s=0.0, minimum_samples=1):
        self.hold_s = hold_s
        self.max_gap_s = max_gap_s
        self.labels = labels
        self.blank_grace_s = blank_grace_s
        self.minimum_samples = minimum_samples
        self.samples = 0
        self.label = ""
        self.since = self.last = 0.0

    def update(self, label, now):
        if label not in self.labels:
            label = ""
        gap = now - self.last
        if not label and self.label and gap < self.blank_grace_s:
            return None
        if label != self.label or gap > self.max_gap_s:
            self.label, self.since, self.samples = label, now, 0
        self.last = now
        self.samples += bool(label)
        if label and self.samples >= self.minimum_samples and now - self.since >= self.hold_s:
            return label
        return None

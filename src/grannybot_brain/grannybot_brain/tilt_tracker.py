"""Bounded feedback control for the camera's vertical framing."""


class TiltTracker:
    def __init__(self, min_pulse, max_pulse, initial_pulse):
        if not 1000 <= min_pulse < max_pulse <= 2000 or not min_pulse <= initial_pulse <= max_pulse:
            raise ValueError("Invalid camera tilt pulse range or starting position")
        self.minimum = min_pulse
        self.maximum = max_pulse
        self.pulse = initial_pulse
        self.last_move = float("-inf")

    def propose(self, target_y, observed_at, now):
        """Positive pulse moves the camera down, lifting the target in the image."""
        if not 0 <= target_y <= 1 or now - observed_at > 0.8 or now - self.last_move < 0.5:
            return None
        error = target_y - 0.48
        if abs(error) < 0.1:
            return None
        delta = max(-35, min(35, round(error * 180)))
        pulse = max(self.minimum, min(self.maximum, self.pulse + delta))
        return pulse if pulse != self.pulse else None

    def moved(self, pulse, now):
        self.pulse, self.last_move = pulse, now

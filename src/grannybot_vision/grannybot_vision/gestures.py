"""Recognize a held response from the single person in the check-in frame."""
from math import hypot

from .paths import model_path


def associated_reply(result, wrists, region, tolerance, thresholds):
    """Accept a supported gesture only when its wrist matches the tracked person."""
    left, top, width, height = region
    replies = set()
    for categories, landmarks in zip(result.gestures, result.hand_landmarks):
        if not categories or not landmarks:
            continue
        category = categories[0]
        if category.score < thresholds.get(category.category_name, float("inf")):
            continue
        hand_wrist = landmarks[0]
        x, y = left + hand_wrist.x * width, top + hand_wrist.y * height
        if min(hypot(x - px, y - py) for px, py in wrists) <= tolerance:
            replies.add(category.category_name)
    if "Open_Palm" in replies:
        return "HELP"
    return "OK" if "Thumb_Up" in replies else ""


class GestureRecognizer:
    def __init__(self, thumbs_up_score=0.55, open_palm_score=0.60):
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision

        scores = (thumbs_up_score, open_palm_score)
        if not all(0 < score <= 1 for score in scores):
            raise ValueError("Gesture confidence thresholds must be greater than zero and at most one")
        self.thresholds = dict(zip(("Thumb_Up", "Open_Palm"), scores))
        self.mp = mp
        self.model = vision.GestureRecognizer.create_from_options(
            vision.GestureRecognizerOptions(
                base_options=BaseOptions(model_asset_path=model_path("gesture_recognizer.task")),
                num_hands=2,
            )
        )

    def recognize_region(self, frame, person, region, tolerance):
        import cv2

        left, top, width, height = region
        crop = frame[top:top + height, left:left + width]
        rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
        image = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=rgb)
        result = self.model.recognize(image)
        return associated_reply(result, person["wrists"], region, tolerance, self.thresholds)

    def detect(self, frame, person):

        if not person or person["person_count"] != 1 or not person["wrists"]:
            return ""
        height, width = frame.shape[:2]
        x1, y1, x2, y2 = person["bbox_px"]
        padding = 0.2 * max(x2 - x1, y2 - y1)
        left, top = int(max(0, x1 - padding)), int(max(0, y1 - padding))
        right, bottom = int(min(width, x2 + padding)), int(min(height, y2 + padding))
        tolerance = max(20.0, 0.12 * max(x2 - x1, y2 - y1))
        if right > left and bottom > top:
            reply = self.recognize_region(frame, person, (left, top, right - left, bottom - top), tolerance)
            if reply:
                return reply
        # The body crop can clip or rescale an outstretched hand. Keep wrist matching
        # even when retrying with the original camera frame.
        return self.recognize_region(frame, person, (0, 0, width, height), tolerance)

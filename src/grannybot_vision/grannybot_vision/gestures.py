"""Recognize a held response from the single person in the check-in frame."""
from math import hypot

from .paths import model_path


class GestureRecognizer:
    def __init__(self):
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision

        self.mp = mp
        self.model = vision.GestureRecognizer.create_from_options(
            vision.GestureRecognizerOptions(
                base_options=BaseOptions(model_asset_path=model_path("gesture_recognizer.task")),
                num_hands=2,
            )
        )

    def detect(self, frame, person):
        import cv2

        if not person or person["person_count"] != 1 or not person["wrists"]:
            return ""
        height, width = frame.shape[:2]
        x1, y1, x2, y2 = person["bbox_px"]
        padding = 0.2 * max(x2 - x1, y2 - y1)
        left, top = int(max(0, x1 - padding)), int(max(0, y1 - padding))
        right, bottom = int(min(width, x2 + padding)), int(min(height, y2 + padding))
        crop = frame[top:bottom, left:right]
        if not crop.size:
            return ""
        rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
        image = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=rgb)
        result = self.model.recognize(image)

        # Match the hand to a visible body wrist. An incidental hand should not clear an alert.
        tolerance = max(20.0, 0.12 * max(x2 - x1, y2 - y1))
        replies = set()
        for categories, landmarks in zip(result.gestures, result.hand_landmarks):
            if not categories or not landmarks or categories[0].score < 0.8:
                continue
            wrist = landmarks[0]
            x, y = left + wrist.x * crop.shape[1], top + wrist.y * crop.shape[0]
            if min(hypot(x - px, y - py) for px, py in person["wrists"]) > tolerance:
                continue
            replies.add(categories[0].category_name)
        if "Open_Palm" in replies:
            return "HELP"
        return "OK" if "Thumb_Up" in replies else ""

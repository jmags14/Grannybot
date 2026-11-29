"""Classify standing stop/resume signals from reliable upper-body landmarks."""


def arm_command(arms):
    if arms is None:
        return ""
    left_shoulder, right_shoulder, left_elbow, right_elbow, left_wrist, right_wrist = arms
    shoulder_x = (left_shoulder[0] + right_shoulder[0]) / 2
    shoulder_y = (left_shoulder[1] + right_shoulder[1]) / 2
    width = abs(left_shoulder[0] - right_shoulder[0])
    if width < 12:
        return ""

    # Sort the anatomical sides into image order while keeping each arm together.
    if left_shoulder[0] > right_shoulder[0]:
        left_elbow, right_elbow = right_elbow, left_elbow
        left_wrist, right_wrist = right_wrist, left_wrist
    elbows_wide = left_elbow[0] < shoulder_x < right_elbow[0]
    if not elbows_wide:
        return ""

    if (left_wrist[0] > shoulder_x + 0.1 * width and
            right_wrist[0] < shoulder_x - 0.1 * width and
            max(left_wrist[1], right_wrist[1]) < shoulder_y + 0.5 * width and
            left_wrist[1] < left_elbow[1] - 0.1 * width and
            right_wrist[1] < right_elbow[1] - 0.1 * width):
        return "STOP"
    if (left_wrist[0] < left_elbow[0] and right_wrist[0] > right_elbow[0] and
            max(left_wrist[1], right_wrist[1]) < shoulder_y - 0.5 * width and
            left_wrist[1] < left_elbow[1] and right_wrist[1] < right_elbow[1]):
        return "RESUME"
    return ""

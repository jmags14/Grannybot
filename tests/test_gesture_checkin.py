from grannybot_brain.brain import APPROACH, CHECK_IN, Brain, BrainConfig
from grannybot_brain.held_gesture import HeldGesture


def test_early_arrival_still_waits_three_seconds():
    movements, checkins = [], []
    brain = Brain(movements.append, lambda: checkins.append(True), lambda *_: None,
                  lambda _: None, cfg=BrainConfig(checkin_delay_s=3))
    brain.on_vision("UPRIGHT", True, 0)
    brain.on_vision("FALLEN", True, 1, "person on floor")
    brain.on_nav_status("ARRIVED", 2)
    brain.tick(3.99)
    assert brain.mode == APPROACH
    assert not checkins
    brain.tick(4)
    assert brain.mode == CHECK_IN
    assert checkins == [True]
    assert movements[-1] == "stop"


def test_parked_fall_does_not_wait_for_navigation():
    movements, checkins = [], []
    brain = Brain(movements.append, lambda: checkins.append(True), lambda *_: None,
                  lambda _: None, cfg=BrainConfig(checkin_delay_s=3, approach_enabled=False))
    brain.on_vision("UPRIGHT", True, 0)
    brain.on_vision("FALLEN", True, 1)
    brain.tick(3.99)
    assert not checkins
    brain.tick(4)
    assert brain.mode == CHECK_IN
    assert "approach" not in movements
    assert checkins == [True]


def test_gesture_must_be_consistent_and_consecutive():
    hold = HeldGesture()
    assert hold.update("OK", 1.0) is None
    assert hold.update("OK", 1.5) is None
    assert hold.update("", 1.6) is None
    assert hold.update("OK", 1.8) is None
    assert hold.update("OK", 2.9) is None
    assert hold.update("HELP", 3.0) is None
    assert hold.update("HELP", 3.5) is None
    assert hold.update("HELP", 4.0) == "HELP"


def test_motion_gestures_distinguish_x_and_y_and_unraised_arms():
    from grannybot_vision.arm_gestures import arm_command

    shoulders = (80, 100), (120, 100)
    crossed = (*shoulders, (75, 125), (125, 125), (115, 88), (85, 88))
    raised = (*shoulders, (65, 80), (135, 80), (52, 65), (148, 65))
    down = (*shoulders, (77, 125), (123, 125), (74, 150), (126, 150))
    assert arm_command(crossed) == "STOP"
    assert arm_command(raised) == "RESUME"
    assert arm_command(down) == ""


def test_pause_stops_approach_and_keeps_checkin_running():
    movements, checkins = [], []
    brain = Brain(movements.append, lambda: checkins.append(True), lambda *_: None,
                  lambda _: None, cfg=BrainConfig(checkin_delay_s=3))
    brain.on_vision("UPRIGHT", True, 0)
    brain.on_vision("FALLEN", True, 1)
    brain.pause_motion(2)
    assert movements[-1] == "stop"
    brain.tick(4)
    assert brain.mode == CHECK_IN
    assert checkins == [True]
    brain.resume_motion()
    assert not brain.motion_paused


def test_sms_only_submission_completes_alert_attempt():
    from grannybot_brain.alert import notification_delivered

    assert notification_delivered({"sms": ["SM123"]})
    assert not notification_delivered({"sms_error": "provider unavailable"})


def test_tilt_tracker_centers_only_fresh_observations_and_respects_range():
    from grannybot_brain.tilt_tracker import TiltTracker

    tilt = TiltTracker(1500, 1650, 1615)
    assert tilt.propose(0.5, 1.0, 1.0) is None
    assert tilt.propose(float("nan"), 1.0, 1.0) is None
    assert tilt.propose(0.9, 1.0, 2.0) is None
    assert tilt.propose(0.9, 2.0, 2.0) == 1650
    tilt.moved(1650, 2.0)
    assert tilt.propose(0.1, 2.2, 2.2) is None
    assert tilt.propose(0.9, 2.6, 2.6) is None
    assert tilt.propose(0.1, 2.6, 2.6) == 1615


def test_lower_gesture_scores_still_require_matching_wrist():
    from types import SimpleNamespace as NS
    from grannybot_vision.gestures import associated_reply

    def classify(name, score, wrists):
        result = NS(gestures=[[NS(category_name=name, score=score)]],
                    hand_landmarks=[[NS(x=0.5, y=0.5)]])
        return associated_reply(result, wrists, (0, 0, 100, 100), 20,
                                {"Thumb_Up": 0.55, "Open_Palm": 0.60})

    assert classify("Thumb_Up", 0.58, [(50, 50)]) == "OK"
    assert classify("Open_Palm", 0.63, [(50, 50)]) == "HELP"
    assert classify("Thumb_Up", 0.9, [(10, 10)]) == ""
    assert classify("Thumb_Up", 0.52, [(50, 50)]) == ""
    assert classify("None", 0.99, [(50, 50)]) == ""


def test_checkin_allows_a_brief_miss_but_requires_multiple_matching_frames():
    hold = HeldGesture(hold_s=1.2, blank_grace_s=0.35, minimum_samples=4)
    assert hold.update("OK", 0.0) is None
    assert hold.update("OK", 0.4) is None
    assert hold.update("", 0.5) is None
    assert hold.update("OK", 0.7) is None
    assert hold.update("OK", 1.25) == "OK"
    assert hold.update("", 1.7) is None
    assert hold.update("OK", 2.8) is None

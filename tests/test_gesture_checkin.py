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

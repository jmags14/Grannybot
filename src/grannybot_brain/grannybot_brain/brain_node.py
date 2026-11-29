"""
brain_node.py — ROS 2 wrapper around brain.Brain.

Subscribes:
  /grannybot/vision/fall_state      std_msgs/String
  /grannybot/vision/person_seen     std_msgs/Bool
  /grannybot/vision/fall_reason     std_msgs/String   why vision thinks she fell (goes in the alert)
  /grannybot/nav/status             std_msgs/String   IDLE | MOVING | ARRIVED | FAILED | LOST
  /grannybot/nav/room               std_msgs/String   e.g. "kitchen"
  /grannybot/hardware/button        std_msgs/Empty    emergency button pressed
Publishes:
  /grannybot/brain/mode             std_msgs/String   PATROL | WATCH | APPROACH | CHECK_IN | ALERT
  /grannybot/nav/command            std_msgs/String   patrol | stop | face | approach | goto:<room>

Parameters:
  no_voice              simulate a reply (legacy test mode)
  gesture_checkin       speak the prompt and accept a camera-based reply
  gesture_timeout_s     time allowed after the spoken prompt
  checkin_delay_s       minimum wait after a confirmed fall
  approach_enabled      command the base to approach when navigation is available
  camera_tilt_id        Hiwonder PWM channel (0 disables tilt)
  camera_tilt_min_pulse and camera_tilt_max_pulse bound automatic tracking
  camera_tilt_initial_pulse is the starting pulse estimate
  fake_checkin_answer   OK | HELP | NO_RESPONSE, used when no_voice is true (testing/sim)
  fake_checkin_delay_s  how long the fake check-in "takes"
  dry_run_alert         print the alert instead of placing a real call (testing/sim)
  log_dir               events are appended to <log_dir>/events.csv (useful for the paper)
"""
import csv
import os
import threading
import time

import rclpy
from rclpy.node import Node
from std_msgs.msg import Bool, Empty, Float32, String

from .alert import send_alert
from .brain import APPROACH, CHECK_IN, NO_RESPONSE, WATCH, Brain, BrainConfig
from .held_gesture import HeldGesture
from .prompt import play_prompt
from .tilt_tracker import TiltTracker
from .paths import load_env


class BrainNode(Node):
    def __init__(self):
        super().__init__("grannybot_brain")
        self.declare_parameter("no_voice", False)
        self.declare_parameter("gesture_checkin", False)
        self.declare_parameter("gesture_timeout_s", 12.0)
        self.declare_parameter("camera_tilt_id", 0)
        self.declare_parameter("camera_tilt_min_pulse", 1500)
        self.declare_parameter("camera_tilt_max_pulse", 1650)
        self.declare_parameter("camera_tilt_initial_pulse", 1500)
        self.declare_parameter("fake_checkin_answer", NO_RESPONSE)
        self.declare_parameter("fake_checkin_delay_s", 5.0)
        self.declare_parameter("dry_run_alert", False)
        self.declare_parameter("log_dir", os.path.expanduser("~/grannybot_logs"))
        for name, default in vars(BrainConfig()).items():
            self.declare_parameter(name, default)
        load_env()
        self.lock = threading.Lock()
        self.no_voice = bool(self.get_parameter("no_voice").value)
        self.fake_answer = str(self.get_parameter("fake_checkin_answer").value).upper()
        self.fake_delay = float(self.get_parameter("fake_checkin_delay_s").value)
        self.dry_run = bool(self.get_parameter("dry_run_alert").value)
        self.motion_hold = HeldGesture(hold_s=2.0, labels=("STOP", "RESUME"))
        self.gesture_checkin = self.get_parameter("gesture_checkin").value and not self.no_voice
        self.gesture_timeout = float(self.get_parameter("gesture_timeout_s").value)
        self.gesture_ready = threading.Event()
        self.gesture_window = None
        self.gesture_result = NO_RESPONSE
        self.gesture_active_pub = self.create_publisher(Bool, "/grannybot/checkin/gesture_active", 10)
        if self.gesture_checkin:
            self.create_subscription(String, "/grannybot/checkin/gesture", self.on_gesture, 1)
            self.create_subscription(String, "/grannybot/vision/motion_gesture", self.on_motion_gesture, 1)
        self.tilt_id = int(self.get_parameter("camera_tilt_id").value)
        self.tilt_pub = None
        self.tilt_target_y = float("nan")
        self.tilt_target_at = float("-inf")
        if self.tilt_id:
            if not 1 <= self.tilt_id <= 255:
                raise ValueError("Invalid camera tilt channel")
            from ros_robot_controller_msgs.msg import SetPWMServoState
            self.tilt_tracker = TiltTracker(
                self.get_parameter("camera_tilt_min_pulse").value,
                self.get_parameter("camera_tilt_max_pulse").value,
                self.get_parameter("camera_tilt_initial_pulse").value,
            )
            self.tilt_pub = self.create_publisher(
                SetPWMServoState, "/ros_robot_controller/pwm_servo/set_state", 10)
            self.create_subscription(Float32, "/grannybot/vision/person_vertical",
                                     self.on_vertical, 1)
        self.listener = None

        log_dir = self.get_parameter("log_dir").value
        os.makedirs(log_dir, exist_ok=True)
        self.log_path = os.path.join(log_dir, "events.csv")

        self.mode_pub = self.create_publisher(String, "/grannybot/brain/mode", 10)
        self.nav_pub = self.create_publisher(String, "/grannybot/nav/command", 10)
        self.brain = Brain(nav=self.send_nav, start_checkin=self.start_checkin,
                           alert=self.start_alert, say=self.say, on_event=self.on_event,
                           cfg=BrainConfig(**{k: self.get_parameter(k).value
                                              for k in vars(BrainConfig())}))

        self.person_seen = False
        self.fall_reason = ""
        self.create_subscription(Bool, "/grannybot/vision/person_seen", self.on_seen, 10)
        self.create_subscription(String, "/grannybot/vision/fall_reason", self.on_reason, 10)
        self.create_subscription(String, "/grannybot/vision/fall_state", self.on_fall_state, 10)
        self.create_subscription(String, "/grannybot/nav/status", self.on_nav_status, 10)
        self.create_subscription(String, "/grannybot/nav/room", self.on_room, 10)
        self.create_subscription(Empty, "/grannybot/hardware/button", self.on_button, 10)
        self.create_timer(0.1, self.on_tick)

    @staticmethod
    def now() -> float:
        return time.monotonic()

    # ---- outputs the brain calls ---------------------------------------
    def send_nav(self, cmd: str):
        self.nav_pub.publish(String(data=cmd))

    def say(self, text: str):
        if self.no_voice:
            self.get_logger().info(f"[say] {text}")
            return

        def work():
            try:
                if self.gesture_checkin:
                    play_prompt(text)
                else:
                    from .checkin import speak
                    speak(text)
            except Exception as exc:
                self.get_logger().error(f"Could not play spoken message: {exc}")

        threading.Thread(target=work, daemon=True).start()

    def on_vertical(self, msg):
        self.tilt_target_y, self.tilt_target_at = msg.data, self.now()

    def update_camera_tilt(self, now, mode):
        if self.tilt_pub is None or self.tilt_pub.get_subscription_count() == 0:
            return
        if mode not in (WATCH, APPROACH, CHECK_IN):
            return
        if self.brain.motion_paused and mode != CHECK_IN:
            return
        pulse = self.tilt_tracker.propose(self.tilt_target_y, self.tilt_target_at, now)
        if pulse is None:
            return
        from ros_robot_controller_msgs.msg import PWMServoState, SetPWMServoState

        self.tilt_pub.publish(SetPWMServoState(
            duration=0.35, state=[PWMServoState(id=[self.tilt_id], position=[pulse])]))
        self.tilt_tracker.moved(pulse, now)
        self.get_logger().info(f"Camera tilt adjusted to {pulse} us")

    def start_checkin(self):
        incident = self.brain._mode_since
        def work():
            try:
                result = (self.run_gesture_checkin(incident) if getattr(self, "gesture_checkin", False)
                          else self.run_checkin())
            except Exception as exc:
                self.get_logger().error(f"Check-in failed: {exc}")
                result = NO_RESPONSE
            with self.lock:
                if self.brain._mode_since == incident:
                    self.brain.on_checkin_result(result, self.now())

        threading.Thread(target=work, daemon=True).start()

    def run_checkin(self):
        if self.no_voice:
            time.sleep(self.fake_delay)
            return self.fake_answer
        from .checkin import Listener, ask_are_you_okay
        if self.listener is None:
            self.listener = Listener()
        return ask_are_you_okay(self.listener)

    def in_checkin(self, incident):
        return self.brain.mode == CHECK_IN and self.brain._mode_since == incident

    def publish_gesture_window(self):
        self.gesture_active_pub.publish(Bool(data=self.gesture_window is not None))

    def run_gesture_checkin(self, incident):
        try:
            play_prompt("Are you okay? Show a thumbs up if you are okay. "
                        "Hold up an open hand if you need help.")
        except Exception as exc:
            self.get_logger().error(f"Could not play check-in prompt: {exc}")
            return NO_RESPONSE
        with self.lock:
            if not self.in_checkin(incident):
                return NO_RESPONSE
            self.gesture_ready.clear()
            self.gesture_result = NO_RESPONSE
            self.gesture_deadline = self.now() + self.gesture_timeout
            self.gesture_window = HeldGesture(hold_s=1.2, blank_grace_s=0.35, minimum_samples=4)
            self.publish_gesture_window()
            self.get_logger().info("Waiting for a thumbs-up or open palm")
        self.gesture_ready.wait(self.gesture_timeout)
        with self.lock:
            return self.gesture_result if self.in_checkin(incident) else NO_RESPONSE

    def on_motion_gesture(self, msg):
        with self.lock:
            result = self.motion_hold.update(msg.data, self.now())
            if result == "STOP" and not self.brain.motion_paused:
                self.brain.pause_motion(self.now())
                self.get_logger().info("Crossed arms: movement paused")
            elif result == "RESUME" and self.brain.motion_paused:
                self.brain.resume_motion()
                self.get_logger().info("Raised arms: movement resumed")

    def on_gesture(self, msg):
        with self.lock:
            now = self.now()
            if self.gesture_window is None or now >= self.gesture_deadline:
                return
            result = self.gesture_window.update(msg.data, now)
            if result is not None:
                self.gesture_result = result
                self.gesture_window = None
                self.publish_gesture_window()
                self.gesture_ready.set()
                self.get_logger().info(f"Recognized held gesture: {result}")

    def start_alert(self, reason: str, room):
        attempt = self.brain.alert_attempt_id
        def work():
            try:
                if self.dry_run:
                    self.get_logger().warn(f"[DRY RUN] would call caregiver: {reason} (room={room})")
                    result = {"dry_run": True, "reason": reason, "room": room}
                else:
                    result = send_alert(reason, room)
            except Exception as exc:
                result = {"error": str(exc)}
            from .alert import notification_delivered
            with self.lock:
                self.brain.on_alert_result(notification_delivered(result), self.now(), attempt)
            self.write_log("ALERT_RESULT", str(result))
        threading.Thread(target=work, daemon=True).start()

    def on_event(self, t: float, mode: str, why: str):
        if mode != CHECK_IN and self.gesture_window is not None:
            self.gesture_window = None
            self.publish_gesture_window()
            self.gesture_ready.set()
        self.mode_pub.publish(String(data=mode))
        self.get_logger().info(f"MODE {mode}: {why}")
        self.write_log(mode, why)

    def write_log(self, mode: str, why: str):
        new = not os.path.exists(self.log_path)
        with open(self.log_path, "a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["wall_time", "mode", "detail"])
            w.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), mode, why])

    # ---- inputs ------------------------------------------------------------
    def on_seen(self, msg):
        self.person_seen = msg.data

    def on_reason(self, msg):
        self.fall_reason = msg.data

    def on_fall_state(self, msg):
        with self.lock:
            self.brain.on_vision(msg.data, self.person_seen, self.now(), self.fall_reason)

    def on_nav_status(self, msg):
        with self.lock:
            self.brain.on_nav_status(msg.data, self.now())

    def on_room(self, msg):
        with self.lock:
            self.brain.on_room(msg.data)

    def on_button(self, _msg):
        with self.lock:
            self.brain.on_button(self.now())

    def on_tick(self):
        with self.lock:
            now = self.now()
            self.brain.tick(now)
            self.update_camera_tilt(now, self.brain.mode)
            if self.gesture_window is not None:
                self.publish_gesture_window()
            mode = self.brain.mode
        self.mode_pub.publish(String(data=mode))


def main():
    rclpy.init()
    node = BrainNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        if rclpy.ok():                      # ROS may already be shut down by Ctrl-C/launch
            node.send_nav("stop")
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()

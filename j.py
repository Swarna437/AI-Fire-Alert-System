import cv2
import time
import threading
import subprocess
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from ultralytics import YOLO
from datetime import datetime
from geopy.geocoders import Nominatim
import geocoder
import os

# ================= CONFIG =================
# Email
SENDER_EMAIL = "Enter sender email"
APP_PASSWORD = "Enter app password"
RECEIVER_EMAIL = "Enter receiver email"

# Video source: file path, RTSP URL (e.g. "rtsp://user:pass@ip:554/stream"),
# or an integer webcam index (0, 1, ...). cv2.VideoCapture accepts all three
# with no other code changes, so swapping in a live CCTV feed later is just
# changing this one line.
VIDEO_SOURCE = "/mnt/c/Users/harin/Downloads/deepi/fire_video.mp4"
OUTPUT_DIR = "/mnt/c/Users/harin/Downloads/deepi"
MODEL_PATH = "/mnt/c/Users/harin/Downloads/deepi/fox.pt"

# Detection accuracy tuning
CONFIDENCE_THRESHOLD = 0.5     # per-frame minimum confidence
CONFIRM_FRAMES = 5             # consecutive frames needed before an incident
                                # is confirmed (filters one-off false positives -
                                # tune higher for noisier outdoor cameras)
ALARM_CLEAR_SECONDS = 8        # how long detection must be absent before the
                                # alarm/incident is considered cleared

# Alerting behavior
EMAIL_COOLDOWN_SECONDS = 180   # 3 minutes - only one email per cooldown window,
                                # even if fire/smoke keeps being detected
CLIP_SECONDS = 5               # length of the video clip attached to each email
ALERT_CLASS_NAMES = {"fire", "smoke"}   # "other" is intentionally excluded
# ============================================


def make_output_path():
    return os.path.join(
        OUTPUT_DIR, f"fire_detection_{datetime.now().strftime('%Y%m%d_%H%M%S')}.mp4"
    )


# ---------------- Local alarm (this laptop) ----------------
# Loops continuously - like a real building alarm - until stop_alarm() is
# called. Uses Windows' console beep via PowerShell (works from WSL with no
# extra audio setup). Swap the body of _alarm_loop() for playsound(wav) if
# you want a siren sound instead of a beep.
alarm_active = False
_alarm_thread = None

def _alarm_loop():
    while alarm_active:
        try:
            subprocess.run(
                ["powershell.exe", "-c", "[console]::beep(1000,300)"],
                check=False
            )
        except Exception as e:
            print("Alarm error:", e)
            break

def start_alarm():
    global alarm_active, _alarm_thread
    if not alarm_active:
        alarm_active = True
        _alarm_thread = threading.Thread(target=_alarm_loop, daemon=True)
        _alarm_thread.start()

def stop_alarm():
    global alarm_active
    alarm_active = False
# -------------------------------------------------------------


# ---------------- Building / external alarm hook ----------------
# Stub for wiring this into a real building fire-alarm system - e.g. a relay
# board (GPIO), an MQTT publish to an alarm panel, or a REST call to a fire
# control system. Fill these in when you integrate with real hardware; for
# now they just log so the rest of the pipeline is ready to plug into.
def trigger_building_alarm():
    print("[BUILDING ALARM] Trigger signal would be sent here.")
    # e.g. GPIO.output(RELAY_PIN, GPIO.HIGH)
    # e.g. requests.post("http://alarm-panel.local/trigger")

def clear_building_alarm():
    print("[BUILDING ALARM] Clear signal would be sent here.")
    # e.g. GPIO.output(RELAY_PIN, GPIO.LOW)
# -------------------------------------------------------------


def send_alert_email(clip_path):
    try:
        g = geocoder.ip('me')
        coords = g.latlng
        if coords:
            geolocator = Nominatim(user_agent="fire_alert_app")
            location = geolocator.reverse(f"{coords[0]}, {coords[1]}")
            address = location.address if location else "Address not found"
        else:
            address = "Location unavailable"
    except Exception as e:
        print("Location error:", e)
        address = "Location unavailable"

    message = MIMEMultipart()
    message["Subject"] = "Fire/Smoke Detected!"
    message["From"] = SENDER_EMAIL
    message["To"] = RECEIVER_EMAIL

    body = f"""FIRE/SMOKE ALERT!

Detection Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
Location: {address}
See attached video clip of the incident.
"""
    message.attach(MIMEText(body, "plain"))

    try:
        with open(clip_path, "rb") as video_file:
            part = MIMEBase("application", "octet-stream")
            part.set_payload(video_file.read())
            encoders.encode_base64(part)
            part.add_header("Content-Disposition", f"attachment; filename={os.path.basename(clip_path)}")
            message.attach(part)

        with smtplib.SMTP("smtp.gmail.com", 587) as server:
            server.starttls()
            server.login(SENDER_EMAIL, APP_PASSWORD)
            server.send_message(message)
            print("Email with video sent successfully!")
    except Exception as e:
        print(f"Failed to send email: {e}")


def main():
    model = YOLO(MODEL_PATH)
    print("Model class mapping:", model.names)

    alert_class_ids = {
        idx for idx, name in model.names.items()
        if name.lower() in ALERT_CLASS_NAMES
    }
    print("Class IDs that will trigger alerts:", alert_class_ids)

    cap = cv2.VideoCapture(VIDEO_SOURCE)
    if not cap.isOpened():
        print("Error: Could not open video source.")
        return

    frame_width = int(cap.get(3))
    frame_height = int(cap.get(4))
    fps = int(cap.get(cv2.CAP_PROP_FPS)) or 20

    # State
    detection_streak = 0
    incident_active = False
    last_detection_time = None
    last_email_time = None
    recording = False
    out = None
    recording_start_time = None
    pending_clip_path = None

    try:
        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break

            now = time.time()
            results = model(frame, conf=CONFIDENCE_THRESHOLD)
            current_detection = False

            for result in results:
                for box, cls in zip(result.boxes.xyxy, result.boxes.cls):
                    class_id = int(cls)
                    if class_id in alert_class_ids:
                        current_detection = True
                        x1, y1, x2, y2 = map(int, box)
                        cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 0, 255), 2)

            if current_detection:
                detection_streak += 1
                last_detection_time = now
            else:
                detection_streak = 0

            confirmed = detection_streak >= CONFIRM_FRAMES

            # --- Incident start / ongoing ---
            if confirmed:
                if not incident_active:
                    incident_active = True
                    start_alarm()
                    trigger_building_alarm()
                    print("Incident CONFIRMED - alarm ON")

                # Email cooldown check happens every frame while confirmed,
                # so a persistent fire re-emails every EMAIL_COOLDOWN_SECONDS,
                # not on every detection.
                if not recording and (
                    last_email_time is None or (now - last_email_time) >= EMAIL_COOLDOWN_SECONDS
                ):
                    pending_clip_path = make_output_path()
                    out = cv2.VideoWriter(
                        pending_clip_path, cv2.VideoWriter_fourcc(*'mp4v'),
                        fps, (frame_width, frame_height)
                    )
                    recording = True
                    recording_start_time = now
                    last_email_time = now
                    print("Recording clip for email alert...")

            # --- Incident clear (no detection for ALARM_CLEAR_SECONDS) ---
            if incident_active and last_detection_time and (now - last_detection_time) >= ALARM_CLEAR_SECONDS:
                incident_active = False
                detection_streak = 0
                stop_alarm()
                clear_building_alarm()
                print("Incident CLEARED - alarm OFF")

            # --- Recording / email dispatch ---
            if recording:
                out.write(frame)
                if now - recording_start_time >= CLIP_SECONDS:
                    out.release()
                    out = None
                    recording = False
                    clip_to_send = pending_clip_path
                    pending_clip_path = None
                    threading.Thread(target=send_alert_email, args=(clip_to_send,), daemon=True).start()

            cv2.imshow("Fire Detection", frame)
            if cv2.waitKey(1) & 0xFF == ord('q'):
                break
    finally:
        # Always runs, including on error or 'q' - alarm is guaranteed to stop.
        stop_alarm()
        clear_building_alarm()
        if out:
            out.release()
        cap.release()
        cv2.destroyAllWindows()
        print("Shutdown complete - alarm off.")


if __name__ == "__main__":
    main()

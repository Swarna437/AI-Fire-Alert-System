# AI Fire Alert System 🔥

An AI-powered fire and smoke detection system using YOLOv8 and OpenCV. The system analyzes video input, identifies fire and smoke, activates an alarm, records incident clips, and sends email notifications.

## Features

- Real-time fire and smoke detection using a custom-trained YOLOv8 model.
- Video processing using OpenCV.
- Incident confirmation using consecutive detection frames.
- Automatic alarm activation and clearing.
- Automatic recording of incident video clips.
- Email alerts with recorded video attachments.
- Approximate location information in email notifications.

## Technologies Used

- Python
- YOLOv8
- OpenCV
- PyTorch
- SMTP (Gmail)
- Geopy
- Geocoder

## Project Files

- `j.py` - Main application source code.
- `fox.pt` - Custom-trained YOLOv8 model.
- `.gitignore` - Excludes unnecessary files.

## Model Classes

| Class ID | Class |
|---|---|
| 0 | Fire |
| 1 | Other |
| 2 | Smoke |

## Configuration

Update the email settings and video/model paths in the Python source code before running the application.

Use a Gmail App Password instead of your regular Gmail password. Never publish credentials.

## How It Works

1. Loads the custom-trained YOLOv8 model.
2. Reads video input.
3. Detects fire and smoke.
4. Confirms incidents using consecutive detections.
5. Activates the local alarm.
6. Records a short incident video.
7. Sends an email notification with the video attachment.

## Disclaimer

This project is an academic prototype. It is not a certified fire safety system and should not replace professional fire detection and protection equipment.

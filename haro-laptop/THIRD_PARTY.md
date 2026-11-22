# Third-party components

## microduck (Pollen Robotics), Apache License 2.0

https://github.com/pollen-robotics/microduck

- `sounds/<voice>/*.wav` were rendered with the `sounds` crate from microduck
  (`sounds render-all --seed N`), 4 variants each of greet, inquire, chirp, coo, peck and alarm.
  Seeds: haro 7, chick 57, tiny 292, sing 229, duck 66, deep 26.
- The idle behaviour in `haro.py` (`IdleLook`: glance, hold, small gaze shifts, occasional tilt,
  calming down over time, yawning) is adapted from `robotd/src/idle_head.rs`.
- The state list (nap, look around, startle, petted, greeting that warms with familiarity) is
  inspired by `docs/ideas/autonomous_behavior.md`.

Full licence text: `third_party/LICENSE-microduck.txt`

## YuNet face detector (Shiqi Yu), MIT License

https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet

- `models/face_detection_yunet.onnx` is `face_detection_yunet_2026may.onnx` from OpenCV Zoo.

Full licence text: `third_party/LICENSE-yunet.txt`

## Firmware libraries (installed by the user, not bundled)

- GFX Library for Arduino (Arduino_GFX) by Moon On Our Nation, BSD licence
- ESP32Servo by Kevin Harrington and John K. Bennett, LGPL 2.1

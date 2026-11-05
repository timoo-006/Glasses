# Smart Glasses

A four-person project to design and build smart glasses that bring useful digital information into the user's field of view while remaining comfortable and practical to wear.

## Project Goals

- Explore a wearable glasses design that is lightweight and comfortable.
- Identify useful features and make them easy to access while keeping the user aware of their surroundings.
- Develop and test the hardware and software as a team.

## Planned Features

The feature set will be refined as the project develops. However there are some basic requirements:

- A small camera 
- Hands-free controls via Touchpads routet to ESP32
- Connectivity to a phone or notebook via WIFI or BLE
- Battery-powered approx. 300mah
- Charging via USB TAG Connect cable
- Traffic light recognizing on the phone or notebook 

## Team

This project is being developed by four members:

1. Mauro Blatter (developing HW and supports developing firmware)
2. Timo Oswald (developing firmware and support 3D Designs)
3. Valentin Müller (developing AI traffic light recognition logics on phone/notebook)
4. Moritz Rast (developing SW and supports 3D Designs)

## Project Status

Coaching 1: First Plans and goals defined
Coaching 2: Showing HW and SW development progress
Coaching 3: 
## Traffic light and text recognition

The ESP camera streams over WiFi to a laptop, which detects traffic lights and
reads text aloud on key press. Firmware, laptop program and setup scripts are
in [`vision/`](vision/README.md): flash `vision/sample_project`, run
`vision/setup.sh` once, then start with `vision/start.sh`.

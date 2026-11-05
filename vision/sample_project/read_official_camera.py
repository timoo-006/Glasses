import time

import serial


success = False
with serial.Serial("COM6", 115200, timeout=1) as connection:
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        line = connection.readline().decode("utf-8", errors="replace").strip()
        if not line:
            continue
        print(line)
        if "Picture taken!" in line:
            success = True
            break
        if "Camera Init Failed" in line or "Guru Meditation" in line:
            break

if success:
    print("OFFICIAL_CAMERA_TEST_OK")
else:
    raise RuntimeError("Official camera example did not capture a frame")

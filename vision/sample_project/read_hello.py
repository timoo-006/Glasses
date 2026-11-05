import time

import serial


with serial.Serial("COM6", 115200, timeout=1) as connection:
    deadline = time.monotonic() + 8
    received = []
    while time.monotonic() < deadline and len(received) < 5:
        line = connection.readline().decode("utf-8", errors="replace").strip()
        if line:
            print(line)
            if line.startswith("HELLO_XIAO "):
                received.append(line)

if not received:
    raise RuntimeError("No HELLO_XIAO message received")

print(f"HELLO_TEST_OK count={len(received)}")

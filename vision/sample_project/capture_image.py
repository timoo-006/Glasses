import argparse
import base64
import binascii
import struct
import time

import serial


def rgb565_to_bmp(raw: bytes, width: int, height: int) -> bytes:
    row_size = (width * 3 + 3) & ~3
    pixel_data = bytearray(row_size * height)

    for y in range(height):
        destination_y = height - 1 - y
        row_offset = destination_y * row_size
        for x in range(width):
            source = 2 * (y * width + x)
            pixel = (raw[source] << 8) | raw[source + 1]
            red = ((pixel >> 11) & 0x1F) * 255 // 31
            green = ((pixel >> 5) & 0x3F) * 255 // 63
            blue = (pixel & 0x1F) * 255 // 31
            destination = row_offset + 3 * x
            pixel_data[destination:destination + 3] = bytes((blue, green, red))

    header_size = 14 + 40
    file_size = header_size + len(pixel_data)
    file_header = struct.pack("<2sIHHI", b"BM", file_size, 0, 0, header_size)
    info_header = struct.pack(
        "<IiiHHIIiiII", 40, width, height, 1, 24, 0,
        len(pixel_data), 2835, 2835, 0, 0
    )
    return file_header + info_header + pixel_data


def grayscale_to_bmp(raw: bytes, width: int, height: int) -> bytes:
    row_size = (width * 3 + 3) & ~3
    pixel_data = bytearray(row_size * height)

    for y in range(height):
        destination_y = height - 1 - y
        row_offset = destination_y * row_size
        for x in range(width):
            value = raw[y * width + x]
            destination = row_offset + 3 * x
            pixel_data[destination:destination + 3] = bytes((value, value, value))

    header_size = 14 + 40
    file_size = header_size + len(pixel_data)
    file_header = struct.pack("<2sIHHI", b"BM", file_size, 0, 0, header_size)
    info_header = struct.pack(
        "<IiiHHIIiiII", 40, width, height, 1, 24, 0,
        len(pixel_data), 2835, 2835, 0, 0
    )
    return file_header + info_header + pixel_data


def main() -> None:
    parser = argparse.ArgumentParser(description="Capture one XIAO camera frame.")
    parser.add_argument("--port", default="COM5")
    parser.add_argument("--output", default="camera_capture.bmp")
    args = parser.parse_args()

    with serial.Serial(args.port, 115200, timeout=None) as connection:
        connection.set_buffer_size(rx_size=1024 * 1024, tx_size=4096)
        connection.reset_input_buffer()
        connection.write(b"CAPTURE\n")
        connection.flush()

        width = height = expected_length = None
        encoded = bytearray()
        while True:
            line = connection.readline().strip()
            if not line:
                continue
            if line.startswith((b"CAMERA_INIT_ERROR", b"CAMERA_CAPTURE_ERROR", b"CAMERA_TRANSFER_ERROR")):
                raise RuntimeError(line.decode("ascii", errors="replace"))
            if line.startswith(b"FRAME_BEGIN "):
                _, width_text, height_text, length_text = line.split()
                width = int(width_text)
                height = int(height_text)
                expected_length = int(length_text)
                encoded.clear()
            elif line == b"FRAME_END" and width is not None:
                break
            elif width is not None:
                encoded.extend(line)

    try:
        encoded.extend(b"=" * ((-len(encoded)) % 4))
        raw = base64.b64decode(encoded, validate=False)
    except binascii.Error as error:
        raise ValueError("Corrupted Base64 frame received") from error
    if len(raw) < expected_length:
        missing = expected_length - len(raw)
        print(f"Warning: {missing} bytes missing; padding the frame with black bytes")
        raw += bytes(missing)
    elif len(raw) > expected_length:
        print(f"Warning: received {len(raw) - expected_length} extra bytes; truncating")
        raw = raw[:expected_length]

    if raw.startswith(b"\xff\xd8") and raw.endswith(b"\xff\xd9"):
        bmp = bytes(raw)
    elif len(raw) == width * height:
        bmp = grayscale_to_bmp(bytes(raw), width, height)
    elif len(raw) == width * height * 2:
        bmp = rgb565_to_bmp(bytes(raw), width, height)
    else:
        raise ValueError("Unsupported frame format or incomplete JPEG")
    with open(args.output, "wb") as output_file:
        output_file.write(bmp)
    print(f"Saved {width}x{height} image to {args.output}")


if __name__ == "__main__":
    main()

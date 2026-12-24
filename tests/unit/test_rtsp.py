"""RtspStream and RtspCapture against a small camera stand-in on the loopback interface."""

from __future__ import annotations

import base64
import os
import re
import shutil
import socket
import struct
import subprocess
import threading
import time

import numpy as np
import pytest

from autonomous_rc_car.car_bridge.camera import CarCameraSource
from autonomous_rc_car.car_bridge.rtsp import RtspCapture, RtspStream, describe_streams
from autonomous_rc_car.core_pipeline.config import CarConfig

START = b"\0\0\0\1"


class FakeCamera:
    """Serves the given pictures (lists of NAL units) as RTP over the RTSP connection."""

    def __init__(self, codec: str, sets: list[bytes], pictures: list[list[bytes]], interval_s: float = 0.0) -> None:
        self.codec, self.sets, self.pictures, self.interval_s = codec, sets, pictures, interval_s
        self.mark_every_unit = False
        self.sent: list[float] = []
        self._server = socket.create_server(("127.0.0.1", 0))
        self.url = f"rtsp://127.0.0.1:{self._server.getsockname()[1]}/live/ch00_1"
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while True:
            try:
                conn, _ = self._server.accept()
            except OSError:
                return
            with conn:
                try:
                    self._talk(conn)
                except OSError:
                    pass

    def _talk(self, conn: socket.socket) -> None:
        file, method = conn.makefile("rb"), ""
        while method != "PLAY":
            lines = []
            while line := file.readline().strip().decode():
                lines.append(line)
            if not lines:
                return
            method, path = lines[0].split()[:2]
            answer = f"RTSP/1.0 {'200 OK' if 'ch00_1' in path else '404 Not Found'}\r\n{lines[1]}\r\n"
            body = ""
            if method == "DESCRIBE" and "ch00_1" in path:
                body = self._sdp()
                answer += f"Content-Type: application/sdp\r\nContent-Length: {len(body)}\r\n"
            if method == "SETUP":
                answer += "Transport: RTP/AVP/TCP;unicast;interleaved=0-1\r\nSession: 7;timeout=60\r\n"
            conn.sendall(f"{answer}\r\n{body}".encode())
        seq, self.sent = 0, []
        for i, units in enumerate(self.pictures):
            if self.interval_s:
                time.sleep(self.interval_s)
            packets = [(p, u == len(units) - 1) for u, unit in enumerate(units) for p in self._packets(unit)]
            for k, (payload, last_unit) in enumerate(packets):
                mark = k == len(packets) - 1 or (self.mark_every_unit and payload is not packets[k + 1][0])
                head = struct.pack(">BBHII", 0x80, 96 | mark << 7, seq & 0xFFFF, i * 3600, 1)
                conn.sendall(b"$\0" + struct.pack(">H", 12 + len(payload)) + head + payload)
                conn.sendall(b"$\1\0\4abcd")  # a sender report in between
                seq += 1
            self.sent.append(time.monotonic())
        file.readline()  # keep the connection open until the client leaves

    def _packets(self, unit: bytes, size: int = 1200) -> list[bytes]:
        if len(unit) <= size:
            return [unit]
        skip = 1 if self.codec == "H264" else 2
        parts = [unit[i : i + size] for i in range(skip, len(unit), size)]
        out = []
        for i, part in enumerate(parts):
            flags = (i == 0) << 7 | (i == len(parts) - 1) << 6
            if self.codec == "H264":
                out.append(bytes([unit[0] & 0xE0 | 28, flags | unit[0] & 31]) + part)
            else:
                out.append(bytes([unit[0] & 0x81 | 49 << 1, unit[1], flags | unit[0] >> 1 & 63]) + part)
        return out

    def _sdp(self) -> str:
        coded = [base64.b64encode(s).decode() for s in self.sets]
        if self.codec == "H264":
            fmtp = f"packetization-mode=1;sprop-parameter-sets={','.join(coded)}"
        else:
            fmtp = ";".join(f"sprop-{name}={value}" for name, value in zip(("vps", "sps", "pps"), coded))
        return (
            "v=0\r\ns=x\r\nm=video 0 RTP/AVP 96\r\n"
            f"a=rtpmap:96 {self.codec}/90000\r\na=fmtp:96 {fmtp}\r\na=framerate:30\r\na=control:track1\r\n"
            "m=audio 0 RTP/AVP 0\r\na=control:track2\r\n"
        )

    def close(self) -> None:
        self._server.close()


@pytest.mark.parametrize("codec, image, big", [("H264", b"\x65", b"\x61"), ("H265", b"\x26\x01", b"\x02\x01")])
def test_each_picture_arrives_whole_and_without_waiting_for_the_next(codec: str, image: bytes, big: bytes) -> None:
    pictures = [[image + b"\x80" * 50], [big + bytes(range(1, 250)) * 20], [big + b"\x81" * 30, big + b"\x11" * 40]]
    camera = FakeCamera(codec, [b"\x67a", b"\x68b"], pictures)
    stream = RtspStream(camera.url)
    try:
        assert stream.fps == 30.0
        for i, units in enumerate(pictures):  # the last one too, after which nothing more is sent
            timestamp, data = stream.next_picture()
            assert timestamp == i * 3600
            assert data == b"".join(START + unit for unit in units)
    finally:
        stream.close()
        camera.close()


def test_markers_inside_a_picture_split_it_only_once() -> None:
    units = [b"\x65" + b"\x80" * 20, b"\x65" + b"\x11" * 20]
    camera = FakeCamera("H264", [], [units] * 4)
    camera.mark_every_unit = True
    stream = RtspStream(camera.url)
    try:
        got = [stream.next_picture()[1] for _ in range(4)]
        assert got[2:] == [b"".join(START + unit for unit in units)] * 2
    finally:
        stream.close()
        camera.close()


def _encoded_camera(tmp_path, codec: str, interval_s: float) -> FakeCamera:
    """Forty pictures that get brighter one by one, encoded like a camera would."""
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("needs the ffmpeg program to make a test stream")
    encoder = {"H264": ["libx264", "-bf", "0"], "H265": ["libx265", "-x265-params", "bframes=0:log-level=none"]}[codec]
    raw = b"".join(np.full((180, 320, 3), 5 * i + 20, np.uint8).tobytes() for i in range(40))
    path = tmp_path / "stream"
    command = [ffmpeg, "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", "320x180", "-r", "25", "-i", "-"]
    command += ["-c:v", *encoder, "-pix_fmt", "yuv420p", "-f", codec.lower().replace("h265", "hevc"), str(path)]
    if subprocess.run(command, input=raw, capture_output=True).returncode:
        pytest.skip(f"this ffmpeg cannot encode {codec}")
    sets, pictures = [], []
    for unit in re.split(rb"\x00\x00\x00?\x01", path.read_bytes())[1:]:
        kind = unit[0] & 31 if codec == "H264" else unit[0] >> 1 & 63
        if 1 <= kind <= 5 if codec == "H264" else kind < 32:
            pictures.append([unit])
        elif kind in ((7, 8) if codec == "H264" else (32, 33, 34)) and not pictures:
            sets.append(unit)
    return FakeCamera(codec, sets, pictures, interval_s)


@pytest.mark.parametrize("codec", ["H264", "H265"])
def test_decoded_pictures_are_not_held_back(tmp_path, codec: str) -> None:
    camera = _encoded_camera(tmp_path, codec, 0.04)
    cap = RtspCapture(camera.url)
    ages = []
    try:
        for i in range(40):
            ok, image = cap.read()
            now = time.monotonic()
            assert ok and image.shape == (180, 320, 3)
            assert abs(float(image.mean()) - (5 * i + 20)) < 4  # every picture, in order
            ages.append(now - camera.sent[i] if i < len(camera.sent) else 0.0)
    finally:
        cap.release()
        camera.close()
    assert np.median(ages[20:]) < 0.03  # one picture interval is 0.04


def test_camera_source_uses_the_fast_receiver_and_closes_while_waiting(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("OPENCV_FFMPEG_CAPTURE_OPTIONS", raising=False)
    camera = _encoded_camera(tmp_path, "H264", 0.01)
    source = CarCameraSource(CarConfig(stream_url=camera.url, stream_timeout_s=0.5))
    assert isinstance(source._cap, RtspCapture)
    assert "OPENCV_FFMPEG_CAPTURE_OPTIONS" not in os.environ  # other videos must still open afterwards
    assert source.size == (320, 180) and source.fps == 30.0
    while source.read() is not None:  # until the camera falls silent
        pass
    start = time.monotonic()
    source.close()
    assert time.monotonic() - start < 1.5
    assert not source._thread.is_alive()
    camera.close()


def test_describe_streams_measures_the_rate(tmp_path) -> None:
    camera = _encoded_camera(tmp_path, "H264", 0.02)
    lines = describe_streams(camera.url, seconds=0.4)
    camera.close()
    assert "320x180" in lines[0] and "40 ms" in lines[0]
    assert all("not available" in line for line in lines[1:])


def test_camera_without_usable_video_is_refused() -> None:
    camera = FakeCamera("VP8", [], [])
    with pytest.raises(RuntimeError, match="neither"):
        RtspStream(camera.url)
    camera.close()

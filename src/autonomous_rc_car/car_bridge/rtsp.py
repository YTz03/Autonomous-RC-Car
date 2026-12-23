"""Small RTSP client that hands over each camera picture as soon as its last packet has arrived.

FFmpeg's own RTSP reader only knows that a picture is complete when the next one starts, which
costs a whole frame interval.  Here the marker bit of the camera's packets tells it.
"""

from __future__ import annotations

import base64
from collections import Counter
import io
import os
import re
import socket
import struct
import threading
import time
from urllib.parse import urlsplit

import cv2

_START = b"\0\0\0\1"
# An access unit delimiter: following a picture, it tells the decoder that the picture is complete.
_DELIMITER = {"h264": _START + b"\x09\xf0", "hevc": _START + b"\x46\x01\x50"}
_CLOCK_HZ = 90000  # of the timestamps, for all video
_OPTIONS = "OPENCV_FFMPEG_CAPTURE_OPTIONS"  # OpenCV reads its FFmpeg settings from here


class RtspStream:
    """One H.264 or H.265 camera stream, received over the RTSP connection itself (TCP)."""

    def __init__(self, url: str, timeout_s: float = 2.0) -> None:
        parts = urlsplit(url)
        self._url, self._cseq, self._session = url, 0, ""
        self._sock = socket.create_connection((parts.hostname, parts.port or 554), timeout=timeout_s)
        try:
            self._sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self._file = self._sock.makefile("rb")
            headers, body = self._request("DESCRIBE", url, "Accept: application/sdp\r\n")
            track = self._read_sdp(body.decode("utf-8", "replace"), headers.get("content-base", url))
            headers, _ = self._request("SETUP", track, "Transport: RTP/AVP/TCP;unicast;interleaved=0-1\r\n")
            transport = headers.get("transport", "").lower()
            if "tcp" not in transport:
                raise RuntimeError("The camera does not send video over TCP")
            channel = re.search(r"interleaved=(\d+)", transport)
            self._channel = int(channel[1]) if channel else 0
            session = headers.get("session", "")
            self._session = f"Session: {session.split(';')[0]}\r\n" if session else ""
            limit = re.search(r"timeout=(\d+)", session)
            self._keep_alive_s = 0.5 * max(2, int(limit[1]) if limit else 60)
            self._request("PLAY", url, "Range: npt=0.000-\r\n")
        except BaseException:
            self.close()
            raise
        self._last_alive = time.monotonic()
        self._picture = bytearray()
        self._has_image = False
        self._timestamp: int | None = None
        self._trust_marker = True

    # ---- RTSP ---------------------------------------------------------------------------

    def _send(self, method: str, url: str, extra: str = "") -> None:
        self._cseq += 1
        self._sock.sendall(f"{method} {url} RTSP/1.0\r\nCSeq: {self._cseq}\r\n{self._session}{extra}\r\n".encode())

    def _response(self, first: bytes = b"") -> tuple[str, dict[str, str], bytes]:
        status = (first + self._file.readline()).decode("utf-8", "replace").strip()
        if not status:
            raise EOFError("The camera closed the connection")
        headers = {}
        while line := self._file.readline().decode("utf-8", "replace").strip():
            name, _, value = line.partition(":")
            headers[name.strip().lower()] = value.strip()
        return status, headers, self._file.read(int(headers.get("content-length", 0)))

    def _request(self, method: str, url: str, extra: str = "") -> tuple[dict[str, str], bytes]:
        self._send(method, url, extra)
        first = self._file.read(1)
        while first == b"$":  # some cameras send video before they answer PLAY
            self._file.read(struct.unpack(">BH", self._file.read(3))[1])
            first = self._file.read(1)
        status, headers, body = self._response(first)
        if " 200 " not in f"{status} ":
            raise RuntimeError(f"Camera answered {method} with {status!r}")
        return headers, body

    def _read_sdp(self, sdp: str, base: str) -> str:
        """Learn the codec and its parameter sets; returns the address of the video track."""
        video = re.split(r"^m=", sdp, flags=re.M)[1:]
        video = next((part for part in video if part.startswith("video")), "")
        codec = re.search(r"^a=rtpmap:\d+ (H264|H265|HEVC)/", video, re.M | re.I)
        if codec is None:
            raise RuntimeError("The camera sends neither H.264 nor H.265 video")
        self.codec = "h264" if codec[1].upper() == "H264" else "hevc"
        rate = re.search(r"^a=framerate: *([\d.]+)", video, re.M)
        self.fps = float(rate[1]) if rate else 0.0
        sets = re.findall(r"sprop-(?:parameter-sets|vps|sps|pps)=([^;\s]+)", video)
        self.parameter_sets = b"".join(_START + base64.b64decode(s) for s in ",".join(sets).split(",") if s)
        control = re.search(r"^a=control:(\S+)", video, re.M)
        if control is None or control[1] == "*":
            return self._url
        return control[1] if "://" in control[1] else f"{base.rstrip('/')}/{control[1]}"

    # ---- pictures -----------------------------------------------------------------------

    def next_picture(self) -> tuple[int, bytes]:
        """Wait for the next picture; returns its camera timestamp (90 kHz) and its data."""
        while True:
            if time.monotonic() - self._last_alive > self._keep_alive_s:
                self._last_alive = time.monotonic()
                self._send("OPTIONS", self._url)
            first = self._file.read(1)
            if first != b"$":
                self._response(first)  # to the message above
                continue
            head = self._file.read(3)
            if len(head) < 3:
                raise EOFError("The camera closed the connection")
            channel, size = struct.unpack(">BH", head)
            packet = self._file.read(size)
            if len(packet) < size:
                raise EOFError("The camera closed the connection")
            if channel == self._channel and (picture := self._add(packet)) is not None:
                return picture

    def _add(self, packet: bytes) -> tuple[int, bytes] | None:
        if len(packet) < 13 or packet[0] >> 6 != 2:
            return None
        start, end = 12 + 4 * (packet[0] & 15), len(packet)
        if packet[0] & 0x10:  # header extension
            start += 4 + 4 * struct.unpack_from(">H", packet, start + 2)[0]
        if packet[0] & 0x20:  # padding
            end -= packet[-1]
        marker, timestamp = packet[1] >> 7, struct.unpack_from(">I", packet, 4)[0]

        done = None
        if self._timestamp is not None and timestamp != self._timestamp and self._picture:
            done = self._finish()  # its marker was missing
        elif timestamp == self._timestamp and not self._picture and self._trust_marker:
            self._trust_marker = False  # this camera marks parts of a picture, so wait for the next one instead
        self._timestamp = timestamp
        if start < end:
            self._unpack(packet[start:end])
        if done is None and marker and self._has_image and self._trust_marker:
            done = self._finish()
        return done

    def _finish(self) -> tuple[int, bytes]:
        done = self._timestamp, bytes(self._picture)
        self._picture.clear()
        self._has_image = False
        return done

    def _unpack(self, data: bytes) -> None:
        """Add the NAL units, or the part of one, in a packet to the picture (RFC 6184 and 7798)."""
        if self.codec == "h264":
            kind, header, joined, split = data[0] & 31, 1, 24, 28
        else:
            kind, header, joined, split = (data[0] >> 1) & 63, 2, 48, 49
        if kind == joined:  # several small units
            i = header
            while i + 2 <= len(data):
                size = struct.unpack_from(">H", data, i)[0]
                self._add_unit(data[i + 2 : i + 2 + size])
                i += 2 + size
        elif kind == split and len(data) > header + 1:  # part of a large one
            info = data[header]
            if info & 0x80:
                if self.codec == "h264":
                    name = bytes([(data[0] & 0xE0) | (info & 31)])
                else:
                    name = bytes([(data[0] & 0x81) | ((info & 63) << 1), data[1]])
                self._add_unit(name)
            self._picture += data[header + 1 :]
        else:
            self._add_unit(data)

    def _add_unit(self, unit: bytes) -> None:
        if not unit:
            return
        self._picture += _START + unit
        kind = unit[0] & 31 if self.codec == "h264" else (unit[0] >> 1) & 63
        self._has_image |= 1 <= kind <= 5 if self.codec == "h264" else kind < 32

    def close(self) -> None:
        try:
            if self._session:
                self._send("TEARDOWN", self._url)  # so the camera accepts the next viewer at once
            self._sock.shutdown(socket.SHUT_RDWR)  # also wakes up a thread that is reading
        except OSError:
            pass
        self._sock.close()


class _PictureFile(io.BufferedIOBase):
    """The stream as a file, in which each read ends no later than the current picture."""

    def __init__(self, stream: RtspStream) -> None:
        self._stream = stream
        self._data = memoryview(stream.parameter_sets)

    def readable(self) -> bool:
        return True

    def read(self, size: int = -1) -> bytes:
        if not self._data:
            try:
                picture = self._stream.next_picture()[1]
            except (OSError, EOFError, ValueError, struct.error):
                return b""  # the end, also after close()
            self._data = memoryview(picture + _DELIMITER[self._stream.codec])
        size = len(self._data) if size < 0 else size
        data, self._data = self._data[:size], self._data[size:]
        return bytes(data)

    def seekable(self) -> bool:
        return False

    def seek(self, offset: int, whence: int = 0) -> int:
        return -1


class RtspCapture:
    """Reads and decodes an RtspStream; has the part of cv2.VideoCapture that the camera source uses."""

    def __init__(self, url: str, timeout_s: float = 2.0) -> None:
        self._stream = RtspStream(url, timeout_s)
        self._file = _PictureFile(self._stream)
        self._lock = threading.Lock()  # the decoder must not be released while it is reading
        # the parameter sets already say all there is to know, so do not collect pictures first
        options = f"input_format;{self._stream.codec}|probesize;500000|analyzeduration;100000"
        before = os.environ.get(_OPTIONS)
        os.environ[_OPTIONS] = options
        try:
            params = [cv2.CAP_PROP_N_THREADS, 1]  # every extra decoding thread holds back one picture
            self._cap = cv2.VideoCapture(self._file, cv2.CAP_FFMPEG, params)
            if not self._cap.isOpened():
                raise RuntimeError("The camera's video could not be decoded")
        except BaseException:
            self._stream.close()
            raise
        finally:  # they would keep OpenCV from opening any other video
            if before is None:
                del os.environ[_OPTIONS]
            else:
                os.environ[_OPTIONS] = before

    def isOpened(self) -> bool:  # noqa: N802 - named as in OpenCV
        return self._cap.isOpened()

    def get(self, prop: int) -> float:
        if prop == cv2.CAP_PROP_FPS:
            return self._stream.fps
        return self._cap.get(prop)

    def read(self):
        with self._lock:
            return self._cap.read()

    def release(self) -> None:
        self._stream.close()
        with self._lock:
            self._cap.release()

    def measure(self, seconds: float) -> tuple[float, Counter]:
        """New pictures per second, and how often each gap (ms) between two of them occurs on the camera's clock."""
        times = [self._stream.next_picture()[0]]
        start = time.monotonic()
        while time.monotonic() - start < seconds:
            times.append(self._stream.next_picture()[0])
        gaps = [((b - a) % 2**32) / _CLOCK_HZ for a, b in zip(times, times[1:])]
        return (len(times) - 1) / (time.monotonic() - start), Counter(round(1000 * gap) for gap in gaps)


def describe_streams(url: str, seconds: float = 4.0) -> list[str]:
    """Measure the given stream and any others the camera offers under the usual neighbouring names."""
    names = [url] + [re.sub(r"ch\d+_\d+$", name, url) for name in ("ch00_0", "ch00_1", "ch00_2", "ch01_0", "ch01_1")]
    lines = []
    for name in dict.fromkeys(names):
        try:
            cap = RtspCapture(name)
        except (OSError, EOFError, RuntimeError) as exc:
            lines.append(f"{name}: not available ({exc})")
            continue
        try:
            rate, gaps = cap.measure(seconds)
            width, height = (int(cap.get(prop)) for prop in (cv2.CAP_PROP_FRAME_WIDTH, cv2.CAP_PROP_FRAME_HEIGHT))
            usual = ", ".join(f"{gap} ms x{count}" for gap, count in gaps.most_common(4))
            lines.append(f"{name}: {width}x{height}, {rate:.1f} new pictures per second (time between them: {usual})")
        except (OSError, EOFError) as exc:
            lines.append(f"{name}: stopped while measuring ({exc})")
        finally:
            cap.release()
    return lines

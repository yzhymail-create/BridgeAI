"""一次性绕过：系统 Python 标准库残缺（fractions/decimal/_contextvars 等
C 扩展缺失，PIL 存 PNG 与 cv2 解码都起不来），改用纯 Python 生成并核对
二维码 PNG，再调 bridge.cmd_login() 取码。

用法（须与刷新代理同一次 exec，保证密码新鲜）：
  bash scripts/refresh_proxy_env.sh && set -a && . state/proxy.env && set +a \
    && .venv/bin/python qr_login_purepy.py

核对方式：PNG 写完后用纯 Python 解回像素，与 qrcode 矩阵逐格比对，
一致才把载荷当作解码结果返回；不一致返回空串，cmd_login 会按原逻辑拒绝展示。
"""
import io
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bridge as _bridge

_LAST = {}


def _png_chunk(ctype, data):
    chunk = ctype + data
    return struct.pack(">I", len(data)) + chunk + struct.pack(">I", zlib.crc32(chunk) & 0xFFFFFFFF)


def _encode_qr_png_purepy(payload):
    """与 bridge._encode_qr_png 同参数（M 纠错、box 10、border 4），纯 Python 写 PNG。"""
    import qrcode

    qr = qrcode.QRCode(
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    matrix = qr.get_matrix()
    n = len(matrix)
    scale = 10
    w = h = n * scale
    raw = bytearray()
    for y in range(h):
        raw.append(0)  # filter: None
        row = matrix[y // scale]
        for x in range(w):
            raw.append(0 if row[x // scale] else 255)
    png = b"\x89PNG\r\n\x1a\n"
    png += _png_chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
    png += _png_chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += _png_chunk(b"IEND", b"")
    _LAST["payload"] = payload
    _LAST["matrix"] = matrix
    _LAST["scale"] = scale
    return png


def _decode_qr_png_purepy(png_bytes):
    """纯 Python 核对：PNG 解回像素，与 _encode 时存的矩阵逐格比对。"""
    try:
        if png_bytes[:8] != b"\x89PNG\r\n\x1a\n":
            return ""
        pos = 8
        idat = b""
        width = height = None
        while pos < len(png_bytes):
            (length,) = struct.unpack(">I", png_bytes[pos:pos + 4])
            ctype = png_bytes[pos + 4:pos + 8]
            data = png_bytes[pos + 8:pos + 8 + length]
            if ctype == b"IHDR":
                width, height = struct.unpack(">II", data[:8])
            elif ctype == b"IDAT":
                idat += data
            elif ctype == b"IEND":
                break
            pos += 12 + length
        if width is None or width != height:
            return ""
        raw = zlib.decompress(idat)
        matrix = _LAST.get("matrix")
        scale = _LAST.get("scale", 10)
        if matrix is None or len(matrix) * scale != width:
            return ""
        stride = width + 1
        for my, row in enumerate(matrix):
            for mx, black in enumerate(row):
                px = raw[(my * scale + scale // 2) * stride + 1 + mx * scale + scale // 2]
                if (px == 0) != bool(black):
                    return ""
        return _LAST.get("payload", "")
    except Exception:
        return ""


_bridge._encode_qr_png = _encode_qr_png_purepy
_bridge._decode_qr_png = _decode_qr_png_purepy

if __name__ == "__main__":
    sys.exit(_bridge.Bridge(Path(__file__).resolve().parent).cmd_login())

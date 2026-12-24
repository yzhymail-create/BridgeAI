"""一次性绕过：_ctypes 缺失 → pycryptodome 起不来，send-media 无法加密上传。
本脚本先把纯 Python AES（pure_aes.py，已过 FIPS-197 向量自检）伪装成
Crypto.Cipher / Crypto.Util.Padding 注入 sys.modules，再调 bridge 的
cmd_send_media 发图。

用法（须与刷新代理同一次 exec）：
  bash scripts/refresh_proxy_env.sh && set -a && . state/proxy.env && set +a \
    && .venv/bin/python send_media_purepy.py --to <用户ID> --file <图> [--caption ...]
context_token 不给时 bridge 自动取最近一条入站消息的令牌。
"""
import argparse
import sys
import types
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))

import pure_aes

print(pure_aes.selftest())

# --- 伪装 Crypto 包 -------------------------------------------------------
crypto_pkg = types.ModuleType("Crypto")
crypto_pkg.__path__ = []
cipher_mod = types.ModuleType("Crypto.Cipher")
cipher_mod.AES = pure_aes
cipher_mod.MODE_ECB = pure_aes.MODE_ECB
util_pkg = types.ModuleType("Crypto.Util")
util_pkg.__path__ = []
padding_mod = types.ModuleType("Crypto.Util.Padding")
padding_mod.pad = pure_aes.pad
padding_mod.unpad = pure_aes.unpad
sys.modules["Crypto"] = crypto_pkg
sys.modules["Crypto.Cipher"] = cipher_mod
sys.modules["Crypto.Util"] = util_pkg
sys.modules["Crypto.Util.Padding"] = padding_mod

import bridge as _bridge


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--to", required=True)
    p.add_argument("--file", required=True)
    p.add_argument("--type", default=None)
    p.add_argument("--caption", default="")
    p.add_argument("--context-token", default=None)
    args = p.parse_args()
    b = _bridge.Bridge(_HERE)
    return b.cmd_send_media(args)


if __name__ == "__main__":
    sys.exit(main())

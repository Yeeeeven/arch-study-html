#!/usr/bin/env python3
"""Bilibili official QR-code login helper (cookie-safe, no browser DB reads)."""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
BILI_REFERER = "https://www.bilibili.com/"
QR_GENERATE_URL = "https://passport.bilibili.com/x/passport-login/web/qrcode/generate"
QR_POLL_URL = "https://passport.bilibili.com/x/passport-login/web/qrcode/poll"
NAV_URL = "https://api.bilibili.com/x/web-interface/nav"


def get_runtime_paths() -> tuple[Path, Path, Path]:
    root = Path(os.environ.get("CVS_HOME", r"D:\cn-video-summary"))
    secrets_dir = root / "secrets"
    tmp_dir = root / "tmp"
    secrets_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    return root, secrets_dir / "bili_cookies.txt", tmp_dir


def print_json(data: dict[str, Any]) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def open_json(opener: urllib.request.OpenerDirector, url: str) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": DEFAULT_UA,
            "Referer": BILI_REFERER,
            "Accept": "application/json, text/plain, */*",
        },
    )
    with opener.open(req, timeout=20) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    return json.loads(raw)


def check_nav(cookie_file: Path) -> dict[str, Any]:
    if not cookie_file.exists():
        return {"cookie_file_exists": False, "logged_in": False, "uname": None, "mid": None}
    jar = http.cookiejar.MozillaCookieJar(str(cookie_file))
    try:
        jar.load(ignore_discard=True, ignore_expires=True)
    except Exception as exc:
        return {
            "cookie_file_exists": True,
            "logged_in": False,
            "uname": None,
            "mid": None,
            "error": str(exc),
        }
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    try:
        nav = open_json(opener, NAV_URL)
        data = nav.get("data") or {}
        is_login = bool(data.get("isLogin"))
        return {
            "cookie_file_exists": True,
            "logged_in": is_login,
            "uname": data.get("uname") if is_login else None,
            "mid": data.get("mid") if is_login else None,
        }
    except Exception as exc:
        return {
            "cookie_file_exists": True,
            "logged_in": False,
            "uname": None,
            "mid": None,
            "error": str(exc),
        }


def save_qr_png(qr_url: str, qr_path: Path) -> None:
    import qrcode  # type: ignore

    qr = qrcode.QRCode(border=2, box_size=8)
    qr.add_data(qr_url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    img.save(str(qr_path))


def cmd_login(timeout: int, no_open: bool) -> int:
    _, cookie_file, tmp_dir = get_runtime_paths()
    qr_path = tmp_dir / "bili_qr.png"

    jar = http.cookiejar.MozillaCookieJar(str(cookie_file))
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    try:
        gen = open_json(opener, QR_GENERATE_URL)
    except Exception as exc:
        print_json({"ok": False, "error_code": "NETWORK", "message": f"Failed to request Bilibili QR code: {exc}"})
        return 1

    if gen.get("code") != 0 or not isinstance(gen.get("data"), dict):
        print_json({"ok": False, "error_code": "UPSTREAM", "message": f"Unexpected QR generate response: {gen}"})
        return 1

    qr_url = gen["data"].get("url")
    qrcode_key = gen["data"].get("qrcode_key")
    if not qr_url or not qrcode_key:
        print_json({"ok": False, "error_code": "UPSTREAM", "message": "Missing url or qrcode_key in response."})
        return 1

    try:
        save_qr_png(qr_url, qr_path)
    except Exception as exc:
        print_json({"ok": False, "error_code": "QR_RENDER", "message": f"Failed to render QR PNG: {exc}"})
        return 1

    if not no_open and hasattr(os, "startfile"):
        try:
            os.startfile(str(qr_path))
        except Exception:
            pass

    print(
        f"[bili-login] QR code saved at {qr_path}. Scan with Bilibili mobile App within {timeout}s...",
        file=sys.stderr,
        flush=True,
    )

    deadline = time.time() + max(timeout, 10)
    last_code: int | None = None
    try:
        while time.time() < deadline:
            poll_url = f"{QR_POLL_URL}?{urllib.parse.urlencode({'qrcode_key': qrcode_key})}"
            try:
                poll_res = open_json(opener, poll_url)
            except Exception:
                time.sleep(2)
                continue

            pdata = poll_res.get("data") or {}
            code = pdata.get("code")
            if code != last_code:
                last_code = code
                if code == 86090:
                    print("[bili-login] QR scanned, waiting for confirmation on phone...", file=sys.stderr, flush=True)

            if code == 0:
                jar.save(ignore_discard=True, ignore_expires=True)
                nav = check_nav(cookie_file)
                if not nav.get("logged_in"):
                    print_json(
                        {
                            "ok": False,
                            "error_code": "LOGIN_VERIFY_FAILED",
                            "message": "QR confirmed but /x/web-interface/nav did not report logged_in=true.",
                        }
                    )
                    return 1
                print_json(
                    {
                        "ok": True,
                        "logged_in": True,
                        "uname": nav.get("uname"),
                        "mid": nav.get("mid"),
                        "cookie_file": str(cookie_file),
                    }
                )
                return 0
            if code == 86038:
                print_json({"ok": False, "error_code": "QR_EXPIRED", "message": "Bilibili QR code expired. Run login-bili again."})
                return 1

            time.sleep(2)

        print_json({"ok": False, "error_code": "TIMEOUT", "message": f"Timed out after {timeout}s waiting for Bilibili QR scan."})
        return 1
    finally:
        try:
            if qr_path.exists():
                qr_path.unlink()
        except OSError:
            pass


def cmd_status() -> int:
    _, cookie_file, _ = get_runtime_paths()
    nav = check_nav(cookie_file)
    print_json({"ok": True, "cookie_file": str(cookie_file), **nav})
    return 0


def cmd_logout() -> int:
    _, cookie_file, _ = get_runtime_paths()
    removed = False
    if cookie_file.exists():
        cookie_file.unlink()
        removed = True
    print_json({"ok": True, "logged_in": False, "removed": removed, "cookie_file": str(cookie_file)})
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Bilibili QR login manager")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_login = sub.add_parser("login", help="Start QR code login")
    p_login.add_argument("--timeout", type=int, default=180)
    p_login.add_argument("--no-open", action="store_true")

    sub.add_parser("status", help="Check login status without printing cookies")
    sub.add_parser("logout", help="Delete stored Bilibili cookie file")

    args = parser.parse_args()
    if args.cmd == "login":
        return cmd_login(args.timeout, args.no_open)
    if args.cmd == "status":
        return cmd_status()
    if args.cmd == "logout":
        return cmd_logout()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

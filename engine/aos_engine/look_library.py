"""User-approved, local reference images. The portfolio fetcher never gets a provider key."""

import ipaddress
import json
import math
import re
import socket
import ssl
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from html.parser import HTMLParser
from http.client import HTTPException, HTTPSConnection
from io import BytesIO
from pathlib import Path
from urllib.parse import parse_qs, quote, urljoin, urlsplit

import numpy as np
from PIL import Image, ImageOps

from .portrait_desk import _replace

LOCK = threading.RLock()
MAX_PAGE = 3_500_000
MAX_IMAGE = 9_000_000


def public_endpoint(url):
    if (
        not isinstance(url, str)
        or len(url) > 2048
        or any(ord(c) < 32 or c == "\\" for c in url)
    ):
        raise ValueError("Use a public HTTPS portfolio address.")
    u = urlsplit(url)
    if (
        u.scheme != "https"
        or u.port not in (None, 443)
        or u.username is not None
        or not u.hostname
        or "%" in u.hostname
        or u.hostname.endswith((".local", ".internal", ".localhost"))
    ):
        raise ValueError("Use a public HTTPS portfolio address without credentials.")
    ips = [
        ipaddress.ip_address(item[4][0])
        for item in socket.getaddrinfo(u.hostname, 443, type=socket.SOCK_STREAM)
    ]
    if not ips or any(
        not a.is_global
        or a.is_multicast
        or a.is_reserved
        or (
            a.version == 6
            and (
                a.ipv4_mapped
                or a.sixtofour
                or a.teredo
                or a in ipaddress.ip_network("64:ff9b::/96")
            )
        )
        for a in ips
    ):
        raise ValueError("Only public portfolio sites are supported.")
    return u, str(min(ips, key=lambda a: a.version))


class DirectHTTPS(HTTPSConnection):
    def connect(self):
        # Preserve the requested certificate name but connect only to the checked IP.
        raw = socket.create_connection((self.address, 443), timeout=self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except Exception:
            raw.close()
            raise


def fetch(url, page=False):
    limit = MAX_PAGE if page else MAX_IMAGE
    deadline = time.monotonic() + 14
    for _ in range(4):
        u, address = public_endpoint(url)
        conn = DirectHTTPS(
            u.hostname, 443, timeout=6, context=ssl.create_default_context()
        )
        conn.address = address
        try:
            path = quote(u.path or "/", safe="/%+-_.~!$&'()*,:;=@")
            if u.query:
                path += "?" + quote(u.query, safe="&=?+%:/,;@")
            conn.request(
                "GET",
                path,
                headers={
                    "User-Agent": "StudioYPhoto/1.0 (portfolio preview)",
                    "Accept": "text/html"
                    if page
                    else "image/jpeg,image/webp,image/png",
                },
            )
            reply = conn.getresponse()
            if reply.status in (301, 302, 303, 307, 308):
                url = urljoin(url, reply.getheader("Location", ""))
                continue
            mime = reply.getheader("Content-Type", "").split(";")[0].lower().strip()
            valid = (
                ("text/html", "application/xhtml+xml")
                if page
                else ("image/jpeg", "image/webp", "image/png")
            )
            if reply.status != 200 or mime not in valid or (reply.length or 0) > limit:
                break
            data = bytearray()
            while len(data) <= limit and time.monotonic() < deadline:
                part = reply.read1(65536)
                if not part:
                    return url, bytes(data)
                data.extend(part)
            break
        finally:
            conn.close()
    raise ValueError("Could not load this public portfolio. Use a direct gallery page.")


class Gallery(HTMLParser):
    def __init__(self, url):
        super().__init__()
        self.base = url
        self.images = []

    def handle_starttag(self, tag, attrs):
        if tag != "img" or len(self.images) >= 30:
            return
        a = dict(attrs)
        src = a.get("data-src") or a.get("src") or ""
        if not src or src.startswith(("data:", "blob:")):
            return
        url = urljoin(self.base, src)
        u = urlsplit(url)
        if u.path == "/_next/image" and u.hostname == urlsplit(self.base).hostname:
            original = parse_qs(u.query).get("url", [""])[0]
            if original.startswith("/") and not original.startswith("//"):
                url = urljoin(self.base, original)
        if (
            urlsplit(url).scheme != "https"
            or url in self.images
            or re.search(
                r"logo|sprite|avatar|favicon|/brand/|/icons?/|\.svg\b|pixel\.gif",
                url,
                re.IGNORECASE,
            )
        ):
            return
        self.images.append(url)


def features(image):
    image = image.copy()
    image.thumbnail((128, 128))
    a = np.asarray(image.convert("RGB"), dtype=np.float32) / 255.0
    y = a @ np.array([0.2126, 0.7152, 0.0722])
    sat = np.ptp(a, axis=2)
    mid = (y > 0.25) & (y < 0.92) & (sat < 0.24)
    neutral = (a[:, :, 0] - a[:, :, 2])[mid]
    return {
        "light": float(np.mean(y)),
        "contrast": float(np.std(y)),
        "chroma": float(np.mean(sat)),
        "warmth": float(np.median(neutral)) if len(neutral) > 64 else None,
        "high": float(np.mean(y > 0.96)),
        "mono": bool(np.mean(sat) < 0.022),
    }


def preview_image(data):
    with Image.open(BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as src:
        if (
            src.width * src.height > 36_000_000
            or min(src.size) < 220
            or max(src.size) > 4 * min(src.size)
        ):
            raise ValueError("Choose a photograph.")
        src.draft("RGB", (1000, 1000))
        image = ImageOps.exif_transpose(src).convert("RGB")
        image.thumbnail((900, 900))
        image.info.clear()
        buf = BytesIO()
        image.save(buf, format="JPEG", quality=91)
        return buf.getvalue(), features(image)


def clean(url):
    u = urlsplit(url)
    return "https://" + u.hostname + u.path


class Looks:
    def __init__(self, root):
        self.root = Path(root) / "Look Library"
        self.index = self.root / "library.json"
        self.pending = {}

    def current(self):
        with LOCK:
            return (
                json.loads(self.index.read_text())
                if self.index.exists()
                else {"version": 0, "photos": [], "history": []}
            )

    def discover(self, url):
        if not isinstance(url, str):
            raise TypeError("Enter a portfolio address.")
        url = url.strip()
        if "://" not in url:
            url = "https://" + url
        if urlsplit(url).query or urlsplit(url).fragment:
            raise ValueError("Use the public page address without query parameters.")
        base, html = fetch(url, page=True)
        gallery = Gallery(base)
        gallery.feed(html.decode("utf-8", errors="replace"))

        def load(src):
            try:
                src, data = fetch(src)
                preview, signature = preview_image(data)
                key = sha256(preview).hexdigest()
                return (
                    dict(id=key, page=clean(base), source=clean(src), **signature),
                    preview,
                )
            except (
                OSError,
                ValueError,
                OverflowError,
                HTTPException,
                Image.DecompressionBombError,
                SyntaxError,
            ):
                return None

        images = {}
        with ThreadPoolExecutor(4) as pool:
            for result in pool.map(load, gallery.images[:20]):
                if result:
                    images[result[0]["id"]] = result
        if not images:
            raise ValueError(
                "No usable photos found. Try a public gallery with standard image tags."
            )
        with LOCK:
            ticket = uuid.uuid4().hex
            self.pending = {ticket: (time.monotonic() + 900, images)}
        return {
            "ticket": ticket,
            "photos": [row for row, _ in images.values()],
            "page": clean(base),
        }

    def image(self, key, ticket=None):
        if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{64}", key):
            raise ValueError("Invalid photo.")
        with LOCK:
            if ticket:
                expires, images = self.pending[ticket]
                if expires < time.monotonic():
                    raise ValueError("Preview expired. Load the address again.")
                return images[key][1]
            if not any(p["id"] == key for p in self.current()["photos"]):
                raise ValueError("Not in the active library.")
            data = (self.root / (key + ".jpg")).read_bytes()
            if sha256(data).hexdigest() != key:
                raise ValueError("The saved preview changed.")
            return data

    def change(self, version, action, ids, ticket=None):
        with LOCK:
            state = self.current()
            if version != state["version"]:
                raise ValueError("Library changed. Reopen it and try again.")
            old = state["photos"]
            index = {item["id"]: item for item in old}
            self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
            if action == "add":
                if (
                    not ticket
                    or not ids
                    or len(set(ids)) != len(ids)
                    or len(set(ids) | index.keys()) > 100
                ):
                    raise ValueError("Select photos. The library holds up to 100.")
                for key in ids:
                    data = self.image(key, ticket)
                    item = self.pending[ticket][1][key][0]
                    if key not in index:
                        _replace(self.root / (key + ".jpg"), data)
                        index[key] = item
            elif action == "remove" and ids and set(ids) <= index.keys():
                for key in ids:
                    index.pop(key, None)
            elif action == "reset":
                index = {}
            elif action == "undo" and state["history"]:
                index = {p["id"]: p for p in state["history"][-1]}
            else:
                raise ValueError("This change is unavailable.")
            photos = list(index.values())
            if photos != old:
                history = (
                    state["history"][:-1]
                    if action == "undo"
                    else [*state["history"], old][-10:]
                )
                state = {"version": version + 1, "photos": photos, "history": history}
                _replace(self.index, json.dumps(state, allow_nan=False).encode())
            if ticket:
                self.pending.pop(ticket, None)
            return state


def recommendation(image, photos, tags=()):
    current = features(image)
    peers = [p for p in photos if p["mono"] == current["mono"]]
    if not peers:
        raise ValueError("Add a reference with the same color treatment first.")
    tags = set(tags)

    def distance(p):
        relevant = set(p.get("tags", []))
        overlap = (
            len(tags & relevant) / max(1, len(tags | relevant))
            if tags and relevant
            else 0
        )
        return (
            -0.08 * overlap
            + abs(current["light"] - p["light"])
            + abs(current["contrast"] - p["contrast"])
            + abs(current["chroma"] - p["chroma"])
        )

    neighbors = sorted(peers, key=distance)[:5]
    target = float(np.median([p["light"] for p in neighbors]))
    weak = len(neighbors) < 3 or distance(neighbors[0]) > 0.24 or current["mono"]
    # A finished photograph has no paired RAW. Suggest one bounded correction.
    delta = math.log2(max(target, 0.05) / max(current["light"], 0.05)) * 0.65
    limit = 0.12 if weak else 0.35
    return {
        "references": [p["id"] for p in neighbors],
        "weak": weak,
        "exposure": round(
            float(np.clip(delta, -limit, 0 if current["high"] > 0.04 else limit)), 2
        ),
    }

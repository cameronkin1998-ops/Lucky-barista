#!/usr/bin/env python3
"""Publish Lucky Barista Pins through the Pinterest API v5.

Needs env var PINTEREST_ACCESS_TOKEN with scopes boards:read, boards:write, pins:read,
pins:write, user_accounts:read, from a Pinterest app with **Standard** access (a Trial
app's Pins are sandbox-only, visible to nobody but you). Store it in the cloud
environment settings, never in chat or the repo.

The queue is a CSV (default /mnt/project-files/pinterest/queue.csv) with these columns:
  publish_at   ISO time in UTC; a row is due once this has passed
  media_type   image | carousel | video
  media_urls   public URL(s); carousel = 2-5 URLs separated by " | "
  cover_url    video only: cover image URL
  title, description, link, alt_text, board, keywords
  ai           none | ai_modified | synthetic_performer  (AI disclosure Pinterest shows)
  status       queued -> posted | failed | skipped
  pin_id, posted_at, error   filled in by this script

Usage:
  python3 pinterest_post.py boards                     # list boards and ids
  python3 pinterest_post.py due [--queue Q] [--max 3] [--dry-run]
  python3 pinterest_post.py check                      # token, account type, scopes
"""
import argparse, csv, datetime as dt, json, os, pathlib, sys, time, urllib.error, urllib.request

API = "https://api.pinterest.com/v5"
QUEUE = pathlib.Path("/mnt/project-files/pinterest/queue.csv")
FIELDS = ["publish_at", "media_type", "media_urls", "cover_url", "title", "description", "link",
          "alt_text", "board", "keywords", "ai", "product_handle", "source", "status", "pin_id",
          "posted_at", "error"]
AI = {"ai_modified": ["AI_MODIFIED"], "synthetic_performer": ["AI_MODIFIED", "SYNTHETIC_PERFORMER"]}


def token():
    t = os.environ.get("PINTEREST_ACCESS_TOKEN")
    if not t:
        sys.exit("PINTEREST_ACCESS_TOKEN is not set (cloud environment settings).")
    return t


def call(method, path, body=None, query=""):
    req = urllib.request.Request(f"{API}{path}{query}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {token()}",
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {path} -> {e.code}: {e.read().decode()[:400]}")


def boards():
    out, bookmark = {}, None
    while True:
        q = "?page_size=100" + (f"&bookmark={bookmark}" if bookmark else "")
        r = call("GET", "/boards", query=q)
        for b in r.get("items", []):
            out[b["name"].strip().lower()] = b["id"]
        bookmark = r.get("bookmark")
        if not bookmark:
            return out


def board_id(name, cache):
    key = name.strip().lower()
    if key not in cache:
        b = call("POST", "/boards", {"name": name.strip(), "privacy": "PUBLIC"})
        cache[key] = b["id"]
        print(f"  created board {name!r}")
    return cache[key]


def upload_video(url):
    """Register a video upload, send the file to Pinterest's S3 URL, wait until processed."""
    import urllib.parse, uuid
    reg = call("POST", "/media", {"media_type": "video"})
    video = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}),
                                   timeout=120).read()
    boundary = uuid.uuid4().hex
    parts = []
    for k, v in reg["upload_parameters"].items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="v.mp4"\r\n'
                 f"Content-Type: video/mp4\r\n\r\n".encode() + video + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    up = urllib.request.Request(reg["upload_url"], data=b"".join(parts), method="POST",
                                headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    urllib.request.urlopen(up, timeout=300).read()
    for _ in range(60):
        st = call("GET", f"/media/{reg['media_id']}")
        if st.get("status") == "succeeded":
            return reg["media_id"]
        if st.get("status") == "failed":
            raise RuntimeError(f"video processing failed: {st}")
        time.sleep(10)
    raise RuntimeError("video still processing after 10 minutes")


def media_source(row):
    urls = [u.strip() for u in row["media_urls"].split("|") if u.strip()]
    kind = row["media_type"].strip().lower()
    if kind == "image":
        return {"source_type": "image_url", "url": urls[0]}
    if kind == "carousel":
        if not 2 <= len(urls) <= 5:
            raise ValueError("carousel needs 2-5 image URLs")
        return {"source_type": "multiple_image_urls", "items": [{"url": u} for u in urls]}
    if kind == "video":
        if not row.get("cover_url"):
            raise ValueError("video needs cover_url")
        return {"source_type": "video_id", "media_id": upload_video(urls[0]),
                "cover_image_url": row["cover_url"]}
    raise ValueError(f"unknown media_type {kind!r}")


def validate(row):
    for f in ("title", "link", "board", "media_urls"):
        if not row.get(f, "").strip():
            raise ValueError(f"missing {f}")
    if len(row["title"]) > 100 or len(row.get("description", "")) > 800:
        raise ValueError("title > 100 or description > 800 chars")
    if not row["link"].startswith("https://www.luckybarista.com/"):
        raise ValueError("link must point to luckybarista.com")


def post_row(row, cache):
    validate(row)
    body = {"board_id": board_id(row["board"], cache), "title": row["title"],
            "description": row.get("description", ""), "link": row["link"],
            "alt_text": row.get("alt_text") or row["title"], "media_source": media_source(row)}
    ai = AI.get(row.get("ai", "none").strip().lower())
    if ai:
        body["ai_disclosures"] = {"values": ai}
    return call("POST", "/pins", body)["id"]


def load(q):
    with q.open(newline="") as f:
        return list(csv.DictReader(f))


def save(q, rows):
    tmp = q.with_suffix(".tmp")
    with tmp.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader(); w.writerows(rows)
    tmp.replace(q)


def due(a):
    q = pathlib.Path(a.queue)
    rows = load(q)
    now = dt.datetime.now(dt.timezone.utc)
    todo = [r for r in rows if r.get("status", "queued") in ("", "queued")
            and dt.datetime.fromisoformat(r["publish_at"].replace("Z", "+00:00")).astimezone(dt.timezone.utc) <= now]
    todo = todo[: a.max]
    print(f"{len(todo)} due Pins (max {a.max})")
    cache = {} if a.dry_run else boards()
    for r in todo:
        try:
            if a.dry_run:
                validate(r); print("  OK (dry run):", r["title"]); continue
            r["pin_id"] = post_row(r, cache)
            r["status"], r["posted_at"], r["error"] = "posted", now.isoformat(timespec="seconds"), ""
            print(f"  posted {r['pin_id']}: {r['title']}")
        except Exception as e:  # keep going; the failure is recorded on the row
            r["status"], r["error"] = "failed", str(e)[:300]
            print(f"  FAILED {r['title']}: {e}")
        if not a.dry_run:
            save(q, rows)  # save after each Pin so a crash never re-posts
            time.sleep(2)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("boards"); sub.add_parser("check")
    d = sub.add_parser("due")
    d.add_argument("--queue", default=str(QUEUE))
    d.add_argument("--max", type=int, default=3, help="cap per run (Pinterest flags bursts)")
    d.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if a.cmd == "boards":
        for name, i in sorted(boards().items()):
            print(i, name)
    elif a.cmd == "check":
        acct = call("GET", "/user_account")
        print("account:", acct.get("username"), "| type:", acct.get("account_type"))
        print("boards:", len(boards()))
    else:
        due(a)


if __name__ == "__main__":
    main()

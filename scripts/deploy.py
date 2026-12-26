#!/usr/bin/env python3
"""Publish the built site to GitHub Pages (abdulsalah22a/read-german) in one commit.

Uses the GitHub REST API, so no git remote is needed. The token comes from
$GITHUB_TOKEN or from /workspace/.secrets/gh-token.

Only files whose git blob hash differs from the live tree are uploaded, so a
daily update costs a handful of requests. Large first-time uploads can be run
again: it resumes where the previous run stopped.

Usage:
    python3 scripts/deploy.py "Tag 4"
"""
import base64
import hashlib
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

OWNER = "abdulsalah22a"
REPO = "read-german"
BRANCH = "main"
ROOT = pathlib.Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git"}
CACHE = ROOT / ".deploy-cache.json"
MAX_BLOBS_PER_RUN = int(os.environ.get("MAX_BLOBS", "220"))


def token():
    t = os.environ.get("GITHUB_TOKEN")
    if t:
        return t.strip()
    p = pathlib.Path("/workspace/.secrets/gh-token")
    if p.exists():
        return p.read_text().strip()
    sys.exit("no GitHub token: set GITHUB_TOKEN or /workspace/.secrets/gh-token")


TOK = token()


def api(method, path, body=None, ok=(200, 201)):
    url = "https://api.github.com" + path
    data = json.dumps(body).encode() if body is not None else None
    for attempt in range(6):
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Authorization", "Bearer " + TOK)
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("Content-Type", "application/json")
        req.add_header("User-Agent", "instinct-deploy")
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw else None)
        except urllib.error.HTTPError as e:
            payload = e.read()
            try:
                parsed = json.loads(payload)
            except Exception:
                parsed = {"raw": payload[:300].decode(errors="replace")}
            if e.code in ok:
                return e.code, parsed
            if e.code in (403, 429) and attempt < 5:
                time.sleep(15 * (attempt + 1))
                continue
            return e.code, parsed
        except (urllib.error.URLError, TimeoutError):
            if attempt < 5:
                time.sleep(5 * (attempt + 1))
                continue
            raise
    return 0, None


def blob_sha(path):
    data = path.read_bytes()
    h = hashlib.sha1()
    h.update(b"blob %d\0" % len(data))
    h.update(data)
    return h.hexdigest(), data


def local_files():
    out = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            if fn.endswith(".part") or fn == ".DS_Store" or fn == ".deploy-cache.json":
                continue
            full = pathlib.Path(dirpath) / fn
            out.append((full.relative_to(ROOT).as_posix(), full))
    return sorted(out)


def main():
    message = sys.argv[1] if len(sys.argv) > 1 else "Neue Texte"
    status, repo = api("GET", "/repos/%s/%s" % (OWNER, REPO), ok=(200, 404))
    if status == 404:
        api("POST", "/user/repos", {
            "name": REPO,
            "description": "Deutsch lesen — taeglich drei B2-Texte mit Wortschatz und Aussprache",
            "private": False, "has_issues": False, "has_wiki": False, "has_projects": False,
        })
        print("created repo")

    head = base_tree = None
    status, ref = api("GET", "/repos/%s/%s/git/ref/heads/%s" % (OWNER, REPO, BRANCH), ok=(200, 404))
    if status == 200 and ref:
        head = ref["object"]["sha"]
        status, commit = api("GET", "/repos/%s/%s/git/commits/%s" % (OWNER, REPO, head))
        base_tree = commit["tree"]["sha"]
    else:
        api("PUT", "/repos/%s/%s/contents/README.md" % (OWNER, REPO), {
            "message": "init", "content": base64.b64encode(b"# Deutsch lesen\n").decode(),
            "branch": BRANCH})
        status, ref = api("GET", "/repos/%s/%s/git/ref/heads/%s" % (OWNER, REPO, BRANCH))
        head = ref["object"]["sha"]
        status, commit = api("GET", "/repos/%s/%s/git/commits/%s" % (OWNER, REPO, head))
        base_tree = commit["tree"]["sha"]
        print("repo initialised")

    live = {}
    if base_tree:
        status, tree = api("GET", "/repos/%s/%s/git/trees/%s?recursive=1" % (OWNER, REPO, base_tree))
        if status == 200:
            for e in tree.get("tree", []):
                if e["type"] == "blob":
                    live[e["path"]] = e["sha"]

    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    todo, same = [], 0
    for rel, full in local_files():
        sha, _ = blob_sha(full)
        if live.get(rel) == sha or cache.get(rel) == sha:
            same += 1
        else:
            todo.append((rel, full, sha))
    print("%d files: %d unchanged, %d to upload" % (same + len(todo), same, len(todo)))

    batch = todo[:MAX_BLOBS_PER_RUN]
    entries = []
    failed = []

    def upload(item):
        rel, full, sha = item
        _, data = blob_sha(full)
        s, b = api("POST", "/repos/%s/%s/git/blobs" % (OWNER, REPO),
                   {"content": base64.b64encode(data).decode(), "encoding": "base64"})
        if s != 201:
            failed.append((rel, s))
            return None
        cache[rel] = sha
        if len(cache) % 40 == 0:
            CACHE.write_text(json.dumps(cache))
        return {"path": rel, "mode": "100644", "type": "blob", "sha": b["sha"]}

    with ThreadPoolExecutor(max_workers=int(os.environ.get("WORKERS", "5"))) as pool:
        for res in pool.map(upload, batch):
            if res:
                entries.append(res)
    CACHE.write_text(json.dumps(cache))
    print("uploaded %d/%d blobs (%d cached)" % (len(entries), len(batch), len(cache)))

    if failed:
        print("failed:", failed[:5])
    if len(todo) > MAX_BLOBS_PER_RUN:
        print("MORE_TO_UPLOAD", len(todo) - MAX_BLOBS_PER_RUN, "— run again")
        return 2
    if not entries:
        print("nothing to publish")
        return 0

    body = {"tree": entries}
    if base_tree:
        body["base_tree"] = base_tree
    s, t = api("POST", "/repos/%s/%s/git/trees" % (OWNER, REPO), body)
    if s != 201:
        raise SystemExit("tree failed: %s %s" % (s, t))
    s, c = api("POST", "/repos/%s/%s/git/commits" % (OWNER, REPO),
               {"message": message, "tree": t["sha"], "parents": [head] if head else []})
    if s != 201:
        raise SystemExit("commit failed: %s %s" % (s, c))
    if head:
        s, r = api("PATCH", "/repos/%s/%s/git/refs/heads/%s" % (OWNER, REPO, BRANCH),
                   {"sha": c["sha"], "force": False})
    else:
        s, r = api("POST", "/repos/%s/%s/git/refs" % (OWNER, REPO),
                   {"ref": "refs/heads/" + BRANCH, "sha": c["sha"]})
    if s not in (200, 201):
        raise SystemExit("ref update failed: %s %s" % (s, r))
    print("commit", c["sha"][:10], "on", BRANCH)

    s, pages = api("GET", "/repos/%s/%s/pages" % (OWNER, REPO), ok=(200, 404))
    if s == 404:
        s, pages = api("POST", "/repos/%s/%s/pages" % (OWNER, REPO),
                       {"source": {"branch": BRANCH, "path": "/"}})
        print("pages enabled:", s)
    print("https://%s.github.io/%s/" % (OWNER, REPO))
    return 0


if __name__ == "__main__":
    sys.exit(main())

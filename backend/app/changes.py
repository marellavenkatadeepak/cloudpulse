"""Correlate public default-branch changes. Only public patches go to CodeLens."""
import re
from datetime import timedelta

import httpx

REVIEW = "https://codelens-api-chi.vercel.app/api/reviews/change"
DEMO = "marellavenkatadeepak/cloudpulse-sre-demo"


def iso(t):
    return t.replace(microsecond=0).isoformat() + "Z"


def correlate(repo, start, path=""):
    out = {"repo": repo, "commits": [], "review": None, "proposal": None, "gaps": []}
    if not repo:
        out["gaps"].append("No public repository mapped. Code changes were not checked.")
        return out
    try:
        with httpx.Client(timeout=8, base_url="https://api.github.com/repos/" + repo + "/") as api:
            params = {"until": iso(start), "since": iso(start - timedelta(hours=24)), "per_page": 5}
            if path:
                params["path"] = path
            rows = api.get("commits", params=params).raise_for_status().json()
            for row in rows:
                out["commits"].append({"sha": row["sha"], "when": row["commit"]["committer"]["date"],
                                       "title": row["commit"]["message"].split("\n")[0][:120]})
            if not rows:
                out["gaps"].append("No matching commits in the preceding 24 hours.")
                return out
            sha = rows[0]["sha"]
            if not re.fullmatch("[a-f0-9]{40}", sha):
                raise ValueError()
            change = api.get("commits/" + sha).raise_for_status().json()
            files = change["files"]
            patches = [{"path": f["filename"][:300], "diff": f["patch"][:10000]}
                       for f in files[:8] if f.get("patch")]
            complete = (0 < len(files) == len(patches) and
                        all(f["status"] == "modified" and len(f["patch"]) <= 10000
                            and len(f["filename"]) <= 300 and not f["filename"].startswith(".github/")
                            and (not path or f["filename"].startswith(path.rstrip("/")+"/") or f["filename"] == path)
                            for f in files))
            if not complete or len(change["parents"]) != 1:
                out["gaps"].append("Automatic rollback requires a single parent and up to eight modified text files in scope.")
            if not patches:
                out["gaps"].append("No text patch to review.")
                return out
    except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError):
        out["gaps"].append("GitHub unavailable. Check the public repo, path and API quota.")
        return out
    try:
        for attempt in range(2):
            try:
                result = httpx.post(REVIEW, json={"files": patches}, timeout=15)
                if result.status_code in (502, 503, 504) and not attempt:
                    continue
                review = result.raise_for_status().json()
                break
            except (httpx.TimeoutException, httpx.NetworkError):
                if attempt:
                    raise
        if review["engine"] != "CodeLens" or not isinstance(review["findings"], list):
            raise ValueError()
        out["review"] = review
    except (httpx.HTTPError, ValueError, TypeError, KeyError):
        out["gaps"].append("CodeLens review unavailable. Retry before proposing a rollback.")
        return out
    if complete and len(change["parents"]) == 1:
        out["proposal"] = {"repo": repo, "sha": sha, "parent": change["parents"][0]["sha"], "files": patches}
    return out

"""Fetch public GitHub activity and merge it into site/data/events.json.
Stores names and titles only, never file contents or diffs."""
import json, os, urllib.error, urllib.request
from datetime import datetime, timezone
from pathlib import Path

USER = os.environ.get("GH_USER", "notamitgamer")
API = "https://api.github.com"
OUT = Path("site/data/events.json")
KEEP = 2000

def get(path):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": USER}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    with urllib.request.urlopen(urllib.request.Request(API + path, headers=headers), timeout=30) as r:
        return json.load(r)

def first_line(text):
    return (text or "").strip().split("\n")[0][:140]

def push_details(repo, p):
    """Commit messages and file names. Returns {} if GitHub no longer has them."""
    before, head = p.get("before", ""), p.get("head", "")
    try:
        if before.strip("0"):
            data = get(f"/repos/{repo}/compare/{before}...{head}")
            commits = data.get("commits", [])
        else:
            data = get(f"/repos/{repo}/commits/{head}")
            commits = [data]
    except urllib.error.HTTPError as e:
        if e.code in (404, 409, 422):
            return {}
        raise
    return {
        "commits": [first_line(c["commit"]["message"]) for c in commits][-20:],
        "files": [{"name": f["filename"], "status": f["status"]} for f in data.get("files", [])][:50],
    }

def add_pr_titles(events):
    """The events feed leaves out PR titles, so look up the missing ones."""
    titles, changed = {}, False
    for e in events:
        if e["kind"] != "pr" or e["title"]:
            continue
        repo, n = e["repo"], e["url"].rsplit("/", 1)[-1]
        if (repo, n) not in titles:
            try:
                titles[repo, n] = first_line(get(f"/repos/{repo}/pulls/{n}")["title"])
            except urllib.error.HTTPError as err:
                print(f"no title for {repo}#{n}: HTTP {err.code}")
                if err.code in (403, 429):  # rate limited; the next run continues
                    break
                titles[repo, n] = ""
        if titles[repo, n]:
            e["title"], changed = titles[repo, n], True
    return changed

def convert(e):
    kind, p, repo = e["type"], e.get("payload", {}), e["repo"]["name"]
    item = {"id": e["id"], "time": e["created_at"], "repo": repo,
            "url": f"https://github.com/{repo}", "title": ""}
    action = p.get("action", "")
    issue, pr = p.get("issue") or {}, p.get("pull_request") or {}
    comment = p.get("comment") or {}
    if kind == "PushEvent":
        branch = p.get("ref", "").removeprefix("refs/heads/")
        item.update(kind="push", text=f"pushed to {branch}", **push_details(repo, p))
        item["url"] += f"/commit/{p.get('head', '')}"
    elif kind in ("PullRequestEvent", "PullRequestReviewEvent", "PullRequestReviewCommentEvent"):
        n = pr.get("number") or p.get("number")
        if kind == "PullRequestEvent":
            if action == "closed" and pr.get("merged"):
                action = "merged"
            text = f"{action} PR #{n}"
        elif kind == "PullRequestReviewEvent":
            state = (p.get("review") or {}).get("state", "").replace("_", " ").lower()
            text = f"reviewed PR #{n} ({state})"
        else:
            text = f"commented on code in PR #{n}"
        item.update(kind="pr", text=text, title=first_line(pr.get("title")), url=item["url"] + f"/pull/{n}")
    elif kind in ("IssuesEvent", "IssueCommentEvent"):
        n = issue.get("number")
        thing = "PR" if issue.get("pull_request") else "issue"
        text = f"commented on {thing} #{n}" if kind == "IssueCommentEvent" else f"{action} issue #{n}"
        if p.get("label"):
            text += f" ({p['label']['name']})"
        item.update(kind="issue" if kind == "IssuesEvent" else "comment", text=text,
                    title=first_line(issue.get("title")),
                    url=comment.get("html_url") or issue.get("html_url") or item["url"])
    elif kind in ("CreateEvent", "DeleteEvent"):
        verb = "created" if kind == "CreateEvent" else "deleted"
        item.update(kind="other", text=f"{verb} {p.get('ref_type')} {p.get('ref') or ''}".strip())
    else:
        names = {"WatchEvent": "starred", "ForkEvent": "forked", "ReleaseEvent": "published a release in",
                 "PublicEvent": "made public", "CommitCommentEvent": "commented on a commit in",
                 "MemberEvent": "changed members of", "GollumEvent": "edited the wiki of"}
        item.update(kind="other", text=names.get(kind, kind))
    return item

CALENDAR = Path("site/data/calendar.json")
QUERY = """query($login:String!){user(login:$login){contributionsCollection{contributionCalendar{
weeks{contributionDays{date contributionCount contributionLevel}}}}}}"""
LEVELS = ["NONE", "FIRST_QUARTILE", "SECOND_QUARTILE", "THIRD_QUARTILE", "FOURTH_QUARTILE"]

def graphql(query, variables):
    req = urllib.request.Request(API + "/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": "Bearer " + os.environ.get("GITHUB_TOKEN", ""), "User-Agent": USER})
    with urllib.request.urlopen(req, timeout=30) as r:
        body = json.load(r)
    if body.get("errors"):
        raise RuntimeError(body["errors"])
    return body["data"]

def update_calendar():
    """The last year of the profile's contribution graph: date -> [count, level]."""
    weeks = graphql(QUERY, {"login": USER})["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
    days = {d["date"]: [d["contributionCount"], LEVELS.index(d["contributionLevel"])]
            for w in weeks for d in w["contributionDays"]}
    CALENDAR.parent.mkdir(parents=True, exist_ok=True)
    CALENDAR.write_text(json.dumps(days, separators=(",", ":")) + "\n")
    print(f"calendar: {len(days)} days")

def write_status():
    """Deployed with the site but not committed, so every run can update it."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    Path("site/data/status.json").write_text(json.dumps({"checked": now}) + "\n")

def main():
    update_calendar()
    write_status()
    old = json.loads(OUT.read_text())["events"] if OUT.exists() else []
    seen = {e["id"] for e in old}
    new = []
    for page in (1, 2, 3):
        batch = get(f"/users/{USER}/events/public?per_page=100&page={page}")
        fresh = [e for e in batch if e["id"] not in seen]
        new += [convert(e) for e in fresh]
        if len(batch) < 100 or len(fresh) < len(batch):
            break
    events = sorted(new + old, key=lambda e: (e["time"], e["id"]), reverse=True)[:KEEP]
    if not add_pr_titles(events) and not new:
        print("nothing new")
        return
    OUT.parent.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    OUT.write_text(json.dumps({"updated": now, "events": events}, indent=1) + "\n")
    print(f"added {len(new)} events")

if __name__ == "__main__":
    main()

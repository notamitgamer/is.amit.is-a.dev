"""One-time import of the past year's public commits, PRs, reviews and issues.
Skips itself once site/data/history.json exists. Comments are not available this way."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import fetch

OUT = Path("site/data/history.json")
REPO = "repository{nameWithOwner isPrivate}"
LISTS = {
    "pullRequestContributions": "occurredAt pullRequest{number title url " + REPO + "}",
    "pullRequestReviewContributions": "occurredAt pullRequestReview{url state} pullRequest{number title url " + REPO + "}",
    "issueContributions": "occurredAt issue{number title url " + REPO + "}",
}

def ask(selection, start, end, cursor=None):
    query = ("query($login:String!,$from:DateTime!,$to:DateTime!,$after:String){user(login:$login){"
             "contributionsCollection(from:$from,to:$to){" + selection + "}}}")
    if "$after" not in selection:
        query = query.replace(",$after:String", "")
    variables = {"login": fetch.USER, "from": start, "to": end}
    if cursor:
        variables["after"] = cursor
    return fetch.graphql(query, variables)["user"]["contributionsCollection"]

def commits(start, end):
    selection = ("commitContributionsByRepository(maxRepositories:100){" + REPO +
                 " contributions(first:100){nodes{occurredAt commitCount}}}")
    for group in ask(selection, start, end)["commitContributionsByRepository"]:
        repo = group["repository"]
        if repo["isPrivate"]:
            continue
        name = repo["nameWithOwner"]
        for n in group["contributions"]["nodes"]:
            count = n["commitCount"]
            yield {"id": f"c-{name}-{n['occurredAt']}", "time": n["occurredAt"], "repo": name,
                   "kind": "push", "text": f"made {count} commit{'' if count == 1 else 's'}",
                   "title": "", "url": f"https://github.com/{name}/commits"}

def items(field, start, end):
    cursor = None
    while True:
        selection = f"{field}(first:100,after:$after){{pageInfo{{hasNextPage endCursor}} nodes{{{LISTS[field]}}}}}"
        page = ask(selection, start, end, cursor)[field]
        for n in page["nodes"]:
            thing = n.get("pullRequest") or n.get("issue")
            if not thing or thing["repository"]["isPrivate"]:
                continue
            review = n.get("pullRequestReview")
            number = thing["number"]
            if review:
                text = f"reviewed PR #{number} ({review['state'].replace('_', ' ').lower()})"
            elif "pullRequest" in n:
                text = f"opened PR #{number}"
            else:
                text = f"opened issue #{number}"
            url = (review or thing)["url"]
            yield {"id": f"{field}-{url}", "time": n["occurredAt"], "repo": thing["repository"]["nameWithOwner"],
                   "kind": "issue" if "issue" in n else "pr", "text": text,
                   "title": fetch.first_line(thing["title"]), "url": url}
        if not page["pageInfo"]["hasNextPage"]:
            return
        cursor = page["pageInfo"]["endCursor"]

def main():
    if OUT.exists():
        return
    recent = json.loads(fetch.OUT.read_text())["events"]
    # stop where the detailed activity feed begins, so nothing is listed twice
    stop = min((e["time"] for e in recent), default="9999")[:10]
    end = datetime.now(timezone.utc).replace(microsecond=0)
    start = end - timedelta(days=370)
    found = {}
    while start < end:
        upto = min(start + timedelta(days=30), end)
        a, b = start.strftime("%Y-%m-%dT%H:%M:%SZ"), (upto - timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        for e in [*commits(a, b), *(x for f in LISTS for x in items(f, a, b))]:
            if e["time"][:10] < stop:
                found[e["id"]] = e
        start = upto
    events = sorted(found.values(), key=lambda e: e["time"], reverse=True)
    OUT.write_text(json.dumps(events, separators=(",", ":")) + "\n")
    print(f"history: {len(events)} entries")

if __name__ == "__main__":
    main()

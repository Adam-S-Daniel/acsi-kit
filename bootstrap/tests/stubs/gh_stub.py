#!/usr/bin/env python3
"""A stateful stand-in for the GitHub CLI, for tests only.

Every call appends its argv, as one JSON array per line, to $GH_LOG. State
(repos, settings, labels, environments, rulesets, variables, secrets, pull
requests) lives in the JSON file $GH_STUB_STATE, so a second run sees what
the first one wrote. A secret's value is stored only as a SHA-256, so no
secret text lands in any file.

User installations come from the state's "installations" list (a test
writes it): {"id", "app_id", "account": {"login"}, "repos": [full names]},
read only with GH_STUB_APP_USER_TOKEN=1 (gh's own sign-in gets GitHub's 403);
GH_STUB_INSTALLATIONS_STATUS=<code> answers that status instead.
`gh actions-lock` is stubbed too: --help exits 0 unless
GH_STUB_NO_ACTIONS_LOCK=1; --no-narrow appends GH_STUB_ACTIONS_LOCK_LINE (if
set) to .github/workflows/actions.lock in the current directory; --verify
exits GH_STUB_ACTIONS_LOCK_VERIFY (default 0).

Knobs: GH_STUB_DRIFT=1 makes a ruleset read-back drop its last rule.
GH_STUB_ENV_LIST_STATUS=<code> makes every environment secret/variable list
fail with that HTTP status. GH_STUB_REPO_STATUS=<owner>/<repo>=<code> makes a
read of that one repo answer that status.
GH_STUB_RENAMED=<owner>/<old>=<owner>/<new> answers every repos/<old>[/...]
call as repos/<new> (GitHub's redirect after a rename, which gh follows),
until a repo named <old> is created. --jq '.full_name // ""' on a repo read
prints just its full_name.
GH_STUB_GIT_REMOTES=<dir> answers a contents read from the bare repo
<dir>/<owner>/<repo>.git's default branch, so a test's merge is what GitHub sees.
GH_STUB_FAKE_PEM and GH_STUB_CLIENT_SECRET are what a manifest conversion
returns. `gh auth status` exits 0 (prints a fake token on stderr, which a test
checks is never shown) unless GH_STUB_AUTH=0. `gh api user` answers the login
GH_STUB_LOGIN (default acme-example); with -i it also sends the header
X-OAuth-Scopes: $GH_STUB_SCOPES (default "repo, workflow"; "none" sends no
such header, like a fine-grained token); --jq .login or --jq .id prints just
the login or its id (the id users/<login> gives).
GH_STUB_MERGE=merge|squash (with GH_STUB_GIT_REMOTES) is an owner who merges
every pull request `gh pr create` opened: after two reads of its branch it is
merged that way in the bare repo; a merged branch is deleted, a squashed one
is kept (GitHub keeps it by default), so its commits are there and not in
main's history. With
GH_STUB_GIT_REMOTES, `gh repo create` makes the bare repo and the first README
commit lands in it. `gh extension install` makes `gh actions-lock` available
under GH_STUB_NO_ACTIONS_LOCK=1.
repos/<r>/pulls lists the "prs" entries of a branch (see the code for how a
test makes one merge or close after some reads).
Errors look like gh's: a JSON body on stdout, "gh: ... (HTTP n)" on
stderr, exit 1.
"""
import base64
import hashlib, json, os, re, sys

argv = sys.argv[1:]
with open(os.environ["GH_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps(argv) + "\n")
STATE = os.environ["GH_STUB_STATE"]
try:
    st = json.load(open(STATE, encoding="utf-8"))
except FileNotFoundError:
    st = {}
for k in ("repos", "envs", "rulesets", "values", "prs", "apps"):
    st.setdefault(k, {})
st.setdefault("next_id", 1000)


def save():
    tmp = STATE + ".tmp"
    json.dump(st, open(tmp, "w", encoding="utf-8"), indent=1, sort_keys=True)
    os.replace(tmp, STATE)


def out(obj, code=0):
    save()
    print(json.dumps(obj))
    sys.exit(code)


def err(status, msg):
    save()
    print(json.dumps({"message": msg, "status": str(status), "secret_looking_body": "BODY-MUST-NOT-BE-PRINTED"}))
    print(f"gh: {msg} (HTTP {status})", file=sys.stderr)
    sys.exit(1)


def new_id():
    st["next_id"] += 1
    return st["next_id"]


def opt(args, name, default=None):
    if name in args:
        i = args.index(name)
        return args[i + 1]
    return default


def new_repo(full, visibility, readme):
    st["repos"][full] = {
        "full_name": full, "name": full.split("/")[1], "visibility": visibility,
        "private": visibility == "private", "default_branch": "main", "has_commits": readme,
        "allow_merge_commit": True, "allow_squash_merge": True, "allow_rebase_merge": True,
        "allow_auto_merge": False, "delete_branch_on_merge": False,
        "actions": {"enabled": True, "allowed_actions": "all", "sha_pinning_required": False},
        "workflow": {"default_workflow_permissions": "write", "can_approve_pull_request_reviews": True},
        "fork": {"approval_policy": "first_time_contributors"},
        "labels": [{"name": "bug"}, {"name": "enhancement"}],
    }


def bare_git(full, *args, stdin=None):
    """git in the test's bare repo for `full`; its stdout."""
    import subprocess
    who = {f"GIT_{a}_{b}": v for a in ("AUTHOR", "COMMITTER") for b, v in (("NAME", "stub"), ("EMAIL", "noreply@github.com"))}
    return subprocess.run(["git", f"--git-dir={os.environ['GH_STUB_GIT_REMOTES']}/{full}.git", *args], input=stdin,
                          capture_output=True, text=True, check=True, env={**os.environ, **who}).stdout.strip()


def git_merge(full, branch, how):
    """Merge `branch` into main in the bare repo as GitHub would; delete it after a merge commit."""
    tree = bare_git(full, "merge-tree", "--write-tree", "main", branch)
    parents = ["-p", bare_git(full, "rev-parse", "main")]
    if how == "merge":
        parents += ["-p", bare_git(full, "rev-parse", branch)]
    bare_git(full, "update-ref", "refs/heads/main", bare_git(full, "commit-tree", tree, *parents, "-m", f"{how} {branch}"))
    if how == "merge":
        bare_git(full, "update-ref", "-d", f"refs/heads/{branch}")


def repo_view(r):
    keys = ["full_name", "name", "visibility", "private", "default_branch", "allow_merge_commit",
            "allow_squash_merge", "allow_rebase_merge", "allow_auto_merge", "delete_branch_on_merge"]
    return {k: r[k] for k in keys}


def api(args):
    include = "-i" in args or "--include" in args
    jq = None
    if "--jq" in args:
        i = args.index("--jq")
        jq = args[i + 1]
        args = args[:i] + args[i + 2:]
    args = [a for a in args if a not in ("-i", "--include")]
    if args[:1] == ["user"]:
        login = os.environ.get("GH_STUB_LOGIN", "acme-example")
        uid = 5000 + sum(map(ord, login))   # the same id users/<login> gives
        if jq in (".login", ".id"):
            print(login if jq == ".login" else uid)
            sys.exit(0)
        scopes = os.environ.get("GH_STUB_SCOPES", "repo, workflow")
        if include:
            print("HTTP/2.0 200 OK")
            if scopes != "none":
                print("X-Oauth-Scopes: " + scopes)
            print("X-Accepted-Oauth-Scopes: ")
            print()
        print(json.dumps({"login": login, "id": uid, "secret_looking_body": "BODY-MUST-NOT-BE-PRINTED"}))
        sys.exit(0)
    method = (opt(args, "-X") or opt(args, "--method") or "GET").upper()
    body = None
    src = opt(args, "--input")
    if src is not None:
        body = json.load(sys.stdin if src == "-" else open(src, encoding="utf-8"))
    skip = {"-X", "--method", "--input", "-H"}
    pos, i = [], 0
    while i < len(args):
        if args[i] in skip:
            i += 2
            continue
        pos.append(args[i])
        i += 1
    path = pos[0].split("?")[0].strip("/")

    m = re.fullmatch(r"users/([^/]+)", path)
    if m:
        u = m.group(1)
        return out({"login": u, "id": 5000 + sum(map(ord, u)), "type": "User"})

    knob = os.environ.get("GH_STUB_REPO_STATUS", "")
    if knob and method == "GET" and path == "repos/" + knob.rsplit("=", 1)[0]:
        return err(int(knob.rsplit("=", 1)[1]), "Server Error")

    # Real GitHub answers 403 to gh's own (OAuth) sign-in here: the endpoint
    # takes a GitHub App user token. GH_STUB_APP_USER_TOKEN=1 stands for one.
    if path.startswith("user/installations") and os.environ.get("GH_STUB_INSTALLATIONS_STATUS"):
        return err(int(os.environ["GH_STUB_INSTALLATIONS_STATUS"]), "Bad credentials")
    if path.startswith("user/installations") and os.environ.get("GH_STUB_APP_USER_TOKEN") != "1":
        return err(403, "You must authenticate with an access token authorized to a GitHub App in order to list installations")
    if path == "user/installations":
        return out({"total_count": len(st.get("installations", [])),
                    "installations": [{k: v for k, v in i.items() if k != "repos"} for i in st.get("installations", [])]})
    m = re.fullmatch(r"user/installations/(\d+)/repositories", path)
    if m:
        for i in st.get("installations", []):
            if str(i["id"]) == m.group(1):
                return out({"total_count": len(i["repos"]), "repositories": [{"full_name": r} for r in i["repos"]]})
        return err(404, "Not Found")

    m = re.fullmatch(r"app-manifests/([^/]+)/conversions", path)
    if m and method == "POST":
        if m.group(1) == "expired":
            return err(404, "Not Found")
        n = len(st["apps"]) + 1
        app = {"id": 900000 + n, "slug": f"acme-example-app-{n}", "client_id": f"Iv23liExample{n}",
               "client_secret": os.environ.get("GH_STUB_CLIENT_SECRET", "fake-client-secret"),
               "pem": os.environ.get("GH_STUB_FAKE_PEM", "-----BEGIN FAKE KEY-----\nx\n-----END FAKE KEY-----\n"),
               "webhook_secret": None}
        st["apps"][m.group(1)] = {"id": app["id"], "slug": app["slug"]}
        return out(app)

    m = re.fullmatch(r"repos/([^/]+/[^/]+)(/.*)?", path)
    if not m:
        return err(404, "Not Found")
    full, rest = m.group(1), (m.group(2) or "")
    renamed = os.environ.get("GH_STUB_RENAMED", "")
    if renamed:
        old_name, new_name = renamed.split("=", 1)
        if full == old_name and old_name not in st["repos"]:
            full = new_name   # GitHub's redirect, which gh follows
    r = st["repos"].get(full)
    if r is None:
        return err(404, "Not Found")

    if rest == "":
        if method == "GET" and jq == '.full_name // ""':
            print(r["full_name"])
            save()
            sys.exit(0)
        if method == "GET":
            return out(repo_view(r))
        if method == "PATCH":
            r.update(body)
            return out(repo_view(r))
    one = re.fullmatch(r"/pulls/(\d+)", rest)
    if one and method in ("GET", "PATCH"):
        p = st["prs"][full][int(one.group(1)) - 1]
        if method == "PATCH":
            p.update(body)
        return out({k: p.get(k) for k in ("title", "body")})
    # A branch's pull requests, newest first. An entry with "after" turns into
    # "then" (merged or closed) once that many reads have passed; merging adds
    # its "adds" paths to the repo's files, as the default branch would.
    if rest == "/pulls" and method == "GET":
        head = re.search(r"[?&]head=[^:&]+:([^&]+)", pos[0])
        found = []
        for p in st["prs"].get(full, []):
            if head and p["head"] != head.group(1):
                continue
            if p["state"] == "open" and "after" in p:
                if p["after"] <= 0:
                    p["state"] = p["then"]
                    if p.get("how"):
                        git_merge(full, p["head"], p["how"])
                    for f in p.get("adds", []) if p["then"] == "merged" else []:
                        r.setdefault("files", {})[f] = True
                p["after"] -= 1
            found.append({"state": "open" if p["state"] == "open" else "closed", "html_url": p["url"],
                          "merged_at": "2026-01-01T00:00:00Z" if p["state"] == "merged" else None})
        return out(found[::-1])
    if rest == "/commits":
        return out([{"sha": "abc"}]) if r["has_commits"] else err(409, "Git Repository is empty.")
    if rest == "/contents/README.md" and method == "PUT":
        if os.environ.get("GH_STUB_GIT_REMOTES") and not r["has_commits"]:
            blob = bare_git(full, "hash-object", "-w", "--stdin", stdin=base64.b64decode(body["content"]).decode("utf-8"))
            tree = bare_git(full, "mktree", stdin=f"100644 blob {blob}\tREADME.md\n")
            bare_git(full, "update-ref", "refs/heads/main", bare_git(full, "commit-tree", tree, "-m", "README"))
        r["has_commits"] = True
        r["readme"] = base64.b64decode(body["content"]).decode("utf-8")
        r["readme_author"], r["readme_committer"] = body.get("author"), body.get("committer")
        return out({"content": {"path": "README.md"}})
    if rest.startswith("/contents/") and method == "GET":
        # The default branch's files: README.md once there is a first commit,
        # plus whatever a test puts in the repo's "files" (a merged pull request).
        p = rest[len("/contents/"):]
        remotes = os.environ.get("GH_STUB_GIT_REMOTES")
        if remotes:  # the default branch of the test's bare repo is the truth
            import subprocess
            got = subprocess.run(["git", f"--git-dir={remotes}/{full}.git", "show",
                                  f"{r['default_branch']}:{p}"], capture_output=True)
            if got.returncode != 0:
                return err(404, "Not Found")
            # GitHub's shape: the file's bytes in base64, wrapped at 60 characters.
            b64 = base64.b64encode(got.stdout).decode("ascii")
            return out({"type": "file", "path": p, "name": p.split("/")[-1], "encoding": "base64",
                        "content": "\n".join(b64[i:i + 60] for i in range(0, len(b64), 60))})
        if (p == "README.md" and r["has_commits"]) or p in r.get("files", {}):
            return out({"type": "file", "path": p, "name": p.split("/")[-1]})
        return err(404, "Not Found")
    # The git data API, enough to make an orphan branch: a tree, a commit with
    # no parent, a ref. A branch reads back as its commit; the default branch
    # reads back once the repo has a first commit.
    m2 = re.fullmatch(r"/git/ref/heads/(.+)", rest)
    if m2 and method == "GET":
        b = m2.group(1)
        sha = r.setdefault("branches", {}).get(b) or ("main-sha" if b == r["default_branch"] and r["has_commits"] else None)
        if sha is None:
            return err(404, "Not Found")
        return out({"ref": f"refs/heads/{b}", "object": {"sha": sha}})
    if rest == "/git/trees" and method == "POST":
        if not body.get("tree"):
            return err(422, "Invalid tree")
        sha = hashlib.sha1(json.dumps(body, sort_keys=True).encode()).hexdigest()
        r.setdefault("trees", {})[sha] = body["tree"]
        return out({"sha": sha})
    if rest == "/git/commits" and method == "POST":
        if body.get("tree") not in r.get("trees", {}):
            return err(422, "Tree SHA does not exist")
        sha = hashlib.sha1(json.dumps(body, sort_keys=True).encode()).hexdigest()
        r.setdefault("commits", {})[sha] = {"tree": body["tree"], "parents": body.get("parents", []),
                                            "message": body.get("message"),
                                            "author": body.get("author"), "committer": body.get("committer")}
        return out({"sha": sha})
    if rest == "/git/refs" and method == "POST":
        b = body.get("ref", "")
        if not b.startswith("refs/heads/"):
            return err(422, "Invalid reference")
        b = b[len("refs/heads/"):]
        if b in r.setdefault("branches", {}):
            return err(422, "Reference already exists")
        if body.get("sha") not in r.get("commits", {}):
            return err(422, "Object does not exist")
        r["branches"][b] = body["sha"]
        return out({"ref": f"refs/heads/{b}", "object": {"sha": body["sha"]}})
    if rest == "/actions/permissions":
        if method == "PUT":
            r["actions"] = body
        return out(r["actions"])
    if rest == "/actions/permissions/workflow":
        if method == "PUT":
            r["workflow"] = body
        return out(r["workflow"])
    if rest == "/actions/permissions/fork-pr-contributor-approval":
        if r["private"]:
            return err(422, "Unprocessable Entity")
        if method == "PUT":
            r["fork"] = body
        return out(r["fork"])
    # Dependabot alerts and security updates: a PUT turns one on, a DELETE
    # off (no body either way). GitHub answers the alerts read with an empty
    # 204 when on and 404 when off, and the security-updates read with JSON.
    if rest in ("/vulnerability-alerts", "/automated-security-fixes"):
        key = rest.strip("/")
        if method in ("PUT", "DELETE"):
            r[key] = method == "PUT"
            save()
            sys.exit(0)
        if rest == "/vulnerability-alerts":
            if r.get(key):
                save()
                sys.exit(0)
            return err(404, "Not Found")
        return out({"enabled": bool(r.get(key)), "paused": False})
    m2 = re.fullmatch(r"/labels/([^/]+)", rest)
    if m2:  # one label by name, as the settings engine reads and edits it
        from urllib.parse import unquote
        name = unquote(m2.group(1))
        lab = next((l for l in r["labels"] if l["name"] == name), None)
        if lab is None:
            return err(404, "Not Found")
        if method == "PATCH":
            lab.update({k: v for k, v in (body or {}).items() if k in ("color", "description")})
            if (body or {}).get("new_name"):
                lab["name"] = body["new_name"]
        return out(lab)
    # Issues, enough for kit-update.sh: list the open ones (a "labels" query
    # is not filtered), create one, edit one, comment on one.
    if rest.startswith("/issues"):
        issues = r.setdefault("issues", [])
        if rest == "/issues" and method == "GET":
            return out([i for i in issues if i["state"] == "open"])
        if rest == "/issues" and method == "POST":
            n = len(issues) + 1
            issues.append({"number": n, "state": "open", "title": body["title"], "body": body.get("body", ""),
                           "labels": [{"name": x} for x in body.get("labels", [])],
                           "html_url": f"https://github.com/{full}/issues/{n}"})
            return out(issues[-1])
        m2 = re.fullmatch(r"/issues/(\d+)(/comments)?", rest)
        if m2:
            i = next((x for x in issues if x["number"] == int(m2.group(1))), None)
            if i is None:
                return err(404, "Not Found")
            if m2.group(2) and method == "POST":
                i.setdefault("comments", []).append(body["body"])
                return out({"id": new_id()})
            if method == "PATCH":
                i.update({k: v for k, v in body.items() if k in ("title", "body", "state")})
                return out(i)
    if rest == "/labels":
        if method == "POST":
            r["labels"].append(body)
            return out(body)
        return out(r["labels"])

    envs = st["envs"].setdefault(full, {})
    m2 = re.fullmatch(r"/environments/([^/]+)(/deployment-branch-policies)?", rest)
    if m2:
        name, pol = m2.group(1), m2.group(2)
        if r["private"] and os.environ.get("GH_STUB_PLAN", "free") == "free":
            # GitHub Free: no environments in a private repo. Reads find
            # none; creating one is refused with a bare 403.
            return err(403 if method == "PUT" else 404, "Forbidden" if method == "PUT" else "Not Found")
        e = envs.get(name)
        if pol:
            if e is None:
                return err(404, "Not Found")
            if method == "POST":
                e["policies"].append({"id": new_id(), "name": body["name"], "type": body.get("type", "branch")})
                return out(e["policies"][-1])
            return out({"total_count": len(e["policies"]), "branch_policies": e["policies"]})
        if method == "PUT":
            if e is None:
                e = envs[name] = {"name": name, "deployment_branch_policy": None, "protection_rules": [], "policies": []}
            e["deployment_branch_policy"] = body.get("deployment_branch_policy")
            if "reviewers" in body:
                e["protection_rules"] = [{"type": "required_reviewers", "prevent_self_review": body.get("prevent_self_review", False),
                                          "reviewers": [{"type": x["type"], "reviewer": {"id": x["id"]}} for x in body["reviewers"]]}]
        if e is None:
            return err(404, "Not Found")
        return out({k: v for k, v in e.items() if k != "policies"})

    sets = st["rulesets"].setdefault(full, {})
    if rest == "/rulesets":
        if method == "POST":
            rid = str(new_id())
            sets[rid] = body
            return out(dict(body, id=int(rid)))
        return out([{"id": int(k), "name": v["name"]} for k, v in sets.items()])
    m2 = re.fullmatch(r"/rulesets/(\d+)", rest)
    if m2:
        rid = m2.group(1)
        if rid not in sets:
            return err(404, "Not Found")
        if method == "PUT":
            sets[rid] = body
        live = json.loads(json.dumps(sets[rid]))
        # What GitHub adds on read-back: ids, source, extra default parameters.
        live.update({"id": int(rid), "source": full, "source_type": "Repository", "node_id": "RRS_x",
                     "current_user_can_bypass": "never", "_links": {"self": {"href": "https://example.com/"}}})
        for rule in live.get("rules", []):
            if rule["type"] == "pull_request":
                rule["parameters"]["automatic_copilot_code_review_enabled"] = False
            if rule["type"] == "required_status_checks":
                rule["parameters"]["do_not_enforce_on_create"] = False
        for a in live.get("bypass_actors", []):
            a.setdefault("actor_type", "Integration")
        if os.environ.get("GH_STUB_DRIFT") == "1" and live.get("rules"):
            live["rules"] = live["rules"][:-1]
        return out(live)
    return err(404, "Not Found")


def repo_values(kind, sub, args, repo):
    """Repository-level variables (no --env): stored as their text, since a
    variable is not secret and verify.sh compares it; secrets as a SHA-256."""
    if repo not in st["repos"]:
        return err(404, "Not Found")
    store = st["values"].setdefault(f"{repo}||{kind}", {})
    if sub == "list":
        fields = (opt(args, "--json") or "name").split(",")
        return out([{f: (n if f == "name" else store[n]) for f in fields} for n in sorted(store)])
    if sub == "set":
        if "--body" in args or "-b" in args:
            print("stub: a value was passed in argv", file=sys.stderr)
            sys.exit(2)
        data = sys.stdin.buffer.read()
        store[args[1]] = data.decode("utf-8") if kind == "variable" else hashlib.sha256(data).hexdigest()
        save()
        sys.exit(0)
    return err(400, "bad")


def values(kind, args):
    sub = args[0]
    env, repo = opt(args, "--env"), opt(args, "--repo")
    if env is None:
        return repo_values(kind, sub, args, repo)
    if sub == "list" and os.environ.get("GH_STUB_ENV_LIST_STATUS"):
        return err(int(os.environ["GH_STUB_ENV_LIST_STATUS"]), "Forbidden")
    key = f"{repo}|{env}|{kind}"
    r = st["repos"].get(repo)
    if r is None or (r["private"] and os.environ.get("GH_STUB_PLAN", "free") == "free"):
        return err(404, "Not Found")
    if env not in st["envs"].get(repo, {}):
        return err(404, "Not Found")
    store = st["values"].setdefault(key, {})
    if sub == "list":
        return out([{"name": n} for n in sorted(store)])
    if sub == "set":
        if "--body" in args or "-b" in args:
            print("stub: a value was passed in argv", file=sys.stderr)
            sys.exit(2)
        data = sys.stdin.buffer.read()
        store[args[1]] = hashlib.sha256(data).hexdigest()
        save()
        sys.exit(0)
    return err(400, "bad")


def pr(args):
    sub, repo = args[0], opt(args, "--repo")
    prs = st["prs"].setdefault(repo, [])
    if sub == "list":
        head = opt(args, "--head")
        return out([{"url": p["url"]} for p in prs if p["head"] == head and p["state"] == "open"])
    if sub == "create":
        text = sys.stdin.read()
        p = {"title": opt(args, "--title"), "body": text, "head": opt(args, "--head"), "base": opt(args, "--base"), "state": "open",
             "url": f"https://github.com/{repo}/pull/{len(prs) + 1}"}
        if os.environ.get("GH_STUB_MERGE"):
            p.update({"after": 2, "then": "merged", "how": os.environ["GH_STUB_MERGE"]})
        prs.append(p)
        save()
        print(p["url"])
        sys.exit(0)
    return err(400, "bad")


if not argv:
    sys.exit(2)
cmd = argv[0]
if cmd == "--version":
    print("gh version 2.50.0 (stub)")
elif cmd == "api":
    api(argv[1:])
elif cmd == "repo" and argv[1] == "create":
    full = argv[2]
    vis = "private" if "--private" in argv else "public"
    if full in st["repos"]:
        err(422, "Name already exists")
    new_repo(full, vis, "--add-readme" in argv)
    if os.environ.get("GH_STUB_GIT_REMOTES"):
        import subprocess
        subprocess.run(["git", "init", "-q", "--bare", f"{os.environ['GH_STUB_GIT_REMOTES']}/{full}.git"], check=True)
    save()
    print(f"https://github.com/{full}")
elif cmd in ("variable", "secret"):
    values(cmd, argv[1:])
elif cmd == "pr":
    pr(argv[1:])
elif cmd == "auth" and argv[1:2] == ["status"]:
    print("  - Token: gho_STUBTOKENMARKER", file=sys.stderr)
    sys.exit(0 if os.environ.get("GH_STUB_AUTH", "1") != "0" else 1)
elif argv[:3] == ["extension", "install", "github/gh-actions-lock"]:
    st["actions_lock"] = True
    save()
elif cmd == "actions-lock":
    if os.environ.get("GH_STUB_NO_ACTIONS_LOCK") == "1" and not st.get("actions_lock"):
        print("unknown command \"actions-lock\" for \"gh\"", file=sys.stderr)
        sys.exit(1)
    if "--no-narrow" in argv and os.environ.get("GH_STUB_ACTIONS_LOCK_LINE"):
        with open(".github/workflows/actions.lock", "a", encoding="utf-8") as f:
            f.write(os.environ["GH_STUB_ACTIONS_LOCK_LINE"] + "\n")
    if "--verify" in argv:
        sys.exit(int(os.environ.get("GH_STUB_ACTIONS_LOCK_VERIFY", "0")))
    sys.exit(0)
else:
    print("stub: unsupported command", file=sys.stderr)
    sys.exit(2)

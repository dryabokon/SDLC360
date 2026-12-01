"""Repository access: resolve a target (local path / GitHub URL / owner/repo), index files, query git."""

from __future__ import annotations

import fnmatch
import logging
import os
import posixpath
import re
import shutil
import subprocess
import threading
from datetime import UTC, datetime
from functools import cached_property
from pathlib import Path, PurePosixPath

from . import hosting

log = logging.getLogger(__name__)
# Windows: a server started in the background has no console, and every git it runs would flash a window of its own
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "dist",
    "build",
    ".tox",
    ".idea",
    ".next",
    "target",
    ".gradle",
}
BINARY_EXT = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".ico",
    ".pdf",
    ".zip",
    ".gz",
    ".tar",
    ".jar",
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".mp4",
    ".mp3",
    ".wav",
    ".bin",
    ".pt",
    ".pth",
    ".onnx",
    ".pkl",
    ".parquet",
    ".npy",
    ".npz",
    ".h5",
    ".webp",
    ".svgz",
    ".class",
    ".pyc",
    ".whl",
    ".7z",
    ".db",
    ".sqlite",
}
SOURCE_EXT = {
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".go",
    ".rs",
    ".java",
    ".kt",
    ".cs",
    ".rb",
    ".php",
    ".swift",
    ".scala",
    ".c",
    ".cc",
    ".cpp",
    ".h",
    ".hpp",
    ".m",
    ".dart",
    ".ex",
    ".exs",
    ".clj",
    ".lua",
    ".r",
    ".jl",
    ".vue",
    ".svelte",
    ".fs",
    ".sh",
    ".ps1",
}

GITHUB_RE = re.compile(r"^(?:https?://github\.com/|git@github\.com:)?([\w.-]+)/([\w.-]+?)(?:\.git)?/?$")


def hosted_match(target: str) -> tuple[str, str] | None:
    """(host, group/.../repo) for https://<host>/<group>/.../<repo> on one of hosting.git_hosts(), else None.
    The user name Azure DevOps puts in its clone URLs (https://org@dev.azure.com/...) is dropped."""
    m = re.match(r"^(?:https?://)?(?:[\w.-]+@)?([\w.-]+)/((?:[\w.-]+/)+[\w.-]+?)(?:\.git)?/?$", target)
    if m and m.group(1).lower() in hosting.git_hosts() and ".." not in m.group(2):
        return m.group(1).lower(), m.group(2)
    return None


def clone_url(host: str, path: str) -> str:
    """Azure DevOps (…/_git/<repo>) refuses a `.git` suffix: TF401019, no such repository. Other hosts take one."""
    return f"https://{host}/{path}" + ("" if "/_git/" in f"/{path}" else ".git")


def run_git(cwd: Path, *args: str, check: bool = True, env: dict[str, str] | None = None) -> str:
    env = env or hosting.git_auth_env_all() or None  # a partial clone may fetch contents on any call: the token goes along
    res = subprocess.run(
        ["git", "-c", "core.longpaths=true", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={**os.environ, **env} if env else None,
        creationflags=NO_WINDOW,
    )
    if check and res.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {res.stderr.strip()}")
    return res.stdout


def check_target(target: str) -> dict:
    """Validate a scan target without side effects. Returns {kind, display} or raises ValueError with a user-facing message."""
    target = (target or "").strip().strip('"')
    if not target:
        raise ValueError("Enter a GitHub URL, owner/repo, or the path of a local git folder.")
    hosted = hosted_match(target)
    if hosted:
        return {"kind": "hosted", "display": hosted[1]}
    if hosting.cloud():  # one server for many people: its own disk is never a target
        m = GITHUB_RE.match(target)
        if m and not re.match(r"^[A-Za-z]:", target):
            return {"kind": "github", "display": f"{m.group(1)}/{m.group(2)}"}
        raise ValueError(f"Use a repository URL: https://github.com/owner/repo, owner/repo or https://{hosting.git_hosts()[0]}/group/repo.")
    p = Path(target).expanduser()
    if p.exists():
        if not p.is_dir():
            raise ValueError(f"{target} is a file, not a folder.")
        top = run_git(p, "rev-parse", "--show-toplevel", check=False).strip()
        if not top:
            raise ValueError(f"{target} is not a git repository (history is needed for the assessment).")
        return {"kind": "local", "display": Path(top).name}
    m = GITHUB_RE.match(target)
    if m and not re.match(r"^[A-Za-z]:", target):
        return {"kind": "github", "display": f"{m.group(1)}/{m.group(2)}"}
    if re.match(r"^([A-Za-z]:[\\/]|/|~|\.)", target):
        raise ValueError(f"Folder not found: {target}")
    raise ValueError("Not recognised. Use https://github.com/owner/repo, owner/repo, or an existing local git folder.")


def refresh_clone(dest: Path, ref: str | None = None, env: dict | None = None) -> None:
    """Move a cached clone to `ref`, or to the newest commit of the remote's default branch.

    `git fetch origin` alone writes every branch to FETCH_HEAD; on a detached clone none is marked for merge and
    `checkout FETCH_HEAD` took the first branch by name (an old release branch of rich from 2022).
    """
    run_git(dest, "fetch", "--quiet", "--prune", "origin", env=env)
    if ref:
        run_git(dest, "checkout", "--quiet", ref)
    else:
        to_main_branch(dest)


def to_main_branch(dest: Path) -> None:
    """Put our clone at the branch its project integrates into, by the rule of a local folder (default_ref): develop
    when there is one, else the newest of origin/HEAD, main and master. The host's default branch alone misleads: a gitflow
    project on Azure DevOps keeps main from March as the default while all work lands on develop."""
    name, _ = default_ref(dest)
    if name:
        run_git(dest, "checkout", "--quiet", "--detach", name)


def _checkout_new(dest: Path, ref: str | None) -> None:
    """A fresh clone: at `ref`, else at its main branch."""
    if ref:
        run_git(dest, "checkout", "--quiet", ref)
    else:
        to_main_branch(dest)


WORKING_COPY = "working-copy"  # --ref for a local folder: the files as they are now, uncommitted changes included
STALE_FETCH_DAYS = 7  # a local folder's remote branches are as old as its last fetch; older than this is said in the report


def _commit_time(root: Path, ref: str) -> int | None:
    sha = run_git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", check=False).strip()
    if not sha:
        return None
    ts = run_git(root, "log", "-1", "--format=%ct", sha, check=False).strip()
    return int(ts) if ts.isdigit() else None


def default_ref(root: Path) -> tuple[str | None, str]:
    """The branch a local folder's project integrates into, as the folder last fetched it, and why that one: develop
    when there is one (the team's choice: gitflow, main only gets releases), else the most recent of origin/HEAD,
    origin/main and origin/master. origin/HEAD alone misleads: it is set when the
    folder is cloned and never follows the server (a gitflow project on Azure DevOps: main from March, all work on
    develop; a folder cloned from a feature branch). Without remote branches, the same among the local ones. Read only."""
    head = run_git(root, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD", check=False).strip()
    for dev, where in (("origin/develop", "remote"), ("develop", "local")):  # gitflow: develop is where the work is
        if _commit_time(root, dev) is not None:
            return dev, f"develop: the {where} branch the work goes into"
    for group, where in (((head, "origin/main", "origin/master", "origin/develop"), "remote"), (("main", "master", "develop"), "local")):
        found = {b: t for b in dict.fromkeys(x for x in group if x) if (t := _commit_time(root, b)) is not None}
        if found:
            best = max(found, key=lambda b: found[b])
            if len(found) == 1:
                return best, "origin/HEAD" if best == head else f"the only {where} main branch"
            return best, f"the most recently updated {where} main branch of {', '.join(found)}"
    return None, "no main branch: the working copy"


def on_disk(root: Path) -> dict:
    """What a local folder has checked out right now: branch (None when detached), commit and the number of changed or
    untracked files. Read only: --no-optional-locks keeps git status from refreshing the folder's index."""
    branch = run_git(root, "rev-parse", "--abbrev-ref", "HEAD", check=False).strip()
    sha = run_git(root, "rev-parse", "--verify", "--quiet", "HEAD", check=False).strip()
    status = run_git(root, "--no-optional-locks", "status", "--porcelain", check=False)
    return {"name": None if branch in ("", "HEAD") else branch, "sha": sha or None, "uncommitted": len(status.splitlines())}


def branches(root: Path, limit: int = 200) -> list[dict]:
    """The branches of a local folder, newest first, remote ones as last fetched: what the app offers to assess."""
    fmt = "--format=%(refname:short)%1f%(committerdate:iso-strict)"
    out = run_git(root, "for-each-ref", "--sort=-committerdate", fmt, "refs/remotes", "refs/heads", check=False)
    rows = [line.split("\x1f") for line in out.splitlines() if "\x1f" in line]
    return [{"name": n, "date": d} for n, d in rows if not n.endswith("/HEAD") and n != "origin"][:limit]


def fetched_at(root: Path, ref: str | None = None) -> datetime | None:
    """When the local folder last brought `ref` from its remote: the newest of FETCH_HEAD, the ref's own file and
    packed-refs (a fresh clone has no FETCH_HEAD). None when there is none of them."""
    git_dir = run_git(root, "rev-parse", "--git-dir", check=False).strip()
    if not git_dir:
        return None
    base = root / git_dir
    files = [base / "FETCH_HEAD", base / "packed-refs"] + ([base / "refs" / "remotes" / ref] if ref else [])
    times = [f.stat().st_mtime for f in files if f.is_file()]
    return datetime.fromtimestamp(max(times), UTC) if times else None


BRANCH_LOCK = threading.Lock()  # one refresh of the branch lists at a time: two at once would fight over one folder


def _remote(target: str) -> tuple[str, dict[str, str], str]:
    """(clone URL, git env, cache key) of a repository given by URL; ValueError when the target is not one."""
    hosted = hosted_match(target.strip().strip('"'))
    if hosted:
        return clone_url(*hosted), hosting.git_auth_env(hosted[0]), f"{hosted[0]}__{hosted[1].replace('/', '__')}"
    m = GITHUB_RE.match(target.strip())
    if not m or re.match(r"^[A-Za-z]:", target) or check_target(target)["kind"] != "github":
        raise ValueError("not a repository URL")
    return f"https://github.com/{m.group(1)}/{m.group(2)}.git", {"GIT_TERMINAL_PROMPT": "0"}, f"{m.group(1)}__{m.group(2)}"


def _git_timed(args: list[str], cwd: Path | None, env: dict[str, str], timeout: float = 120) -> str:
    try:
        res = subprocess.run(
            ["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
            env={**os.environ, **env}, timeout=timeout, creationflags=NO_WINDOW,
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        raise ValueError("the host did not answer in time") from None
    if res.returncode != 0:
        raise ValueError("the repository's branches could not be read")
    return res.stdout


def _dated_branches(url: str, env: dict[str, str], dest: Path, limit: int) -> dict:
    """Every branch with the date of its last commit, newest first, from a bare copy that holds commits only
    (`--filter=tree:0`: no files, small even for a large repository), brought up to date on each call."""
    with BRANCH_LOCK:
        if (dest / "HEAD").is_file():
            _git_timed(["fetch", "--quiet", "--prune", "--filter=tree:0", "origin", "+refs/heads/*:refs/heads/*"], dest, env)
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.rmtree(dest, ignore_errors=True)
            _git_timed(["clone", "--quiet", "--bare", "--filter=tree:0", url, dest.name], dest.parent, env)
        fmt = "--format=%(refname:short)%1f%(committerdate:iso-strict)"
        out = _git_timed(["for-each-ref", "--sort=-committerdate", fmt, "refs/heads"], dest, env)
        head = run_git(dest, "symbolic-ref", "--quiet", "--short", "HEAD", check=False).strip()
        main, _ = default_ref(dest)  # the branch a scan without a ref takes: develop, else the newest of main/master
    rows = [line.split("") for line in out.splitlines() if "" in line]
    return {
        "default": f"origin/{head}" if head else None,
        "main": f"origin/{main}" if main else None,
        "why": "the remote's default branch",
        "branches": [{"name": f"origin/{n}", "date": d} for n, d in rows][:limit],
    }


def remote_branches(target: str, limit: int = 200, cache_dir: Path | None = None) -> dict:
    """The branches of a repository given by URL (GitHub or SDLC360_GIT_HOSTS), as the server has them now. Names are
    origin/<branch>, what a scan of our clone checks out. With `cache_dir`: each with the date of its last commit,
    newest first (_dated_branches); without one, or when that fails, names only from one `git ls-remote`, the
    remote's default branch first. ValueError when the target is not such a repository or the host refuses."""
    url, env, key = _remote(target)
    if cache_dir is not None:
        try:
            return _dated_branches(url, env, cache_dir / "branches" / f"{key}.git", limit)
        except (ValueError, OSError, RuntimeError):
            log.warning("branch dates of %s could not be read; names only", key)
    out = _git_timed(["ls-remote", "--symref", url, "HEAD", "refs/heads/*"], None, env, timeout=60)
    default, names = None, []
    for line in out.splitlines():
        if line.startswith("ref: refs/heads/") and line.endswith("	HEAD"):
            default = "origin/" + line[len("ref: refs/heads/") : -len("	HEAD")]
        elif "	refs/heads/" in line:
            names.append("origin/" + line.split("	refs/heads/", 1)[1])
    names.sort(key=lambda n: (n != default, n.lower()))
    return {"default": default, "why": "the remote's default branch", "branches": [{"name": n} for n in names[:limit]]}


def checkout_ref(root: Path, ref: str, dest: Path) -> str:
    """A throw-away copy of a local folder at `ref`, made with `clone --shared` so nothing is written into the folder's own
    .git. Returns the commit. ValueError when the folder has no such branch, tag or commit."""
    sha = run_git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", check=False).strip()
    if not sha:
        raise ValueError(f"{root.name} has no branch, tag or commit {ref!r}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    run_git(dest.parent, "clone", "--quiet", "--shared", "--no-checkout", str(root), dest.name)
    run_git(dest, "checkout", "--quiet", "--force", "--detach", sha)
    return sha


def resolve_target(target: str, cache_dir: Path, ref: str | None = None, refresh: bool = False) -> tuple[Path, str]:
    """Return (local_path, display_source). Clones GitHub repos into cache_dir (blobless, full history)."""
    target = target.strip().strip('"')
    hosted = hosted_match(target)
    if hosted:
        host, path = hosted
        env = hosting.git_auth_env(host)
        dest = cache_dir / f"{host}__{path.replace('/', '__')}"
        cache_dir.mkdir(parents=True, exist_ok=True)
        if dest.exists() and (dest / ".git").exists():
            if refresh or ref:
                refresh_clone(dest, ref, env)
        else:
            run_git(cache_dir, "clone", "--quiet", "--filter=blob:none", clone_url(host, path), dest.name, env=env)
            _checkout_new(dest, ref)
        return dest, f"{host}/{path}"
    if check_target(target)["kind"] == "local":
        top = Path(run_git(Path(target).expanduser(), "rev-parse", "--show-toplevel").strip()).resolve()
        return top, str(top)
    m = GITHUB_RE.match(target)
    if not m:
        raise ValueError(f"Not a local git folder or GitHub repository: {target}")
    owner, name = m.group(1), m.group(2)
    url = f"https://github.com/{owner}/{name}.git"
    dest = cache_dir / f"{owner}__{name}"
    cache_dir.mkdir(parents=True, exist_ok=True)
    if dest.exists() and (dest / ".git").exists():
        if refresh or ref:
            refresh_clone(dest, ref)
    else:
        run_git(cache_dir, "clone", "--quiet", "--filter=blob:none", url, dest.name)
        _checkout_new(dest, ref)
    return dest, f"github.com/{owner}/{name}"


class Repo:
    def __init__(self, root: Path, source: str | None = None):
        self.root = root
        self.source = source or str(root)
        self.is_git = (root / ".git").exists()
        self.params: dict[str, dict] = {}  # thresholds in force (profiles.PARAMS), set by scanner.scan()
        self.forge: str | None = None  # github / gitlab / azure when the run says so (--forge); else read from the remotes

    def param(self, check_id: str, key: str) -> float:
        from .profiles import PARAMS  # late import: profiles -> checklist only, keeps repo.py free of cycles

        if key in self.params.get(check_id, {}):
            return float(self.params[check_id][key])
        return float(next(p.default for p in PARAMS[check_id] if p.key == key))

    # ---------- file index ----------
    @cached_property
    def tracked(self) -> list[str]:
        """The files git would commit: tracked ones still on disk plus new ones it does not ignore. A working copy is
        judged like a clone of its commit with the uncommitted changes on top; a git-ignored file (.env, a build output,
        local notes) never counts, so a pushed branch scores the same locally and in the cloud."""
        if self.is_git:
            out = run_git(self.root, "ls-files", "-z", "--cached", "--others", "--exclude-standard", check=False)
            gone = set(run_git(self.root, "ls-files", "-z", "--deleted", check=False).split("\0"))
            files = {f for f in out.split("\0") if f and not f.endswith("/") and f not in gone}  # "x/": a nested repository
            if files:
                return sorted(files)
        return self.on_disk

    @cached_property
    def on_disk(self) -> list[str]:
        """All files on disk (incl. untracked / git-ignored ones), minus heavy vendor dirs."""
        files = []
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            rel = Path(dirpath).relative_to(self.root)
            for fn in filenames:
                files.append(PurePosixPath(*rel.parts, fn).as_posix())
            if len(files) > 200_000:
                break
        return sorted(files)

    @property
    def files(self) -> list[str]:
        return self.tracked

    @cached_property
    def _lower(self) -> list[tuple[str, str]]:
        return [(f, f.lower()) for f in self.files]

    @cached_property
    def dirs(self) -> set[str]:
        out = set()
        for f in self.files:
            parts = f.split("/")[:-1]
            for i in range(1, len(parts) + 1):
                out.add("/".join(parts[:i]).lower())
        return out

    def find(self, *patterns: str, files: list[str] | None = None) -> list[str]:
        """Case-insensitive fnmatch on full posix path. '*' crosses '/'. A pattern without '/'
        matches the basename anywhere in the tree."""
        pool = [(f, f.lower()) for f in files] if files is not None else self._lower
        pats = [p.lower() for p in patterns]
        hits = []
        for orig, low in pool:
            base = low.rsplit("/", 1)[-1]
            for p in pats:
                if ("/" in p and fnmatch.fnmatchcase(low, p)) or ("/" not in p and fnmatch.fnmatchcase(base, p)):
                    hits.append(orig)
                    break
        return hits

    def find_dirs(self, *patterns: str) -> list[str]:
        pats = [p.lower() for p in patterns]
        return sorted(d for d in self.dirs if any(fnmatch.fnmatchcase(d, p) or fnmatch.fnmatchcase(d.rsplit("/", 1)[-1], p) for p in pats))

    @cached_property
    def _file_set(self) -> set[str]:
        return set(self.files)

    def exists(self, rel: str) -> bool:
        """A file or folder of the file index (in git: tracked or new and not ignored), never a git-ignored one."""
        rel = rel.replace("\\", "/").strip("/")
        return rel in self._file_set or rel.lower() in self.dirs

    @cached_property
    def symlinks(self) -> set[str]:
        """Tracked symlinks (mode 120000). On Windows without core.symlinks they are checked out as one-line text files."""
        if not self.is_git:
            return set()
        out = run_git(self.root, "ls-files", "-s", check=False)
        return {line.split("\t", 1)[1] for line in out.splitlines() if line.startswith("120000 ") and "\t" in line}

    def resolve_link(self, rel: str) -> str:
        """Repo-relative path a tracked symlink points to (or `rel` itself)."""
        if rel not in self.symlinks:
            return rel
        p = self.root / rel
        try:
            target = p.resolve() if p.is_symlink() else (p.parent / p.read_text(encoding="utf-8").strip()).resolve()
            if target.is_file() and self.root.resolve() in target.parents:
                return target.relative_to(self.root.resolve()).as_posix()
        except (OSError, ValueError):
            pass
        return rel

    def read(self, rel: str, limit: int = 400_000) -> str:
        rel = self.resolve_link(rel)
        try:
            with open(self.root / rel, "rb") as fh:
                data = fh.read(limit)
            if b"\0" in data[:4096]:
                return ""
            return data.decode("utf-8", errors="replace")
        except OSError:
            return ""

    def text_files(self, max_size: int = 1_000_000) -> list[str]:
        out = []
        for f in self.files:
            if PurePosixPath(f).suffix.lower() in BINARY_EXT:
                continue
            try:
                if (self.root / f).stat().st_size <= max_size:
                    out.append(f)
            except OSError:
                pass
        return out

    def grep(
        self, pattern: str | re.Pattern, files: list[str] | None = None, max_hits: int = 50, flags: int = re.IGNORECASE
    ) -> list[tuple[str, int, str]]:
        rx = re.compile(pattern, flags) if isinstance(pattern, str) else pattern
        hits = []
        for f in files if files is not None else self.text_files():
            text = self.read(f)
            if not text or not rx.search(text):
                continue
            for i, line in enumerate(text.splitlines(), 1):
                if rx.search(line):
                    hits.append((f, i, line.strip()[:200]))
                    if len(hits) >= max_hits:
                        return hits
        return hits

    def any_match(self, pattern: str, files: list[str], flags: int = re.IGNORECASE) -> list[str]:
        rx = re.compile(pattern, flags)
        return [f for f in files if rx.search(self.read(f))]

    # ---------- code classification ----------
    @cached_property
    def source_files(self) -> list[str]:
        return [
            f
            for f in self.files
            if PurePosixPath(f).suffix.lower() in SOURCE_EXT
            and not self.is_test(f)
            and not f.lower().startswith(("vendor/", "third_party/", "docs/", "examples/", ".github/"))
        ]

    @cached_property
    def test_files(self) -> list[str]:
        return [f for f in self.files if self.is_test(f) and PurePosixPath(f).suffix.lower() in SOURCE_EXT]

    @staticmethod
    def is_test(f: str) -> bool:
        low = f.lower()
        name = low.rsplit("/", 1)[-1]
        return bool(
            re.search(r"(^|/)(tests?|__tests__|spec|specs|e2e|integration_tests?)/", low)
            or re.match(r"(test_.*|.*_test\.\w+|.*\.(test|spec)\.\w+|.*tests?\.(cs|java|kt))$", name)
        )

    @cached_property
    def languages(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for f in self.source_files:
            ext = PurePosixPath(f).suffix.lower()
            counts[ext] = counts.get(ext, 0) + 1
        return dict(sorted(counts.items(), key=lambda kv: -kv[1]))

    @cached_property
    def workflows(self) -> list[str]:
        return self.find(".github/workflows/*.yml", ".github/workflows/*.yaml")

    @cached_property
    def workflow_text(self) -> str:
        return "\n".join(self.read(f) for f in self.workflows)

    @cached_property
    def other_ci(self) -> list[str]:
        """CI configuration besides GitHub Actions. An Azure pipeline may have any name (azure-pipelines-smoke.yml)."""
        other = self.find(".gitlab-ci.yml", "Jenkinsfile", ".circleci/config.yml", "bitbucket-pipelines.yml", ".travis.yml")
        return other + self.azure_pipelines

    @cached_property
    def azure_pipelines(self) -> list[str]:
        """Azure Pipelines YAML: `azure-pipelines*.yml` anywhere, every YAML in a pipelines folder (`.azure/pipelines/`,
        `.azure-pipelines/`, `.azuredevops/pipelines/`, templates/ inside them too), and the templates those files include.
        Tests and scanners often run only in a template (`- template: templates/build-test.yml`)."""
        found = self.find(
            "azure-pipelines*.yml",
            "azure-pipelines*.yaml",
            *(f"{d}/*.{x}" for d in (".azure/pipelines", ".azure-pipelines", ".azuredevops/pipelines") for x in ("yml", "yaml")),
        )
        files = set(self.files)
        todo = list(found)
        while todo:  # follow `template:` relative to the including file, or to the root with a leading /
            f = todo.pop()
            for m in re.finditer(r"^\s*-?\s*template:\s*['\"]?([^'\"@\s$]+\.ya?ml)", self.read(f, 200_000), re.M):
                ref = m.group(1)
                path = ref.lstrip("/") if ref.startswith("/") else posixpath.normpath(posixpath.join(posixpath.dirname(f), ref))
                if path in files and path not in found:
                    found.append(path)
                    todo.append(path)
        return found

    @cached_property
    def ci_text(self) -> str:
        """Workflow YAML plus the task runners / scripts it delegates to (scripts/test, make test, nox, tox, npm run …),
        so `run: scripts/test` counts as running pytest."""
        wf = "\n".join(x for x in (self.workflow_text, self.read(".gitlab-ci.yml"), *(self.read(f) for f in self.azure_pipelines)) if x)
        if not wf:
            return ""
        extra = []
        for m in re.finditer(r"(?:\./)?((?:scripts|bin|tools|ci|\.github/scripts)/[\w./-]+)", wf):
            if m.group(1) in self.files:
                extra.append(m.group(1))
        runners = {
            r"\bmake\b": ["Makefile"],
            r"\bjust\b": ["justfile", "Justfile"],
            r"\bnox\b": ["noxfile.py"],
            r"\btox\b": ["tox.ini"],
            r"\b(npm|pnpm|yarn|bun) (run )?\w": ["package.json"],
            r"\b(hatch|uv run|poetry run|pdm run|task)\b": ["pyproject.toml", "Taskfile.yml"],
        }
        for pat, names in runners.items():
            if re.search(pat, wf):
                extra += [n for n in names if n in self.files]
        return wf + "\n" + "\n".join(self.read(f, 200_000) for f in dict.fromkeys(extra))

    # ---------- git metadata ----------
    @cached_property
    def head(self) -> dict:
        if not self.is_git:
            return {}
        # no commit message: a run holds no text of the repository (tests/integration/test_no_repo_text.py)
        out = run_git(self.root, "log", "-1", "--format=%H%x1f%ct", check=False).strip()
        if not out:
            return {}
        sha, ts = out.split("\x1f", 1)
        branch = run_git(self.root, "rev-parse", "--abbrev-ref", "HEAD", check=False).strip()
        return {"sha": sha, "date": datetime.fromtimestamp(int(ts), UTC).isoformat(), "branch": branch}

    @cached_property
    def commit_count(self) -> int:
        if not self.is_git:
            return 0
        out = run_git(self.root, "rev-list", "--count", "HEAD", check=False).strip()
        return int(out) if out.isdigit() else 0

    def last_modified(self, paths: list[str]) -> datetime | None:
        """Latest commit time touching any of `paths` (falls back to file mtime outside git)."""
        if not paths:
            return None
        if self.is_git:
            # chunk to keep command line short on Windows
            best = None
            for i in range(0, len(paths), 200):
                out = run_git(self.root, "log", "-1", "--format=%ct", "--", *paths[i : i + 200], check=False).strip()
                if out.isdigit():
                    t = datetime.fromtimestamp(int(out), UTC)
                    best = t if best is None or t > best else best
            if best:
                return best
        mt = [os.path.getmtime(self.root / p) for p in paths if (self.root / p).exists()]
        return datetime.fromtimestamp(max(mt), UTC) if mt else None

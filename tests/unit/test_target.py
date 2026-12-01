import pytest

from src.repo import GITHUB_RE, check_target


@pytest.mark.parametrize(
    "t", ["https://github.com/encode/httpx", "encode/httpx", "git@github.com:encode/httpx.git", "https://github.com/encode/httpx/"]
)
def test_github_forms(t):
    assert check_target(t) == {"kind": "github", "display": "encode/httpx"}
    assert GITHUB_RE.match(t)


def test_local_git_folder(make_repo):
    root = make_repo({"a.txt": "x"}, name="proj")
    assert check_target(str(root)) == {"kind": "local", "display": "proj"}


@pytest.mark.parametrize(
    ("t", "msg"), [("", "Enter a GitHub URL"), ("   ", "Enter a GitHub URL"), ("/no/such/dir", "Folder not found"), ("just words", "Not recognised")]
)
def test_rejects_bad_targets(t, msg):
    with pytest.raises(ValueError, match=msg):
        check_target(t)


def test_rejects_plain_folder(tmp_path):
    with pytest.raises(ValueError, match="not a git repository"):
        check_target(str(tmp_path))


def test_refresh_takes_the_default_branch_not_the_first_by_name(make_repo, tmp_path):
    """A detached cached clone used to land on the first branch by name (rich: a 2022 release branch)."""
    import subprocess

    from src.repo import refresh_clone

    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
    origin = make_repo({"a.txt": "old\n"}, name="origin")
    subprocess.run([*git, "branch", "0-old-release"], cwd=origin, check=True)  # sorts before "main"
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", str(origin), str(clone)], check=True)
    subprocess.run(["git", "checkout", "-q", "--detach"], cwd=clone, check=True)  # as a refreshed cache clone is
    (origin / "a.txt").write_text("new\n", encoding="utf-8")
    subprocess.run([*git, "commit", "-qam", "newest on main"], cwd=origin, check=True)

    refresh_clone(clone)
    head = subprocess.run(["git", "log", "-1", "--format=%s"], cwd=clone, capture_output=True, text=True, check=True).stdout.strip()
    assert head == "newest on main"
    refresh_clone(clone)  # and again, from detached
    assert (clone / "a.txt").read_text(encoding="utf-8") == "new\n"


def test_refresh_takes_develop_when_the_hosts_default_main_is_stale(make_repo, tmp_path):
    """Azure DevOps gitflow (control-center-backend): main is the host's default, untouched for months, all work on
    develop. The cloud assessed main (12.8) while the same folder on disk was assessed at develop (69.7)."""
    import subprocess

    from src.repo import refresh_clone

    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
    origin = make_repo({"a.txt": "main\n"}, name="origin")
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", str(origin), str(clone)], check=True)  # origin/HEAD -> main
    subprocess.run([*git, "checkout", "-qb", "develop"], cwd=origin, check=True)
    (origin / "a.txt").write_text("develop\n", encoding="utf-8")
    subprocess.run([*git, "commit", "-qam", "work on develop", "--date=2099-01-01T00:00:00"], cwd=origin, check=True,
                   env={**__import__("os").environ, "GIT_COMMITTER_DATE": "2099-01-01T00:00:00"})  # fmt: skip
    subprocess.run([*git, "checkout", "-q", "main"], cwd=origin, check=True)  # the host still says main

    refresh_clone(clone)
    assert (clone / "a.txt").read_text(encoding="utf-8") == "develop\n"


def test_develop_wins_even_when_main_got_a_later_release(make_repo, tmp_path):
    """The team's rule: develop is the main branch whenever it exists, also right after a release merge to main."""
    import os
    import subprocess

    from src.repo import default_ref

    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
    root = make_repo({"a.txt": "x\n"}, name="r")
    subprocess.run([*git, "branch", "develop"], cwd=root, check=True)
    (root / "a.txt").write_text("release\n", encoding="utf-8")
    later = {**os.environ, "GIT_COMMITTER_DATE": "2099-01-01T00:00:00"}
    subprocess.run([*git, "commit", "-qam", "release on main"], cwd=root, check=True, env=later)
    assert default_ref(root)[0] == "develop"

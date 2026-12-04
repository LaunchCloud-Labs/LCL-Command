#!/usr/bin/env python3
"""Mocked tests for the upkeep bot, including the dry-run path."""

from __future__ import annotations

import base64
import io
import json
import os
import re
import unittest
import urllib.parse
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path

import upkeep_bot

ORG = "LaunchCloud-Labs"
NOW = datetime(2026, 12, 7, 0, 30, tzinfo=timezone.utc)  # Monday, slot 0
ROOT = Path(__file__).resolve().parent.parent


def response(status, payload, headers=None):
    if payload is None:
        body = b""
    elif isinstance(payload, (bytes, bytearray)):
        body = bytes(payload)
    else:
        body = json.dumps(payload).encode()
    return upkeep_bot.HttpResponse(status, headers or {}, body)


def b64(text: str) -> str:
    return base64.b64encode(text.encode()).decode()


def completion(content, prompt=1000, completion_tokens=200, cost=0.01):
    usage = {"prompt_tokens": prompt, "completion_tokens": completion_tokens}
    if cost is not None:
        usage["cost"] = cost
    return {"choices": [{"message": {"content": content}}], "usage": usage}


def docs_change():
    return json.dumps(
        {
            "action": "change",
            "reason": "The README spells recieve, which is a typo.",
            "risk": "low",
            "category": "docs",
            "path": "README.md",
            "old_string": "recieve",
            "new_string": "receive",
            "pr_title": "Fix README typo: receive",
        }
    )


def code_change():
    return json.dumps(
        {
            "action": "change",
            "reason": "add subtracts its arguments.",
            "risk": "review",
            "category": "bugfix",
            "path": "src/app.py",
            "old_string": "return left - right",
            "new_string": "return left + right",
            "pr_title": "Fix add so it adds",
        }
    )


def repo_json(name, branch="main", **extra):
    data = {
        "name": name,
        "default_branch": branch,
        "archived": False,
        "fork": False,
        "private": False,
        "disabled": False,
        "description": f"{name} service",
        "language": extra.pop("language", "Python"),
    }
    data.update(extra)
    return data


class Router:
    """Fake GitHub and OpenRouter HTTP API."""

    def __init__(self):
        self.calls = []
        self.repos = [repo_json("Alpha")]
        self.repo_pages = None
        self.trees = {}
        self.files = {}
        self.llm = [completion(docs_change())]
        self.search_status = 200
        self.open_items = []
        self.recent_items = []
        self.pulls = {}
        self.merge_status = 200
        self.merge_body = {"message": "Required reviews"}

    def request(self, method, url, headers=None, body=None, timeout=60):
        self.calls.append({"method": method, "url": url, "headers": headers or {}, "body": body})
        parsed = urllib.parse.urlparse(url)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)
        if parsed.hostname == "openrouter.ai":
            payload = self.llm.pop(0)
            if isinstance(payload, int):
                return response(payload, {"error": {"message": "unavailable"}})
            return response(200, payload)
        if path == f"/orgs/{ORG}/repos":
            page = int(query.get("page", ["1"])[0])
            if self.repo_pages is not None:
                batch = self.repo_pages[page - 1]
                headers = {}
                if page < len(self.repo_pages):
                    headers["Link"] = (
                        f'<https://api.github.com/orgs/{ORG}/repos?per_page=100&page={page + 1}>; rel="next"'
                    )
                return response(200, batch, headers)
            return response(200, self.repos)
        if path == "/search/issues":
            if self.search_status != 200:
                return response(self.search_status, {"message": "search unavailable"})
            text = query["q"][0]
            items = self.open_items if "is:open" in text else self.recent_items
            return response(200, {"total_count": len(items), "items": items})
        if path.endswith("/pulls") and method == "GET":
            name = path.split("/")[3]
            return response(200, self.pulls.get(name, []))
        if "/git/trees/" in path and method == "GET":
            name = path.split("/")[3]
            branch = urllib.parse.unquote(path.rsplit("/", 1)[-1])
            return response(200, {"truncated": False, "tree": self.trees.get((name, branch), [])})
        if "/contents/" in path and method == "GET":
            name = path.split("/")[3]
            file_path = urllib.parse.unquote(path.split("/contents/", 1)[1])
            blob = self.files.get((name, file_path))
            if blob is None:
                return response(404, {"message": "Not Found"})
            text, sha = blob
            return response(
                200,
                {"type": "file", "encoding": "base64", "sha": sha, "size": len(text), "content": b64(text)},
            )
        if "/git/ref/heads/" in path and method == "GET":
            return response(200, {"object": {"sha": "abc123commit", "type": "commit"}})
        if path.endswith("/git/refs") and method == "POST":
            return response(201, {"ref": json.loads(body)["ref"]})
        if "/contents/" in path and method == "PUT":
            return response(200, {"content": {"path": path}})
        if path.endswith("/pulls") and method == "POST":
            name = path.split("/")[3]
            return response(201, {"number": 7, "html_url": f"https://github.com/{ORG}/{name}/pull/7"})
        if path.endswith("/labels") and "/issues/" not in path and method == "POST":
            return response(201, {"name": "upkeep-bot"})
        if "/issues/" in path and path.endswith("/labels") and method == "POST":
            return response(200, [{"name": "upkeep-bot"}])
        if path.endswith("/merge") and method == "PUT":
            if self.merge_status == 200:
                return response(200, {"merged": True})
            return response(self.merge_status, self.merge_body)
        if method == "DELETE" and "/git/refs/heads/" in path:
            return response(204, None)
        raise AssertionError(f"unexpected {method} {url}")

    def github_writes(self):
        return [
            call
            for call in self.calls
            if call["method"] != "GET" and urllib.parse.urlparse(call["url"]).hostname == "api.github.com"
        ]

    def llm_payloads(self):
        return [
            json.loads(call["body"])
            for call in self.calls
            if urllib.parse.urlparse(call["url"]).hostname == "openrouter.ai"
        ]


def readme_world():
    router = Router()
    router.trees[("Alpha", "main")] = [
        {"path": "README.md", "type": "blob", "mode": "100644", "size": 22}
    ]
    router.files[("Alpha", "README.md")] = ("How to recieve events\n", "blobsha")
    return router


def code_world():
    source = "def add(left, right):\n    return left - right\n"
    router = Router()
    router.llm = [completion(code_change())]
    router.trees[("Alpha", "main")] = [
        {"path": "src/app.py", "type": "blob", "mode": "100644", "size": len(source)}
    ]
    router.files[("Alpha", "src/app.py")] = (source, "codesha")
    return router


def config(**kwargs):
    data = dict(
        command=kwargs.pop("command", "upkeep"),
        org=ORG,
        dry_run=kwargs.pop("dry_run", True),
        now=kwargs.pop("now", NOW),
        auto_merge=kwargs.pop("auto_merge", True),
    )
    data.update(kwargs)
    return upkeep_bot.Config(**data)


class EnvCase(unittest.TestCase):
    def setUp(self):
        self._env = os.environ.copy()
        for key in list(os.environ):
            if key.startswith("UPKEEP_") or key in {
                "LCL_UPKEEP_TOKEN",
                "OPENROUTER_API_KEY",
                "GH_TOKEN",
                "GITHUB_TOKEN",
                "GITHUB_REPOSITORY",
                "GITHUB_STEP_SUMMARY",
            }:
                del os.environ[key]
        os.environ["LCL_UPKEEP_TOKEN"] = "github_pat_testtoken"
        os.environ["OPENROUTER_API_KEY"] = "sk-or-test"

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env)


class ScheduleTests(unittest.TestCase):
    def test_each_repo_is_due_once_per_week(self):
        monday = datetime(2026, 12, 7, tzinfo=timezone.utc)
        self.assertEqual(monday.weekday(), 0)
        self.assertEqual(datetime(2026, 12, 4, tzinfo=timezone.utc).weekday(), 4)
        names = [f"r{index:02d}" for index in range(25)]
        seen = {}
        for day in range(7):
            for block, hour in enumerate((0, 6, 12, 18)):
                moment = monday + timedelta(days=day, hours=hour)
                slot = upkeep_bot.slot_index(moment)
                self.assertEqual(slot, day * 4 + block)
                queue = upkeep_bot.build_queue(names, slot)
                if slot < len(names):
                    seen[queue[0]] = slot
        self.assertEqual(set(seen), set(names))
        self.assertEqual(upkeep_bot.build_queue(names, 27)[0], "r06")

    def test_limits_cover_the_org_without_opening_the_cap(self):
        self.assertEqual(upkeep_bot.resolve_limits("upkeep", 25, None, None), (1, 3))
        self.assertEqual(upkeep_bot.resolve_limits("upkeep", 40, None, None)[0], 2)
        self.assertEqual(upkeep_bot.resolve_limits("upkeep", 25, 100, 100), (5, 6))
        self.assertEqual(upkeep_bot.resolve_limits("dependabot", 25, None, None)[0], 25)
        self.assertEqual(upkeep_bot.resolve_limits("dependabot", 25, 100, None)[0], 30)

    def test_table_cost_uses_the_published_glm_rates(self):
        self.assertAlmostEqual(upkeep_bot.estimate_cost(upkeep_bot.DEFAULT_MODEL, 1_000_000, 0), 0.07)
        self.assertAlmostEqual(upkeep_bot.estimate_cost(upkeep_bot.DEFAULT_MODEL, 0, 1_000_000), 1.40)
        typical = upkeep_bot.estimate_cost(upkeep_bot.DEFAULT_MODEL, 2500, 400)
        self.assertAlmostEqual(typical, (2500 * 0.07 + 400 * 1.40) / 1_000_000)

    def test_recent_and_open_pull_requests(self):
        now = NOW
        cutoff = now - timedelta(days=6)
        items = [
            {
                "repository_url": f"https://api.github.com/repos/{ORG}/Alpha",
                "state": "closed",
                "created_at": (now - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
            {
                "repository_url": f"https://api.github.com/repos/{ORG}/Beta",
                "state": "closed",
                "created_at": (now - timedelta(days=8)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
            {
                "repository_url": f"https://api.github.com/repos/{ORG}/Gamma",
                "state": "open",
                "created_at": (now - timedelta(days=20)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
        ]
        opened, recent = upkeep_bot.classify_search_items(items, cutoff)
        self.assertIn("alpha", recent)
        self.assertNotIn("beta", recent)
        self.assertIn("gamma", opened)
        self.assertNotIn("gamma", recent)


class EcosystemTests(unittest.TestCase):
    def test_detects_manifests_and_skips_vendor(self):
        entries = [
            {"path": "package.json", "type": "blob"},
            {"path": "package-lock.json", "type": "blob"},
            {"path": "vendor/package.json", "type": "blob"},
            {"path": "composer.json", "type": "blob"},
            {"path": "Gemfile", "type": "blob"},
            {"path": "pyproject.toml", "type": "blob"},
            {"path": "uv.lock", "type": "blob"},
            {"path": "Package.swift", "type": "blob"},
            {"path": ".github/workflows/ci.yml", "type": "blob"},
            {"path": ".github/workflows/release.yaml", "type": "blob"},
            {"path": "Dockerfile", "type": "blob"},
        ]
        found = upkeep_bot.detect_ecosystems(entries)
        self.assertIn(("npm", "/"), found)
        self.assertNotIn(("npm", "/vendor"), found)
        self.assertIn(("composer", "/"), found)
        self.assertIn(("bundler", "/"), found)
        self.assertIn(("uv", "/"), found)
        self.assertNotIn(("pip", "/"), found)
        self.assertIn(("swift", "/"), found)
        self.assertIn(("github-actions", "/"), found)
        self.assertIn(("docker", "/"), found)
        self.assertEqual(sum(1 for eco, _directory in found if eco == "github-actions"), 1)

    def test_bun_lock_wins_over_npm_and_pip_stays_without_uv(self):
        found = upkeep_bot.detect_ecosystems(
            [
                {"path": "package.json", "type": "blob"},
                {"path": "bun.lock", "type": "blob"},
                {"path": "requirements.txt", "type": "blob"},
            ]
        )
        ecosystems = {eco for eco, _directory in found}
        self.assertIn("bun", ecosystems)
        self.assertNotIn("npm", ecosystems)
        self.assertIn("pip", ecosystems)

    def test_committed_dependabot_config_matches_this_repo(self):
        entries = []
        for dirpath, dirnames, filenames in os.walk(ROOT):
            dirnames[:] = [name for name in dirnames if name not in {".git", "node_modules", "__pycache__"}]
            for name in filenames:
                relative = Path(dirpath, name).relative_to(ROOT).as_posix()
                entries.append({"path": relative, "type": "blob"})
        expected = upkeep_bot.render_dependabot(upkeep_bot.detect_ecosystems(entries))
        actual = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
        self.assertEqual(actual, expected)
        self.assertIn('package-ecosystem: "github-actions"', actual)
        self.assertIn('package-ecosystem: "npm"', actual)
        self.assertIn('package-ecosystem: "pip"', actual)
        self.assertIn('directory: "/packaging/python"', actual)
        self.assertIn('interval: "weekly"', actual)


class ValidationTests(unittest.TestCase):
    def repo(self):
        return upkeep_bot.Repo("Alpha", "main", False, False, False, False, "Alpha service", "Python")

    def test_readme_typo_can_auto_merge_and_code_cannot(self):
        blob = upkeep_bot.FileBlob("README.md", "How to recieve events\n", "sha", shown="How to recieve events\n")
        proposal = json.loads(docs_change())
        change = upkeep_bot.validate_change(proposal, [blob], [{"path": "README.md", "type": "blob"}], self.repo(), True, "z-ai/glm-5.3")
        self.assertIsInstance(change, upkeep_bot.Change)
        self.assertTrue(change.merge)
        self.assertIn("receive", change.new_text)
        whole = upkeep_bot.FileBlob("README.md", "Hello\n", "sha", shown="Hello\n")
        whole_proposal = dict(proposal, old_string="Hello", new_string="Hello there")
        whole_change = upkeep_bot.validate_change(
            whole_proposal, [whole], [{"path": "README.md", "type": "blob"}], self.repo(), True, "model"
        )
        self.assertFalse(whole_change.merge)
        code = upkeep_bot.FileBlob("src/app.py", "def add(left, right):\n    return left - right\n", "sha")
        code_proposal = json.loads(code_change())
        code_proposal["category"] = "docs"
        code_proposal["risk"] = "low"
        refused = upkeep_bot.validate_change(
            code_proposal, [code], [{"path": "src/app.py", "type": "blob"}], self.repo(), True, "model"
        )
        self.assertFalse(refused.merge)
        self.assertFalse(upkeep_bot.is_safe_automerge_path(".github/README.md"))
        self.assertTrue(upkeep_bot.is_safe_automerge_path("docs/guide.md"))
        self.assertTrue(upkeep_bot.is_safe_automerge_path(".gitignore"))

    def test_rejects_filler_secrets_and_overbroad_gitignore(self):
        blob = upkeep_bot.FileBlob("README.md", "hello\n", "sha", shown="hello\n")
        entries = [{"path": "README.md", "type": "blob"}]
        whitespace = {
            "action": "change",
            "reason": "spacing",
            "risk": "low",
            "category": "docs",
            "path": "README.md",
            "old_string": "hello",
            "new_string": "hello\n",
            "pr_title": "Tidy README",
        }
        self.assertIsInstance(upkeep_bot.validate_change(whitespace, [blob], entries, self.repo(), True, "m"), str)
        secret = dict(whitespace, old_string="hello", new_string="hello ghp_abcdefghijklmnopqrstuvwxyz")
        self.assertIn("secret", upkeep_bot.validate_change(secret, [blob], entries, self.repo(), True, "m"))
        created = {
            "action": "change",
            "reason": "ignore secrets",
            "risk": "low",
            "category": "config",
            "path": ".gitignore",
            "old_string": "",
            "new_string": "*\n",
            "pr_title": "Ignore everything",
        }
        self.assertIn("whole tree", upkeep_bot.validate_change(created, [], [], self.repo(), True, "m"))
        duplicate = dict(whitespace, old_string="l", new_string="L")
        doubled = upkeep_bot.FileBlob("README.md", "hello\n", "sha", shown="hello\n")
        self.assertIn("exactly once", upkeep_bot.validate_change(duplicate, [doubled], entries, self.repo(), True, "m"))

    def test_rejects_a_destructive_readme_rewrite(self):
        original = ("Useful setup notes. " * 40) + "\n"
        blob = upkeep_bot.FileBlob("README.md", original, "sha", shown=original)
        proposal = {
            "action": "change",
            "reason": "shorter",
            "risk": "low",
            "category": "docs",
            "path": "README.md",
            "old_string": original.strip(),
            "new_string": "Hi",
            "pr_title": "Rewrite README",
        }
        result = upkeep_bot.validate_change(proposal, [blob], [{"path": "README.md", "type": "blob"}], self.repo(), True, "m")
        self.assertIsInstance(result, str)


class DryRunTests(EnvCase):
    def test_dry_run_prints_the_proposal_and_does_not_write(self):
        router = readme_world()
        summary = Path(os.environ.get("TMPDIR", "/tmp")) / "lcl-upkeep-summary.md"
        os.environ["GITHUB_STEP_SUMMARY"] = str(summary)
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = upkeep_bot.main(["upkeep", "--dry-run", "--only", "Alpha"], http=router)
        output = buffer.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("DRY RUN", output)
        self.assertIn("Fix README typo: receive", output)
        self.assertIn("recieve", output)
        self.assertIn("receive", output)
        self.assertIn("Estimated cost: $0.010000", output)
        self.assertIn("OpenRouter reported cost", output)
        self.assertEqual(router.github_writes(), [])
        self.assertEqual(len(router.llm_payloads()), 1)
        self.assertEqual(router.llm_payloads()[0]["model"], "z-ai/glm-5.3")
        self.assertIn("recieve", router.llm_payloads()[0]["messages"][1]["content"])
        self.assertNotIn("github_pat_testtoken", output)
        self.assertNotIn("sk-or-test", output)
        self.assertIn("Estimated cost", summary.read_text(encoding="utf-8"))
        summary.unlink()

    def test_model_skip_writes_nothing(self):
        router = readme_world()
        router.llm = [completion(json.dumps({"action": "skip", "reason": "The slice is already clear."}))]
        report = upkeep_bot.run_upkeep(config(), upkeep_bot.Github(router, "github_pat_testtoken"), upkeep_bot.OpenRouter(router, "sk-or-test", upkeep_bot.DEFAULT_MODEL, upkeep_bot.FALLBACK_MODEL))
        self.assertEqual(report.proposals, [])
        self.assertTrue(any("already clear" in note for note in report.notes))
        self.assertEqual(router.github_writes(), [])

    def test_open_bot_pr_skips_before_the_model(self):
        router = readme_world()
        router.open_items = [
            {
                "repository_url": f"https://api.github.com/repos/{ORG}/Alpha",
                "state": "open",
                "created_at": "2026-11-01T00:00:00Z",
                "body": "Upkeep-Bot: maintenance",
            }
        ]
        report = upkeep_bot.run_upkeep(
            config(),
            upkeep_bot.Github(router, "token"),
            upkeep_bot.OpenRouter(router, "key", upkeep_bot.DEFAULT_MODEL, upkeep_bot.FALLBACK_MODEL),
        )
        self.assertEqual(report.examined, 0)
        self.assertTrue(any("already open" in note for note in report.notes))
        self.assertEqual(router.llm_payloads(), [])

    def test_one_pull_request_cap_stops_after_the_first_change(self):
        router = readme_world()
        router.repos = [repo_json("Alpha"), repo_json("Beta")]
        router.trees[("Beta", "main")] = router.trees[("Alpha", "main")]
        router.files[("Beta", "README.md")] = router.files[("Alpha", "README.md")]
        report = upkeep_bot.run_upkeep(
            config(max_prs=1),
            upkeep_bot.Github(router, "token"),
            upkeep_bot.OpenRouter(router, "key", upkeep_bot.DEFAULT_MODEL, upkeep_bot.FALLBACK_MODEL),
        )
        self.assertEqual(len(report.proposals), 1)
        self.assertEqual(report.proposals[0]["repo"], "Alpha")
        self.assertEqual(len(router.llm_payloads()), 1)

    def test_fallback_model_and_reasoning_retry(self):
        router = readme_world()
        router.llm = [503, completion(docs_change())]
        upkeep_bot.run_upkeep(
            config(),
            upkeep_bot.Github(router, "token"),
            upkeep_bot.OpenRouter(router, "key", upkeep_bot.DEFAULT_MODEL, upkeep_bot.FALLBACK_MODEL),
        )
        payloads = router.llm_payloads()
        self.assertEqual([item["model"] for item in payloads], [upkeep_bot.DEFAULT_MODEL, upkeep_bot.FALLBACK_MODEL])

        router = readme_world()
        router.llm = [400, completion(docs_change())]
        upkeep_bot.run_upkeep(
            config(),
            upkeep_bot.Github(router, "token"),
            upkeep_bot.OpenRouter(router, "key", upkeep_bot.DEFAULT_MODEL, upkeep_bot.FALLBACK_MODEL),
        )
        payloads = router.llm_payloads()
        self.assertEqual(len(payloads), 2)
        self.assertIn("reasoning", payloads[0])
        self.assertNotIn("reasoning", payloads[1])
        self.assertEqual(payloads[0]["model"], payloads[1]["model"])

    def test_live_docs_change_merges_and_code_change_stays_open(self):
        router = readme_world()
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            report = upkeep_bot.run_upkeep(
                config(dry_run=False),
                upkeep_bot.Github(router, "token"),
                upkeep_bot.OpenRouter(router, "key", upkeep_bot.DEFAULT_MODEL, upkeep_bot.FALLBACK_MODEL),
            )
        self.assertEqual(report.opened[0]["url"], f"https://github.com/{ORG}/Alpha/pull/7")
        self.assertTrue(report.opened[0]["merged"])
        methods = [(call["method"], urllib.parse.urlparse(call["url"]).path) for call in router.github_writes()]
        self.assertIn(("POST", f"/repos/{ORG}/Alpha/git/refs"), methods)
        self.assertIn(("PUT", f"/repos/{ORG}/Alpha/pulls/7/merge"), methods)
        self.assertTrue(any(method == "DELETE" for method, _path in methods))
        put = next(call for call in router.calls if call["method"] == "PUT" and "/contents/" in call["url"])
        body = json.loads(put["body"])
        self.assertEqual(body["sha"], "blobsha")
        self.assertIn("receive", base64.b64decode(body["content"]).decode())
        merge = next(call for call in router.calls if call["url"].endswith("/merge"))
        self.assertEqual(json.loads(merge["body"])["merge_method"], "squash")
        pull = next(call for call in router.calls if call["method"] == "POST" and call["url"].endswith("/pulls"))
        self.assertEqual(json.loads(pull["body"])["base"], "main")
        self.assertIn("Upkeep-Bot: maintenance", json.loads(pull["body"])["body"])

        router = code_world()
        with redirect_stdout(io.StringIO()):
            report = upkeep_bot.run_upkeep(
                config(dry_run=False),
                upkeep_bot.Github(router, "token"),
                upkeep_bot.OpenRouter(router, "key", upkeep_bot.DEFAULT_MODEL, upkeep_bot.FALLBACK_MODEL),
            )
        self.assertFalse(report.opened[0]["merged"])
        self.assertFalse(any(call["method"] == "DELETE" for call in router.calls))
        self.assertFalse(any(call["url"].endswith("/merge") for call in router.calls))

    def test_merge_block_leaves_the_pull_request_open(self):
        router = readme_world()
        router.merge_status = 405
        with redirect_stdout(io.StringIO()) as buffer:
            report = upkeep_bot.run_upkeep(
                config(dry_run=False),
                upkeep_bot.Github(router, "token"),
                upkeep_bot.OpenRouter(router, "key", upkeep_bot.DEFAULT_MODEL, upkeep_bot.FALLBACK_MODEL),
            )
        output = buffer.getvalue()
        self.assertFalse(report.opened[0]["merged"])
        self.assertIn("stays open", output)
        self.assertFalse(any(call["method"] == "DELETE" for call in router.calls))

    def test_master_is_the_base_when_that_is_the_default_branch(self):
        router = readme_world()
        router.repos = [repo_json("Alpha", branch="master")]
        router.trees[("Alpha", "master")] = router.trees.pop(("Alpha", "main"))
        with redirect_stdout(io.StringIO()):
            upkeep_bot.run_upkeep(
                config(dry_run=False),
                upkeep_bot.Github(router, "token"),
                upkeep_bot.OpenRouter(router, "key", upkeep_bot.DEFAULT_MODEL, upkeep_bot.FALLBACK_MODEL),
            )
        pull = next(call for call in router.calls if call["method"] == "POST" and call["url"].endswith("/pulls"))
        self.assertEqual(json.loads(pull["body"])["base"], "master")
        self.assertTrue(any("/git/trees/master" in call["url"] for call in router.calls))

    def test_forks_archived_and_excluded_repos_are_not_reviewed(self):
        router = Router()
        router.repos = [
            repo_json("Alpha"),
            repo_json("Beta", fork=True),
            repo_json("Gamma", archived=True),
            repo_json("Delta"),
            repo_json("Epsilon", disabled=True),
        ]
        router.llm = [completion(json.dumps({"action": "skip", "reason": "nothing to add"}))]
        router.trees[("Alpha", "main")] = [{"path": "README.md", "type": "blob", "mode": "100644", "size": 12}]
        router.files[("Alpha", "README.md")] = ("# Alpha\n", "sha")
        with redirect_stdout(io.StringIO()):
            report = upkeep_bot.run_upkeep(
                config(exclude={"delta"}),
                upkeep_bot.Github(router, "token"),
                upkeep_bot.OpenRouter(router, "key", upkeep_bot.DEFAULT_MODEL, upkeep_bot.FALLBACK_MODEL),
            )
        self.assertEqual(report.eligible, ["Alpha"])
        joined = "\n".join(report.notes)
        self.assertIn("fork", joined)
        self.assertIn("archived", joined)
        self.assertIn("excluded", joined)
        self.assertIn("disabled", joined)

    def test_list_repos_follows_the_next_link(self):
        router = Router()
        router.repo_pages = [[repo_json("Alpha")], [repo_json("Beta")]]
        router.llm = [completion(json.dumps({"action": "skip", "reason": "nothing"}))]
        for name in ("Alpha", "Beta"):
            router.trees[(name, "main")] = [{"path": "README.md", "type": "blob", "mode": "100644", "size": 8}]
            router.files[(name, "README.md")] = (f"# {name}\n", "sha")
        with redirect_stdout(io.StringIO()):
            report = upkeep_bot.run_upkeep(
                config(max_examine=1),
                upkeep_bot.Github(router, "token"),
                upkeep_bot.OpenRouter(router, "key", upkeep_bot.DEFAULT_MODEL, upkeep_bot.FALLBACK_MODEL),
            )
        self.assertEqual(report.eligible, ["Alpha", "Beta"])

    def test_pagination_refuses_an_off_host_link(self):
        class OneShot:
            def __init__(self):
                self.urls = []

            def request(self, method, url, headers=None, body=None, timeout=60):
                self.urls.append(url)
                return response(
                    200,
                    [repo_json("Alpha")],
                    {"Link": '<https://evil.example/repos?page=2>; rel="next"'},
                )

        client = OneShot()
        with self.assertRaises(upkeep_bot.FatalError):
            upkeep_bot.Github(client, "token").list_repos(ORG)
        self.assertEqual(len(client.urls), 1)
        self.assertEqual(urllib.parse.urlparse(client.urls[0]).hostname, "api.github.com")

    def test_search_failure_falls_back_to_pull_lists(self):
        router = readme_world()
        router.search_status = 403
        router.pulls["Alpha"] = [
            {
                "state": "open",
                "body": "Upkeep-Bot: maintenance",
                "head": {"ref": "upkeep/old"},
                "created_at": "2026-12-06T00:00:00Z",
                "base": {"repo": {"name": "Alpha"}},
            }
        ]
        with redirect_stdout(io.StringIO()):
            report = upkeep_bot.run_upkeep(
                config(),
                upkeep_bot.Github(router, "token"),
                upkeep_bot.OpenRouter(router, "key", upkeep_bot.DEFAULT_MODEL, upkeep_bot.FALLBACK_MODEL),
            )
        self.assertEqual(report.examined, 0)
        self.assertTrue(any("/pulls" in call["url"] for call in router.calls))
        self.assertEqual(router.llm_payloads(), [])


class DependabotRunTests(EnvCase):
    def test_dry_run_prints_yaml_without_writes(self):
        router = Router()
        router.trees[("Alpha", "main")] = [
            {"path": "package.json", "type": "blob"},
            {"path": "vendor/package.json", "type": "blob"},
            {"path": ".github/workflows/ci.yml", "type": "blob"},
        ]
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            report = upkeep_bot.run_dependabot(config(command="dependabot"), upkeep_bot.Github(router, "token"))
        output = buffer.getvalue()
        self.assertIn("DRY RUN", output)
        self.assertIn('package-ecosystem: "npm"', output)
        self.assertIn('package-ecosystem: "github-actions"', output)
        self.assertNotIn("/vendor", output)
        self.assertEqual(len(report.proposals), 1)
        self.assertEqual(router.github_writes(), [])

    def test_existing_config_is_left_alone(self):
        router = Router()
        router.trees[("Alpha", "main")] = [{"path": "package.json", "type": "blob"}]
        router.files[("Alpha", ".github/dependabot.yml")] = ("version: 2\n", "sha")
        with redirect_stdout(io.StringIO()):
            report = upkeep_bot.run_dependabot(config(command="dependabot", dry_run=False), upkeep_bot.Github(router, "token"))
        self.assertEqual(report.opened, [])
        self.assertTrue(any("already exists" in note for note in report.notes))
        self.assertEqual(router.github_writes(), [])

    def test_rollout_opens_and_merges_on_the_default_branch(self):
        router = Router()
        router.repos = [repo_json("Alpha", branch="master", language="Ruby")]
        router.trees[("Alpha", "master")] = [
            {"path": "Gemfile", "type": "blob"},
            {"path": ".github/workflows/ci.yml", "type": "blob"},
        ]
        with redirect_stdout(io.StringIO()):
            report = upkeep_bot.run_dependabot(config(command="dependabot", dry_run=False), upkeep_bot.Github(router, "token"))
        self.assertTrue(report.opened[0]["merged"])
        pull = next(call for call in router.calls if call["method"] == "POST" and call["url"].endswith("/pulls"))
        body = json.loads(pull["body"])
        self.assertEqual(body["base"], "master")
        self.assertIn("Upkeep-Bot: dependabot", body["body"])
        self.assertIn("bundler", body["body"])
        put = next(call for call in router.calls if call["method"] == "PUT" and "/contents/" in call["url"])
        written = base64.b64decode(json.loads(put["body"])["content"]).decode()
        self.assertIn('package-ecosystem: "bundler"', written)
        self.assertNotIn("sha", json.loads(put["body"]))
        merge = json.loads(next(call for call in router.calls if call["url"].endswith("/merge"))["body"])
        self.assertEqual(merge["commit_message"], "Upkeep-Bot: dependabot")


class CliTests(EnvCase):
    def test_missing_token_and_host_guard(self):
        del os.environ["LCL_UPKEEP_TOKEN"]
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = upkeep_bot.main(["upkeep", "--dry-run"], http=Router())
        self.assertEqual(code, 1)
        self.assertIn("LCL_UPKEEP_TOKEN", buffer.getvalue())

        os.environ["LCL_UPKEEP_TOKEN"] = "github_pat_testtoken"
        os.environ["UPKEEP_REQUIRE_REPOSITORY"] = f"{ORG}/LCL-Command"
        os.environ["GITHUB_REPOSITORY"] = "someone/fork"
        with redirect_stdout(io.StringIO()) as buffer:
            code = upkeep_bot.main(["upkeep", "--dry-run"], http=Router())
        self.assertEqual(code, 1)
        self.assertIn("LCL-Command", buffer.getvalue())

    def test_openrouter_auth_failure_stops_the_run(self):
        router = readme_world()
        router.llm = [401]
        with redirect_stdout(io.StringIO()) as buffer:
            code = upkeep_bot.main(["upkeep", "--dry-run", "--only", "Alpha"], http=router)
        self.assertEqual(code, 1)
        self.assertIn("OpenRouter", buffer.getvalue())
        self.assertNotIn("sk-or-test", buffer.getvalue())

    def test_exclude_file_and_min_days_cap(self):
        path = ROOT / "upkeep" / "exclude.txt"
        self.assertTrue(path.is_file())
        names = upkeep_bot.load_exclude(path, "Extra, #nope")
        self.assertIn("extra", names)
        args = upkeep_bot.build_parser().parse_args(["upkeep"])
        os.environ["UPKEEP_MIN_DAYS"] = "12"
        loaded = upkeep_bot.config_from_args(args)
        self.assertEqual(loaded.min_days, 6)

    def test_workflow_and_readme_document_the_switches(self):
        workflow = (ROOT / ".github" / "workflows" / "upkeep.yml").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("17 */6 * * *", workflow)
        self.assertIn("OPENROUTER_API_KEY", workflow)
        self.assertIn("LCL_UPKEEP_TOKEN", workflow)
        self.assertIn("dry_run", workflow)
        self.assertIn("dependabot", workflow)
        self.assertIn("contents: read", workflow)
        self.assertIn("OPENROUTER_API_KEY", readme)
        self.assertIn("LCL_UPKEEP_TOKEN", readme)
        self.assertIn("Contents", readme)
        self.assertIn("Pull requests", readme)
        self.assertIn("Estimate", readme)
        self.assertIn("$0.09", readme)
        self.assertIn("z-ai/glm-5.3", readme)
        self.assertIn("z-ai/glm-5.3-flash", readme)


def gha_truthy(value):
    """GitHub Actions && / || truthiness. The string "false" is truthy."""
    if value is None or value is False:
        return False
    if isinstance(value, str):
        return value != ""
    if isinstance(value, (int, float)):
        return value != 0
    return bool(value)


def evaluate_gha(expression, env):
    """Evaluate the subset of GitHub Actions expressions used in upkeep.yml."""
    token_re = re.compile(
        r"\s+|(?P<op>\|\||&&|==|!=)|(?P<paren>[()])|(?P<str>'(?:[^']*)')|(?P<word>[A-Za-z_][A-Za-z0-9_.]*)"
    )
    tokens = []
    position = 0
    while position < len(expression):
        match = token_re.match(expression, position)
        if not match:
            raise AssertionError(f"cannot tokenize {expression[position:]!r}")
        position = match.end()
        if match.group("op") or match.group("paren"):
            tokens.append(match.group(0))
        elif match.group("str") is not None:
            tokens.append(match.group("str")[1:-1])
        elif match.group("word"):
            word = match.group("word")
            tokens.append({"true": True, "false": False, "null": None}.get(word, env.get(word)))
    index = 0

    def peek():
        return tokens[index] if index < len(tokens) else None

    def parse_or():
        nonlocal index
        left = parse_and()
        while peek() == "||":
            index += 1
            right = parse_and()
            left = left if gha_truthy(left) else right
        return left

    def parse_and():
        nonlocal index
        left = parse_eq()
        while peek() == "&&":
            index += 1
            right = parse_eq()
            left = right if gha_truthy(left) else left
        return left

    def parse_eq():
        nonlocal index
        left = parse_primary()
        if peek() in {"==", "!="}:
            op = tokens[index]
            index += 1
            right = parse_primary()
            return left == right if op == "==" else left != right
        return left

    def parse_primary():
        nonlocal index
        token = tokens[index]
        index += 1
        if token == "(":
            value = parse_or()
            if tokens[index] != ")":
                raise AssertionError("missing )")
            index += 1
            return value
        return token

    value = parse_or()
    if index != len(tokens):
        raise AssertionError(f"unparsed tokens: {tokens[index:]}")
    return value


def workflow_expression(name):
    workflow = (ROOT / ".github" / "workflows" / "upkeep.yml").read_text(encoding="utf-8")
    prefix = name + ": ${{"
    for line in workflow.splitlines():
        stripped = line.strip()
        if stripped.startswith(prefix) and stripped.endswith("}}"):
            return stripped[len(prefix) : -2].strip()
    raise AssertionError(f"{name} expression not found")


class WorkflowDispatchFlagTests(unittest.TestCase):
    def env(self, event_name, dry_run=None, event_dry_run=None, auto_merge=None, event_auto_merge=None):
        return {
            "github.event_name": event_name,
            "inputs.dry_run": dry_run,
            "github.event.inputs.dry_run": event_dry_run,
            "inputs.auto_merge": auto_merge,
            "github.event.inputs.auto_merge": event_auto_merge,
        }

    def test_string_false_is_truthy_and_the_old_pattern_is_gone(self):
        self.assertTrue(gha_truthy("false"))
        workflow = (ROOT / ".github" / "workflows" / "upkeep.yml").read_text(encoding="utf-8")
        self.assertNotIn("inputs.dry_run && 'true'", workflow)
        self.assertNotIn("inputs.auto_merge && 'true'", workflow)
        self.assertIn('if [ "${UPKEEP_DRY_RUN}" = "true" ]', workflow)

    def test_scheduled_runs_stay_live_and_still_auto_merge(self):
        env = self.env("schedule")
        self.assertEqual(evaluate_gha(workflow_expression("UPKEEP_DRY_RUN"), env), "false")
        self.assertEqual(evaluate_gha(workflow_expression("UPKEEP_AUTO_MERGE"), env), "true")
        previous = os.environ.get("UPKEEP_DRY_RUN")
        os.environ["UPKEEP_DRY_RUN"] = "false"
        try:
            self.assertFalse(upkeep_bot.env_bool("UPKEEP_DRY_RUN"))
        finally:
            if previous is None:
                os.environ.pop("UPKEEP_DRY_RUN", None)
            else:
                os.environ["UPKEEP_DRY_RUN"] = previous

    def test_dispatch_false_is_live_for_both_boolean_and_string_inputs(self):
        expression = workflow_expression("UPKEEP_DRY_RUN")
        boolean_false = self.env("workflow_dispatch", dry_run=False, event_dry_run="false")
        string_only_false = self.env("workflow_dispatch", event_dry_run="false")
        self.assertEqual(evaluate_gha(expression, boolean_false), "false")
        self.assertEqual(evaluate_gha(expression, string_only_false), "false")
        boolean_true = self.env("workflow_dispatch", dry_run=True, event_dry_run="true")
        string_only_true = self.env("workflow_dispatch", event_dry_run="true")
        self.assertEqual(evaluate_gha(expression, boolean_true), "true")
        self.assertEqual(evaluate_gha(expression, string_only_true), "true")

    def test_dispatch_can_turn_auto_merge_off(self):
        expression = workflow_expression("UPKEEP_AUTO_MERGE")
        self.assertEqual(
            evaluate_gha(expression, self.env("workflow_dispatch", auto_merge=False, event_auto_merge="false")),
            "false",
        )
        self.assertEqual(
            evaluate_gha(expression, self.env("workflow_dispatch", auto_merge=True, event_auto_merge="true")),
            "true",
        )


if __name__ == "__main__":
    unittest.main()

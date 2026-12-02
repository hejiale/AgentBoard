"""Read-only impact analysis across API index, tests, runs and knowledge."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlsplit

from agentboard.config import Settings
from agentboard.services.api_diagnose import resolve_project
from agentboard.services.api_index import ApiIndexStore
from agentboard.services.knowledge import KnowledgeStore
from agentboard.services.prompts import PromptStore
from agentboard.services.test_cases import TestCaseStore

URL_RE = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)
PATH_RE = re.compile(r"(?<![\w.])/(?:[A-Za-z0-9_{}.\-]+/)*[A-Za-z0-9_{}.\-]+")
SKIP_PREFIXES = (
    "/assets",
    "/static",
    "/@vite",
    "/@fs",
    "/src",
    "/node_modules",
    "/favicon",
)
SKIP_SUFFIXES = (
    ".js",
    ".mjs",
    ".ts",
    ".tsx",
    ".css",
    ".map",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".ico",
    ".html",
    ".woff",
    ".woff2",
    ".ttf",
)


def _unique_paths(text: str, limit: int = 40) -> list[str]:
    found: list[str] = []
    for url in URL_RE.findall(text or ""):
        try:
            path = urlsplit(url).path
        except ValueError:
            continue
        if path:
            found.append(path)
    found.extend(PATH_RE.findall(URL_RE.sub(" ", text or "")))
    result: list[str] = []
    for raw in found:
        path = raw.split("?", 1)[0].split("#", 1)[0].rstrip(".,;:)]}")
        path = path.split("{", 1)[0].rstrip("/")
        if path.count("/") < 1:
            continue
        if not path.startswith("/"):
            path = "/" + path
        if len(path) < 2 or path.startswith(SKIP_PREFIXES):
            continue
        if path.lower().endswith(SKIP_SUFFIXES):
            continue
        if path not in result:
            result.append(path)
        if len(result) >= limit:
            break
    return result


def _dedupe_pages(endpoints: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, str]] = set()
    result: list[dict[str, Any]] = []
    for endpoint in endpoints:
        for page in endpoint.get("pages", []):
            key = (
                str(page.get("app") or ""),
                str(page.get("pageFile") or ""),
                str(page.get("routePath") or ""),
            )
            if key in seen:
                continue
            seen.add(key)
            result.append(page)
    return result


class ImpactService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.api_index = ApiIndexStore(settings)
        self.knowledge = KnowledgeStore(settings)
        self.tests = TestCaseStore(settings)
        self.prompts = PromptStore(settings)

    def project_id(self, project_id: str | None = None) -> str:
        return str(resolve_project(self.settings, project_id)["id"])

    # ------------------------------------------------------------------ API
    def api(
        self,
        query: str,
        project_id: str | None = None,
        method: str | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        pid = self.project_id(project_id)
        result = self.api_index.lookup(
            pid, query, method=method, limit=limit, with_pages=False
        )
        endpoints = result.get("endpoints", [])
        pages = _dedupe_pages(endpoints)
        needles = [query]
        for endpoint in endpoints:
            needles.extend(
                [
                    str(endpoint.get("path") or ""),
                    str(endpoint.get("operationId") or ""),
                    str(endpoint.get("summary") or ""),
                ]
            )
        needles.extend(str(page.get("routePath") or "") for page in pages)
        needles = [item for item in dict.fromkeys(needles) if item]
        return {
            "projectId": pid,
            "query": query,
            "method": method,
            "endpoints": endpoints,
            "pages": pages,
            "services": self._services(endpoints),
            "tests": self._matching_tests(pid, needles),
            "runs": self._matching_runs(pid, needles),
            "knowledge": self._knowledge(pid, query),
        }

    def page(
        self, page_file: str, project_id: str | None = None, limit: int = 100
    ) -> dict[str, Any]:
        pid = self.project_id(project_id)
        result = self.api_index.endpoints_for_page(pid, page_file, limit=limit)
        endpoints = result.get("endpoints", [])
        pages = _dedupe_pages(endpoints)
        needles = [page_file, Path(page_file).name]
        needles.extend(str(page.get("routePath") or "") for page in pages)
        needles = [item for item in dict.fromkeys(needles) if item]
        return {
            "projectId": pid,
            "pageFile": page_file,
            "endpoints": endpoints,
            "pages": pages,
            "services": self._services(endpoints),
            "tests": self._matching_tests(pid, needles),
            "runs": self._matching_runs(pid, needles),
        }

    def service(
        self, service: str, project_id: str | None = None, limit: int = 200
    ) -> dict[str, Any]:
        pid = self.project_id(project_id)
        result = self.api_index.endpoints_for_service(pid, service, limit=limit)
        endpoints = result.get("endpoints", [])
        pages = _dedupe_pages(endpoints)
        needles = [service]
        needles.extend(str(endpoint.get("path") or "") for endpoint in endpoints)
        needles = [item for item in dict.fromkeys(needles) if item]
        return {
            "projectId": pid,
            "service": service,
            "endpoints": endpoints,
            "pages": pages,
            "tests": self._matching_tests(pid, needles),
            "runs": self._matching_runs(pid, needles),
        }

    def search(
        self,
        query: str,
        project_id: str | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        pid = self.project_id(project_id)
        endpoints = self.api_index.search(
            pid, query, limit=max(1, min(limit, 50)), with_pages=True
        )
        return {
            "projectId": pid,
            "query": query,
            "endpoints": endpoints.get("endpoints", []),
            "tests": self._matching_tests(pid, [query]),
            "runs": self._matching_runs(pid, [query]),
            "knowledge": self._knowledge(pid, query, limit=limit),
            "prompts": self.prompts.list(keyword=query)[: max(1, limit)],
        }

    # ------------------------------------------------------------------ tests
    def test(self, case_id: str) -> dict[str, Any]:
        case = self.tests.get(case_id)
        if case is None:
            raise ValueError("测试用例不存在")
        pid = str(case["projectId"])
        paths = _unique_paths(f"{case.get('url', '')}\n{case.get('steps', '')}")
        runs: list[dict[str, Any]] = []
        for summary in self.tests.list_runs(case_id=case_id, limit=5):
            run = self.tests.get_run(str(summary["id"]))
            if run is None:
                continue
            runs.append(
                {
                    "id": run["id"],
                    "status": run["status"],
                    "startedAt": run["startedAt"],
                }
            )
            paths.extend(_unique_paths("\n".join(self._run_texts(run))))
        paths = list(dict.fromkeys(paths))
        endpoints = self._lookup_paths(pid, paths)
        return {
            "projectId": pid,
            "case": case,
            "paths": paths,
            "runs": runs,
            "endpoints": endpoints,
            "pages": _dedupe_pages(endpoints),
            "services": self._services(endpoints),
        }

    @staticmethod
    def _run_texts(run: dict[str, Any]) -> list[str]:
        texts = [str(run.get("pageUrl") or ""), str(run.get("error") or "")]
        for step in run.get("steps", []):
            texts.append(str(step.get("raw") or ""))
            texts.append(str(step.get("error") or ""))
        for event in run.get("events", []):
            texts.append(str(event.get("text") or ""))
            texts.append(str(event.get("url") or ""))
        return texts

    def run(self, run_id: str) -> dict[str, Any]:
        run = self.tests.get_run(run_id)
        if run is None:
            raise ValueError("执行记录不存在")
        pid = str(run["projectId"])
        paths = _unique_paths("\n".join(self._run_texts(run)))
        endpoints = self._lookup_paths(pid, paths)
        try:
            similar = self.knowledge.similar_failures(run_id, limit=5)
        except Exception:  # noqa: BLE001
            similar = []
        return {
            "projectId": pid,
            "run": run,
            "paths": paths,
            "endpoints": endpoints,
            "pages": _dedupe_pages(endpoints),
            "services": self._services(endpoints),
            "similar": similar,
        }

    # ---------------------------------------------------------------- helpers
    def _lookup_paths(
        self, project_id: str, paths: Iterable[str], limit: int = 40
    ) -> list[dict[str, Any]]:
        endpoints: list[dict[str, Any]] = []
        seen: set[str] = set()
        for path in paths:
            result = self.api_index.lookup(
                project_id, path, limit=5, with_pages=True
            )
            items = result.get("endpoints", [])
            if not items:
                result = self.api_index.lookup(
                    project_id, path, limit=5, with_pages=False
                )
                items = result.get("endpoints", [])
            for endpoint in items:
                endpoint_id = str(endpoint.get("id") or "")
                if endpoint_id and endpoint_id not in seen:
                    seen.add(endpoint_id)
                    endpoints.append(endpoint)
            if len(endpoints) >= limit:
                break
        return endpoints

    @staticmethod
    def _services(endpoints: Iterable[dict[str, Any]]) -> list[dict[str, str]]:
        seen: set[tuple[str, str]] = set()
        result: list[dict[str, str]] = []
        for endpoint in endpoints:
            key = (
                str(endpoint.get("serviceFile") or ""),
                str(endpoint.get("serviceName") or ""),
            )
            if key == ("", "") or key in seen:
                continue
            seen.add(key)
            result.append({"file": key[0], "name": key[1]})
        return result

    def _matching_tests(
        self, project_id: str, needles: Iterable[str], limit: int = 20
    ) -> list[dict[str, Any]]:
        lowered = [item.lower() for item in needles if item]
        if not lowered:
            return []
        result: list[dict[str, Any]] = []
        for summary in self.tests.list(project_id):
            case = self.tests.get(str(summary["id"]))
            if case is None:
                continue
            haystack = "\n".join(
                str(case.get(key) or "")
                for key in ("name", "url", "description", "steps", "tags")
            ).lower()
            matches = [needle for needle in lowered if needle in haystack]
            if not matches:
                continue
            result.append({**case, "matches": matches[:8]})
            if len(result) >= limit:
                break
        return result

    def _matching_runs(
        self, project_id: str, needles: Iterable[str], limit: int = 10
    ) -> list[dict[str, Any]]:
        lowered = [item.lower() for item in needles if item]
        if not lowered:
            return []
        result: list[dict[str, Any]] = []
        for summary in self.tests.list_runs(project_id=project_id, limit=50):
            run = self.tests.get_run(str(summary["id"]))
            if run is None:
                continue
            texts = [str(run.get("error") or ""), str(run.get("pageUrl") or "")]
            for step in run.get("steps", []):
                texts.append(str(step.get("raw") or ""))
                texts.append(str(step.get("error") or ""))
            for event in run.get("events", []):
                texts.append(str(event.get("text") or ""))
                texts.append(str(event.get("url") or ""))
            haystack = "\n".join(texts).lower()
            matches = [needle for needle in lowered if needle in haystack]
            if matches:
                result.append({**summary, "matches": matches[:8]})
            if len(result) >= limit:
                break
        return result

    def _knowledge(
        self, project_id: str, query: str, limit: int = 10
    ) -> dict[str, Any]:
        try:
            return self.knowledge.search(query, project_id=project_id, limit=limit)
        except Exception:  # noqa: BLE001
            return {"query": query, "count": 0, "hits": []}
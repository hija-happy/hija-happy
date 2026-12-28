#!/usr/bin/env python3
"""Scan owned GitHub repositories and update top 5 tech stacks in README.md."""

from __future__ import annotations

import base64
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from html import escape
from pathlib import Path
from typing import Any

API_BASE = "https://api.github.com"
START_MARKER = "<!-- STACK:START -->"
END_MARKER = "<!-- STACK:END -->"
CHART_PATH = Path(".github/assets/top-stacks.svg")
TOP_N = 5
MAX_FILES_PER_KIND = 20

NPM_FRAMEWORKS: dict[str, str] = {
    "@angular/core": "Angular",
    "react": "React",
    "react-native": "React Native",
    "next": "Next.js",
    "vue": "Vue.js",
    "nuxt": "Nuxt.js",
    "svelte": "Svelte",
    "astro": "Astro",
    "@nestjs/core": "NestJS",
    "express": "Express",
    "fastify": "Fastify",
    "koa": "Koa",
    "hono": "Hono",
    "tailwindcss": "Tailwind CSS",
    "primeng": "PrimeNG",
    "bootstrap": "Bootstrap",
    "redux": "Redux",
    "@reduxjs/toolkit": "Redux",
    "@ngrx/store": "NgRx",
    "rxjs": "RxJS",
    "graphql": "GraphQL",
    "@apollo/server": "GraphQL",
    "@apollo/client": "GraphQL",
    "prisma": "Prisma",
    "@prisma/client": "Prisma",
    "vite": "Vite",
    "webpack": "Webpack",
    "jest": "Jest",
    "vitest": "Vitest",
    "cypress": "Cypress",
    "playwright": "Playwright",
    "@playwright/test": "Playwright",
    "electron": "Electron",
    "solid-js": "SolidJS",
    "@builder.io/qwik": "Qwik",
    "qwik": "Qwik",
    "@remix-run/react": "Remix",
    "remix": "Remix",
    "socket.io": "Socket.IO",
}

CSPROJ_PACKAGE_PREFIXES: list[tuple[str, str]] = [
    ("microsoft.entityframeworkcore", "Entity Framework Core"),
    ("microsoft.aspnetcore.signalr", "SignalR"),
    ("microsoft.aspnetcore.", "ASP.NET Core"),
    ("microsoft.azure.functions.", "Azure Functions"),
    ("microsoft.maui.", ".NET MAUI"),
    ("mediatr", "MediatR"),
    ("dapper", "Dapper"),
    ("xunit", "xUnit"),
    ("nunit", "NUnit"),
    ("mstest.", "MSTest"),
    ("hotchocolate.", "GraphQL"),
    ("fluentvalidation", "FluentValidation"),
    ("masstransit", "MassTransit"),
    ("grpc.", "gRPC"),
    ("serilog", "Serilog"),
]

BADGE_STYLES: dict[str, tuple[str, str, str]] = {
    "Angular": ("DD0031", "angular", "white"),
    "ASP.NET Core": ("512BD4", "dotnet", "white"),
    "Astro": ("BC52EE", "astro", "white"),
    "Azure Functions": ("0062AD", "azurefunctions", "white"),
    "Blazor": ("512BD4", "blazor", "white"),
    "Bootstrap": ("7952B3", "bootstrap", "white"),
    "C": ("A8B9CC", "c", "black"),
    "C#": ("512BD4", "csharp", "white"),
    "C++": ("00599C", "cplusplus", "white"),
    "CSS": ("1572B6", "css3", "white"),
    "Cypress": ("17202C", "cypress", "white"),
    "Dart": ("0175C2", "dart", "white"),
    "Docker": ("2496ED", "docker", "white"),
    "Entity Framework Core": ("512BD4", "dotnet", "white"),
    "Express": ("000000", "express", "white"),
    "Fastify": ("000000", "fastify", "white"),
    "Go": ("00ADD8", "go", "white"),
    "GraphQL": ("E10098", "graphql", "white"),
    "HTML": ("E34F26", "html5", "white"),
    "Java": ("ED8B00", "openjdk", "white"),
    "JavaScript": ("323330", "javascript", "F7DF1E"),
    "Jest": ("C21325", "jest", "white"),
    "Kotlin": ("7F52FF", "kotlin", "white"),
    "NestJS": ("E0234E", "nestjs", "white"),
    "Next.js": ("000000", "nextdotjs", "white"),
    "Node.js": ("339933", "nodedotjs", "white"),
    "Nuxt.js": ("00DC82", "nuxtdotjs", "white"),
    "PHP": ("777BB4", "php", "white"),
    "Playwright": ("2EAD33", "playwright", "white"),
    "PrimeNG": ("DD0031", "angular", "white"),
    "Prisma": ("2D3748", "prisma", "white"),
    "Python": ("3776AB", "python", "white"),
    "React": ("20232A", "react", "61DAFB"),
    "React Native": ("20232A", "react", "61DAFB"),
    "Redux": ("764ABC", "redux", "white"),
    "Ruby": ("CC342D", "ruby", "white"),
    "Rust": ("000000", "rust", "white"),
    "RxJS": ("B7178C", "reactivex", "white"),
    "SCSS": ("CC6699", "sass", "white"),
    "Shell": ("4EAA25", "gnubash", "white"),
    "Socket.IO": ("010101", "socketdotio", "white"),
    "SolidJS": ("2C4F7C", "solid", "white"),
    "SQL": ("4479A1", "mysql", "white"),
    "Svelte": ("FF3E00", "svelte", "white"),
    "Swift": ("F05138", "swift", "white"),
    "Tailwind CSS": ("38B2AC", "tailwind-css", "white"),
    "TSQL": ("CC2927", "microsoftsqlserver", "white"),
    "TypeScript": ("3178C6", "typescript", "white"),
    "Vite": ("646CFF", "vite", "white"),
    "Vitest": ("6E9F18", "vitest", "white"),
    "Vue.js": ("4FC08D", "vuedotjs", "white"),
    "Webpack": ("8DD6F9", "webpack", "black"),
    ".NET": ("512BD4", "dotnet", "white"),
    ".NET MAUI": ("512BD4", "dotnet", "white"),
}

IGNORED_DIRS = {
    "node_modules",
    ".git",
    "bin",
    "obj",
    "dist",
    "build",
    "out",
    "vendor",
    ".next",
    ".nuxt",
}


class GitHubClient:
    """Minimal GitHub REST API client using only Python stdlib."""

    def __init__(self, token: str) -> None:
        self.token = token

    def get_json(self, path: str) -> tuple[Any, int]:
        url = f"{API_BASE}{path}"
        req = urllib.request.Request(
            url,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {self.token}",
                "User-Agent": "auto-stack-updater",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8")), resp.status
        except urllib.error.HTTPError as exc:
            return None, exc.code
        except urllib.error.URLError:
            return None, 0


def list_owned_repos(
    client: GitHubClient, owner: str, include_private: bool
) -> list[dict[str, Any]]:
    repos: list[dict[str, Any]] = []
    endpoint = (
        "/user/repos?affiliation=owner&per_page=100"
        if include_private
        else f"/users/{urllib.parse.quote(owner)}/repos?type=owner&per_page=100"
    )
    page = 1
    while True:
        data, status = client.get_json(f"{endpoint}&page={page}")
        if status == 403 and include_private and page == 1:
            print(
                "Warning: STACK_TOKEN could not list /user/repos (HTTP 403); "
                "falling back to public repositories."
            )
            return list_owned_repos(client, owner, include_private=False)
        if status != 200 or not isinstance(data, list):
            if page == 1:
                raise RuntimeError(f"Failed to list repositories (HTTP {status}).")
            break
        if not data:
            break
        repos.extend(data)
        if len(data) < 100:
            break
        page += 1
    return repos


def is_ignored_path(path: str) -> bool:
    parts = path.lower().split("/")[:-1]
    return any(part in IGNORED_DIRS for part in parts)


def is_dockerfile(path: str) -> bool:
    name = path.rsplit("/", 1)[-1].lower()
    return (
        name == "dockerfile"
        or name.startswith("dockerfile.")
        or name.endswith(".dockerfile")
    )


def fetch_file_text(client: GitHubClient, full_name: str, file_path: str) -> str | None:
    encoded_path = urllib.parse.quote(file_path, safe="/")
    data, status = client.get_json(f"/repos/{full_name}/contents/{encoded_path}")
    if status != 200 or not isinstance(data, dict):
        return None
    content = data.get("content")
    if not isinstance(content, str):
        return None
    if data.get("encoding") == "base64":
        try:
            return base64.b64decode(content).decode("utf-8", errors="replace")
        except (ValueError, UnicodeDecodeError):
            return None
    return content


def detect_from_package_json(text: str) -> set[str]:
    found: set[str] = set()
    try:
        pkg = json.loads(text)
    except json.JSONDecodeError:
        return found
    if not isinstance(pkg, dict):
        return found

    deps: set[str] = set()
    for section in ("dependencies", "devDependencies", "peerDependencies"):
        mapping = pkg.get(section)
        if isinstance(mapping, dict):
            deps.update(mapping.keys())

    for pkg_name, label in NPM_FRAMEWORKS.items():
        if pkg_name in deps:
            found.add(label)
    return found


def detect_from_csproj(text: str) -> set[str]:
    found: set[str] = set()
    sdk_match = re.search(r'<Project[^>]*\bSdk="([^"]+)"', text, flags=re.IGNORECASE)
    if sdk_match:
        sdk = sdk_match.group(1).lower()
        found.add(".NET")
        if "microsoft.net.sdk.web" in sdk or "microsoft.net.sdk.razor" in sdk:
            found.add("ASP.NET Core")
        elif "blazorwebassembly" in sdk:
            found.add("Blazor")
    elif re.search(r"<TargetFrameworks?>", text, flags=re.IGNORECASE):
        found.add(".NET")

    for pkg_ref in re.findall(
        r'<PackageReference\b[^>]*\bInclude="([^"]+)"', text, flags=re.IGNORECASE
    ):
        ref_lower = pkg_ref.lower()
        for prefix, label in CSPROJ_PACKAGE_PREFIXES:
            if ref_lower.startswith(prefix):
                found.add(label)
                break
    return found


def scan_repo_stacks(client: GitHubClient, repo: dict[str, Any]) -> set[str]:
    stacks: set[str] = set()
    full_name = repo.get("full_name", "")
    default_branch = repo.get("default_branch") or "HEAD"

    # 1. Languages from GitHub API
    languages, status = client.get_json(f"/repos/{full_name}/languages")
    if status == 200 and isinstance(languages, dict):
        for lang in languages:
            if lang and lang.strip():
                stacks.add(lang.strip())

    # 2. Inspect repo file tree once for package.json, .csproj, and Dockerfiles
    branch_q = urllib.parse.quote(default_branch, safe="")
    tree_data, tree_status = client.get_json(
        f"/repos/{full_name}/git/trees/{branch_q}?recursive=1"
    )
    if tree_status != 200 or not isinstance(tree_data, dict):
        return stacks

    tree = tree_data.get("tree")
    if not isinstance(tree, list):
        return stacks

    package_json_paths: list[str] = []
    csproj_paths: list[str] = []
    has_docker = False

    for entry in tree:
        if not isinstance(entry, dict) or entry.get("type") != "blob":
            continue
        path = entry.get("path")
        if not isinstance(path, str) or is_ignored_path(path):
            continue
        basename = path.rsplit("/", 1)[-1].lower()
        if basename == "package.json":
            package_json_paths.append(path)
        elif basename.endswith(".csproj"):
            csproj_paths.append(path)
        elif is_dockerfile(path):
            has_docker = True

    if has_docker:
        stacks.add("Docker")

    for path in package_json_paths[:MAX_FILES_PER_KIND]:
        content = fetch_file_text(client, full_name, path)
        if content:
            stacks.update(detect_from_package_json(content))

    for path in csproj_paths[:MAX_FILES_PER_KIND]:
        content = fetch_file_text(client, full_name, path)
        if content:
            stacks.update(detect_from_csproj(content))

    return stacks


def render_chart_svg(top_items: list[tuple[str, int]], total_repos: int) -> str:
    """Render a clean horizontal bar chart SVG for the top tech stacks."""
    width = 680
    pad_x = 28
    pad_top = 24
    header_h = 44
    row_h = 42
    pad_bottom = 22
    height = pad_top + header_h + len(top_items) * row_h + pad_bottom

    label_x = pad_x
    bar_x = 200
    value_w = 112
    bar_w = width - bar_x - pad_x - value_w
    bar_h = 14
    max_count = max(count for _, count in top_items) or 1

    rows: list[str] = []
    for idx, (name, count) in enumerate(top_items):
        y = pad_top + header_h + idx * row_h
        color, _, _ = BADGE_STYLES.get(name, ("A78BFA", "", "white"))
        bar_color = f"#{color}"
        if color.upper() in {"000000", "010101", "17202C", "20232A", "2D3748", "323330"}:
            bar_color = "#A78BFA"

        fill_w = max(8, round((count / max_count) * bar_w))
        pct = round((count / total_repos) * 100) if total_repos > 0 else 0
        repo_word = "repo" if count == 1 else "repos"
        safe_name = escape(name)

        rows.append(
            f"""  <g>
    <text x="{label_x}" y="{y + 12}" fill="#E6EDF3" font-size="13.5" font-weight="600" font-family="'Segoe UI', Ubuntu, -apple-system, BlinkMacSystemFont, sans-serif">{safe_name}</text>
    <rect x="{bar_x}" y="{y + 1}" width="{bar_w}" height="{bar_h}" rx="7" fill="#21262D" />
    <rect x="{bar_x}" y="{y + 1}" width="{fill_w}" height="{bar_h}" rx="7" fill="{bar_color}" />
    <text x="{width - pad_x}" y="{y + 12}" text-anchor="end" fill="#8B949E" font-size="12.5" font-weight="500" font-family="'Segoe UI', Ubuntu, -apple-system, BlinkMacSystemFont, sans-serif">{count} {repo_word} ({pct}%)</text>
  </g>"""
        )

    rows_svg = "\n".join(rows)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="Top 5 Tech Stacks">
  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="12" fill="#0D1117" stroke="#30363D" />
  <text x="{pad_x}" y="{pad_top + 16}" fill="#E6EDF3" font-size="16" font-weight="700" font-family="'Segoe UI', Ubuntu, -apple-system, BlinkMacSystemFont, sans-serif">Top {len(top_items)} Tech Stacks</text>
  <text x="{width - pad_x}" y="{pad_top + 16}" text-anchor="end" fill="#8B949E" font-size="12" font-family="'Segoe UI', Ubuntu, -apple-system, BlinkMacSystemFont, sans-serif">{total_repos} {"repo" if total_repos == 1 else "repos"} scanned</text>
  <line x1="{pad_x}" y1="{pad_top + 30}" x2="{width - pad_x}" y2="{pad_top + 30}" stroke="#21262D" stroke-width="1" />
{rows_svg}
</svg>
"""


def write_chart(chart_path: Path, top_items: list[tuple[str, int]], total_repos: int) -> bool:
    svg = render_chart_svg(top_items, total_repos)
    if chart_path.exists() and chart_path.read_text(encoding="utf-8") == svg:
        return False
    chart_path.parent.mkdir(parents=True, exist_ok=True)
    chart_path.write_text(svg, encoding="utf-8")
    return True


def render_stack_block(chart_path: Path) -> str:
    rel_src = chart_path.as_posix()
    return f'<img src="{rel_src}" alt="Top 5 Tech Stacks" />'


def update_readme(readme_path: Path, chart_path: Path) -> bool:
    raw = readme_path.read_bytes()
    newline = "\r\n" if b"\r\n" in raw else "\n"
    content = raw.decode("utf-8")

    start_idx = content.find(START_MARKER)
    end_idx = content.find(END_MARKER)
    if start_idx == -1 or end_idx == -1 or end_idx < start_idx:
        raise RuntimeError(
            f"Could not find valid {START_MARKER} ... {END_MARKER} markers in {readme_path}."
        )

    before = content[: start_idx + len(START_MARKER)]
    after = content[end_idx:]
    block = render_stack_block(chart_path)
    updated = f"{before}{newline}{block}{newline}{after}"

    if updated == content:
        return False

    readme_path.write_bytes(updated.encode("utf-8"))
    return True


def main() -> int:
    stack_token = os.environ.get("STACK_TOKEN", "").strip()
    github_token = os.environ.get("GITHUB_TOKEN", "").strip()
    token = stack_token or github_token
    if not token:
        print("Error: Neither STACK_TOKEN nor GITHUB_TOKEN is set.", file=sys.stderr)
        return 1

    include_private = bool(stack_token)
    profile_repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if "/" not in profile_repo:
        print("Error: GITHUB_REPOSITORY must be set as owner/repo.", file=sys.stderr)
        return 1
    owner = profile_repo.split("/", 1)[0]
    readme_path = Path(os.environ.get("README_PATH", "README.md"))

    mode = "public and private" if include_private else "public"
    print(f"Scanning {mode} repositories for {owner} (profile repo excluded).")

    client = GitHubClient(token)
    repos = list_owned_repos(client, owner, include_private=include_private)

    counter: Counter[str] = Counter()
    scanned = 0
    skipped = 0

    for repo in repos:
        if not isinstance(repo, dict):
            continue
        repo_owner = (repo.get("owner") or {}).get("login", "")
        full_name = repo.get("full_name", "")
        if (
            repo.get("fork")
            or repo.get("archived")
            or repo_owner.lower() != owner.lower()
            or full_name.lower() == profile_repo.lower()
        ):
            skipped += 1
            continue

        scanned += 1
        stacks = scan_repo_stacks(client, repo)
        counter.update(stacks)

    print(f"Scanned {scanned} repositories (skipped {skipped}).")

    if not counter:
        print("No tech stacks detected; leaving README.md unchanged.")
        return 0

    ranked = sorted(counter.items(), key=lambda item: (-item[1], item[0].lower()))
    top_items = ranked[:TOP_N]
    print("Top stacks:", ", ".join(f"{name} ({count})" for name, count in top_items))

    chart_path = Path(os.environ.get("CHART_PATH", str(CHART_PATH)))
    chart_changed = write_chart(chart_path, top_items, scanned)
    readme_changed = update_readme(readme_path, chart_path)
    if chart_changed or readme_changed:
        print("Updated top stacks chart and/or README.md.")
    else:
        print("Chart and README.md already up to date.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

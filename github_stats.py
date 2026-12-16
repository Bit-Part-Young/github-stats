#!/usr/bin/python3

import asyncio
import io
import json
import os
import tarfile
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple, Any, cast

import aiohttp
import requests


EXT_TO_LANG: Dict[str, str] = {
    ".py": "Python",
    ".ipynb": "Jupyter Notebook",
    ".sh": "Shell",
    ".bash": "Shell",
    ".zsh": "Shell",
    ".tex": "TeX",
    ".sty": "TeX",
    ".cls": "TeX",
    ".bib": "TeX",
    ".md": "Markdown",
    ".markdown": "Markdown",
    ".typ": "Typst",
}

LANG_COLORS: Dict[str, str] = {
    "Python": "#3572A5",
    "Jupyter Notebook": "#DA5B0B",
    "Shell": "#89e051",
    "TeX": "#3D6117",
    "Markdown": "#083fa1",
    "Typst": "#239dad",
}


###############################################################################
# Main Classes
###############################################################################


class Queries(object):
    """
    Class with functions to query the GitHub GraphQL (v4) API and the REST (v3)
    API. Also includes functions to dynamically generate GraphQL queries.
    """

    def __init__(
        self,
        username: str,
        access_token: str,
        session: aiohttp.ClientSession,
        max_connections: int = 10,
    ):
        self.username = username
        self.access_token = access_token
        self.session = session
        self.semaphore = asyncio.Semaphore(max_connections)

    async def query(self, generated_query: str) -> Dict:
        """
        Make a request to the GraphQL API using the authentication token from
        the environment
        :param generated_query: string query to be sent to the API
        :return: decoded GraphQL JSON output
        """
        headers = {
            "Authorization": f"Bearer {self.access_token}",
        }
        try:
            async with self.semaphore:
                r_async = await self.session.post(
                    "https://api.github.com/graphql",
                    headers=headers,
                    json={"query": generated_query},
                )
            result = await r_async.json()
            if result is not None:
                return result
        except:
            print("aiohttp failed for GraphQL query")
            # Fall back on non-async requests
            async with self.semaphore:
                r_requests = requests.post(
                    "https://api.github.com/graphql",
                    headers=headers,
                    json={"query": generated_query},
                )
                result = r_requests.json()
                if result is not None:
                    return result
        return dict()

    async def query_rest(self, path: str, params: Optional[Dict] = None) -> Any:
        """
        Make a request to the REST API
        :param path: API path to query
        :param params: Query parameters to be passed to the API
        :return: deserialized REST JSON output
        """
        headers = {
            "Authorization": f"token {self.access_token}",
        }
        if params is None:
            params = dict()
        if path.startswith("/"):
            path = path[1:]

        for _ in range(30):
            try:
                async with self.semaphore:
                    async with self.session.get(
                        f"https://api.github.com/{path}",
                        headers=headers,
                        params=tuple(params.items()),
                    ) as r_async:
                        if r_async.status == 202:
                            print("A path returned 202. Retrying...")
                            await asyncio.sleep(2)
                            continue
                        if r_async.status == 204 or r_async.status >= 400:
                            return dict()
                        result = await r_async.json()
                        if result is not None:
                            return result
                        return dict()
            except Exception:
                print("aiohttp failed for rest query")
                # Fall back on non-async requests
                async with self.semaphore:
                    r_requests = requests.get(
                        f"https://api.github.com/{path}",
                        headers=headers,
                        params=tuple(params.items()),
                    )
                if r_requests.status_code == 202:
                    print("A path returned 202. Retrying...")
                    await asyncio.sleep(2)
                    continue
                if r_requests.status_code == 200:
                    return r_requests.json()
                return dict()
        print("There were too many 202s. Data for this repository will be incomplete.")
        return dict()

    @staticmethod
    def repos_overview(
        contrib_cursor: Optional[str] = None, owned_cursor: Optional[str] = None
    ) -> str:
        """
        :return: GraphQL query with overview of user repositories
        """
        return f"""{{
  viewer {{
    login,
    name,
    repositories(
        first: 100,
        orderBy: {{
            field: UPDATED_AT,
            direction: DESC
        }},
        isFork: false,
        after: {"null" if owned_cursor is None else '"'+ owned_cursor +'"'}
    ) {{
      pageInfo {{
        hasNextPage
        endCursor
      }}
      nodes {{
        nameWithOwner
        pushedAt
        defaultBranchRef {{
          name
        }}
        stargazers {{
          totalCount
        }}
        forkCount
        languages(first: 10, orderBy: {{field: SIZE, direction: DESC}}) {{
          edges {{
            size
            node {{
              name
              color
            }}
          }}
        }}
      }}
    }}
    repositoriesContributedTo(
        first: 100,
        includeUserRepositories: false,
        orderBy: {{
            field: UPDATED_AT,
            direction: DESC
        }},
        contributionTypes: [
            COMMIT,
            PULL_REQUEST,
            REPOSITORY,
            PULL_REQUEST_REVIEW
        ]
        after: {"null" if contrib_cursor is None else '"'+ contrib_cursor +'"'}
    ) {{
      pageInfo {{
        hasNextPage
        endCursor
      }}
      nodes {{
        nameWithOwner
        pushedAt
        defaultBranchRef {{
          name
        }}
        stargazers {{
          totalCount
        }}
        forkCount
        languages(first: 10, orderBy: {{field: SIZE, direction: DESC}}) {{
          edges {{
            size
            node {{
              name
              color
            }}
          }}
        }}
      }}
    }}
  }}
}}
"""

    @staticmethod
    def repo_pin_info(owner: str, name: str) -> str:
        """
        :return: GraphQL query to get metadata for a pinned repository card
        """
        return f"""
query {{
  repository(owner: "{owner}", name: "{name}") {{
    name
    description
    stargazerCount
    forkCount
    primaryLanguage {{
      name
      color
    }}
  }}
}}
"""

    @staticmethod
    def contrib_years() -> str:
        """
        :return: GraphQL query to get all years the user has been a contributor
        """
        return """
query {
  viewer {
    contributionsCollection {
      contributionYears
    }
  }
}
"""

    @staticmethod
    def contribs_by_year(year: str) -> str:
        """
        :param year: year to query for
        :return: portion of a GraphQL query with desired info for a given year
        """
        return f"""
    year{year}: contributionsCollection(
        from: "{year}-01-01T00:00:00Z",
        to: "{int(year) + 1}-01-01T00:00:00Z"
    ) {{
      contributionCalendar {{
        totalContributions
      }}
    }}
"""

    @classmethod
    def all_contribs(cls, years: List[str]) -> str:
        """
        :param years: list of years to get contributions for
        :return: query to retrieve contribution information for all user years
        """
        by_years = "\n".join(map(cls.contribs_by_year, years))
        return f"""
query {{
  viewer {{
    {by_years}
  }}
}}
"""


class Stats(object):
    """
    Retrieve and store statistics about GitHub usage.
    """

    def __init__(
        self,
        username: str,
        access_token: str,
        session: aiohttp.ClientSession,
        exclude_repos: Optional[Set] = None,
        exclude_langs: Optional[Set] = None,
        include_langs: Optional[Set] = None,
        min_pushed_at: Optional[str] = None,
        ignore_forked_repos: bool = False,
    ):
        self.username = username
        self._ignore_forked_repos = ignore_forked_repos
        self._exclude_repos = set() if exclude_repos is None else exclude_repos
        self._exclude_langs = set() if exclude_langs is None else exclude_langs
        self._include_langs = set() if include_langs is None else include_langs
        self._min_pushed_at: Optional[str] = None
        if min_pushed_at:
            cleaned = min_pushed_at.strip()
            if len(cleaned) == 10:
                cleaned = f"{cleaned}T00:00:00Z"
            self._min_pushed_at = cleaned
        self.queries = Queries(username, access_token, session)
        self._stats_lock = asyncio.Lock()

        self._name: Optional[str] = None
        self._stargazers: Optional[int] = None
        self._forks: Optional[int] = None
        self._total_contributions: Optional[int] = None
        self._languages: Optional[Dict[str, Any]] = None
        self._languages_by_files: Optional[Dict[str, Any]] = None
        self._languages_by_loc: Optional[Dict[str, Any]] = None
        self._repos: Optional[Set[str]] = None
        self._repo_branches: Dict[str, str] = {}
        self._lines_changed: Optional[Tuple[int, int]] = None
        self._views: Optional[int] = None

    async def to_str(self) -> str:
        """
        :return: summary of all available statistics
        """
        languages = await self.languages_proportional
        formatted_languages = "\n  - ".join(
            [f"{k}: {v:0.4f}%" for k, v in languages.items()]
        )
        lines_changed = await self.lines_changed
        return f"""Name: {await self.name}
Stargazers: {await self.stargazers:,}
Forks: {await self.forks:,}
All-time contributions: {await self.total_contributions:,}
Repositories with contributions: {len(await self.repos)}
Lines of code added: {lines_changed[0]:,}
Lines of code deleted: {lines_changed[1]:,}
Lines of code changed: {lines_changed[0] + lines_changed[1]:,}
Project page views: {await self.views:,}
Languages:
  - {formatted_languages}"""

    async def get_stats(self) -> None:
        """
        Get lots of summary statistics using one big query. Sets many attributes
        """
        async with self._stats_lock:
            if self._repos is not None:
                return
            stargazers = 0
            forks = 0
            languages: Dict[str, Any] = dict()
            repos_set: Set[str] = set()
            repo_branches: Dict[str, str] = dict()
            user_name: Optional[str] = None

            exclude_langs_lower = {x.lower() for x in self._exclude_langs}
            include_langs_lower = {x.lower() for x in self._include_langs}

            next_owned = None
            next_contrib = None
            while True:
                raw_results = await self.queries.query(
                    Queries.repos_overview(
                        owned_cursor=next_owned, contrib_cursor=next_contrib
                    )
                )
                raw_results = raw_results if raw_results is not None else {}

                user_name = (
                    raw_results.get("data", {}).get("viewer", {}).get("name", None)
                )
                if user_name is None:
                    user_name = (
                        raw_results.get("data", {})
                        .get("viewer", {})
                        .get("login", "No Name")
                    )

                contrib_repos = (
                    raw_results.get("data", {})
                    .get("viewer", {})
                    .get("repositoriesContributedTo", {})
                )
                owned_repos = (
                    raw_results.get("data", {}).get("viewer", {}).get("repositories", {})
                )

                repos = owned_repos.get("nodes", [])
                if not self._ignore_forked_repos:
                    repos += contrib_repos.get("nodes", [])

                for repo in repos:
                    if repo is None:
                        continue
                    name = repo.get("nameWithOwner")
                    if name in repos_set or name in self._exclude_repos:
                        continue
                    if self._min_pushed_at is not None:
                        pushed_at = repo.get("pushedAt")
                        if not pushed_at or pushed_at < self._min_pushed_at:
                            continue
                    repos_set.add(name)
                    default_branch = (repo.get("defaultBranchRef") or {}).get("name")
                    if default_branch:
                        repo_branches[name] = default_branch
                    stargazers += repo.get("stargazers").get("totalCount", 0)
                    forks += repo.get("forkCount", 0)

                    for lang in repo.get("languages", {}).get("edges", []):
                        lang_name = lang.get("node", {}).get("name", "Other")
                        if lang_name.lower() in exclude_langs_lower:
                            continue
                        if (
                            include_langs_lower
                            and lang_name.lower() not in include_langs_lower
                        ):
                            continue
                        if lang_name in languages:
                            languages[lang_name]["size"] += lang.get("size", 0)
                            languages[lang_name]["occurrences"] += 1
                        else:
                            languages[lang_name] = {
                                "size": lang.get("size", 0),
                                "occurrences": 1,
                                "color": lang.get("node", {}).get("color"),
                            }

                if owned_repos.get("pageInfo", {}).get(
                    "hasNextPage", False
                ) or contrib_repos.get("pageInfo", {}).get("hasNextPage", False):
                    next_owned = owned_repos.get("pageInfo", {}).get(
                        "endCursor", next_owned
                    )
                    next_contrib = contrib_repos.get("pageInfo", {}).get(
                        "endCursor", next_contrib
                    )
                else:
                    break

            langs_total = sum([v.get("size", 0) for v in languages.values()])
            if langs_total > 0:
                for k, v in languages.items():
                    v["prop"] = 100 * (v.get("size", 0) / langs_total)

            self._name = user_name
            self._stargazers = stargazers
            self._forks = forks
            self._languages = languages
            self._repo_branches = repo_branches
            self._repos = repos_set

    async def get_repo_pin_info(self, repo_full_name: str) -> Optional[Dict[str, Any]]:
        """
        Fetch repository metadata for generating a static pin card
        """
        if "/" in repo_full_name:
            owner, name = repo_full_name.split("/", 1)
        else:
            owner, name = self.username, repo_full_name
        raw = await self.queries.query(Queries.repo_pin_info(owner, name))
        repo = (raw or {}).get("data", {}).get("repository")
        if not repo:
            return None
        primary_lang = repo.get("primaryLanguage") or {}
        return {
            "name": repo.get("name", name),
            "description": repo.get("description") or "No description provided.",
            "stars": repo.get("stargazerCount", 0),
            "forks": repo.get("forkCount", 0),
            "lang_name": primary_lang.get("name"),
            "lang_color": primary_lang.get("color") or "#8b949e",
        }

    @property
    async def name(self) -> str:
        """
        :return: GitHub user's name (e.g., Jacob Strieb)
        """
        if self._name is not None:
            return self._name
        await self.get_stats()
        assert self._name is not None
        return self._name

    @property
    async def stargazers(self) -> int:
        """
        :return: total number of stargazers on user's repos
        """
        if self._stargazers is not None:
            return self._stargazers
        await self.get_stats()
        assert self._stargazers is not None
        return self._stargazers

    @property
    async def forks(self) -> int:
        """
        :return: total number of forks on user's repos
        """
        if self._forks is not None:
            return self._forks
        await self.get_stats()
        assert self._forks is not None
        return self._forks

    @property
    async def languages(self) -> Dict:
        """
        :return: summary of languages used by the user
        """
        if self._languages is not None:
            return self._languages
        await self.get_stats()
        assert self._languages is not None
        return self._languages

    @property
    async def languages_proportional(self) -> Dict:
        """
        :return: summary of languages used by the user, with proportional usage
        """
        if self._languages is None:
            await self.get_stats()
            assert self._languages is not None

        return {k: v.get("prop", 0) for (k, v) in self._languages.items()}

    def _lang_allowed(self, lang_name: str) -> bool:
        exclude_langs_lower = {x.lower() for x in self._exclude_langs}
        include_langs_lower = {x.lower() for x in self._include_langs}
        lower = lang_name.lower()
        if lower in exclude_langs_lower:
            return False
        if include_langs_lower and lower not in include_langs_lower:
            return False
        return True

    def _finalize_lang_stats(self, counts: Dict[str, int]) -> Dict[str, Any]:
        total = sum(counts.values())
        result: Dict[str, Any] = {}
        for lang, count in counts.items():
            if count <= 0:
                continue
            color = LANG_COLORS.get(lang)
            if color is None and self._languages and lang in self._languages:
                color = self._languages[lang].get("color")
            result[lang] = {
                "size": count,
                "prop": (100 * count / total) if total > 0 else 0.0,
                "color": color or "#000000",
            }
        return result

    @property
    async def languages_by_files(self) -> Dict[str, Any]:
        """
        :return: summary of languages used by file count via Git Trees API
        """
        if self._languages_by_files is not None:
            return self._languages_by_files

        repos = await self.repos

        async def fetch_tree(repo: str) -> Any:
            branch = self._repo_branches.get(repo, "HEAD")
            return await self.queries.query_rest(
                f"/repos/{repo}/git/trees/{branch}", params={"recursive": "1"}
            )

        trees = await asyncio.gather(*(fetch_tree(repo) for repo in repos))
        counts: Dict[str, int] = {}
        for tree_resp in trees:
            if not isinstance(tree_resp, dict):
                continue
            for entry in tree_resp.get("tree", []):
                if entry.get("type") != "blob":
                    continue
                ext = Path(entry.get("path", "")).suffix.lower()
                lang = EXT_TO_LANG.get(ext)
                if lang and self._lang_allowed(lang):
                    counts[lang] = counts.get(lang, 0) + 1

        self._languages_by_files = self._finalize_lang_stats(counts)
        return self._languages_by_files

    @staticmethod
    def _count_bytes_loc(raw: bytes, lang: str) -> int:
        try:
            text = raw.decode("utf-8", errors="ignore")
            if lang == "Jupyter Notebook":
                nb = json.loads(text)
                loc = 0
                for cell in nb.get("cells", []):
                    if cell.get("cell_type") != "code":
                        continue
                    source = cell.get("source", [])
                    if isinstance(source, str):
                        source = source.splitlines()
                    loc += sum(1 for line in source if line.strip())
                return loc
            return sum(1 for line in text.splitlines() if line.strip())
        except Exception:
            return 0

    @property
    async def languages_by_loc(self) -> Dict[str, Any]:
        """
        :return: summary of languages used by non-empty lines of code via repo tarballs
        """
        if self._languages_by_loc is not None:
            return self._languages_by_loc

        repos = await self.repos
        counts: Dict[str, int] = {}
        headers = {"Authorization": f"token {self.queries.access_token}"}

        async def fetch_and_count(repo: str) -> Dict[str, int]:
            repo_counts: Dict[str, int] = {}
            branch = self._repo_branches.get(repo, "")
            url = f"https://api.github.com/repos/{repo}/tarball/{branch}".rstrip("/")
            try:
                async with self.queries.semaphore:
                    async with self.queries.session.get(
                        url,
                        headers=headers,
                        timeout=aiohttp.ClientTimeout(total=60),
                    ) as resp:
                        if resp.status != 200:
                            print(f"Skipping LOC tarball for {repo}: HTTP {resp.status}")
                            return repo_counts
                        data = await resp.read()
            except Exception as exc:
                print(f"Failed LOC tarball for {repo}: {type(exc).__name__}")
                return repo_counts

            try:
                with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
                    for member in tar.getmembers():
                        if not member.isfile() or member.size > 20 * 1024 * 1024:
                            continue
                        ext = Path(member.name).suffix.lower()
                        lang = EXT_TO_LANG.get(ext)
                        if not lang or not self._lang_allowed(lang):
                            continue
                        extracted = tar.extractfile(member)
                        if extracted is None:
                            continue
                        loc = self._count_bytes_loc(extracted.read(), lang)
                        if loc > 0:
                            repo_counts[lang] = repo_counts.get(lang, 0) + loc
            except Exception as exc:
                print(f"Failed parsing tarball for {repo}: {type(exc).__name__}")
            return repo_counts

        per_repo = await asyncio.gather(*(fetch_and_count(repo) for repo in repos))
        for repo_counts in per_repo:
            for lang, loc in repo_counts.items():
                counts[lang] = counts.get(lang, 0) + loc

        self._languages_by_loc = self._finalize_lang_stats(counts)
        return self._languages_by_loc

    @property
    async def repos(self) -> Set[str]:
        """
        :return: list of names of user's repos
        """
        if self._repos is not None:
            return self._repos
        await self.get_stats()
        assert self._repos is not None
        return self._repos

    @property
    async def total_contributions(self) -> int:
        """
        :return: count of user's total contributions as defined by GitHub
        """
        if self._total_contributions is not None:
            return self._total_contributions

        self._total_contributions = 0
        years = (
            (await self.queries.query(Queries.contrib_years()))
            .get("data", {})
            .get("viewer", {})
            .get("contributionsCollection", {})
            .get("contributionYears", [])
        )
        by_year = (
            (await self.queries.query(Queries.all_contribs(years)))
            .get("data", {})
            .get("viewer", {})
            .values()
        )
        for year in by_year:
            self._total_contributions += year.get("contributionCalendar", {}).get(
                "totalContributions", 0
            )
        return cast(int, self._total_contributions)

    @property
    async def lines_changed(self) -> Tuple[int, int]:
        """
        :return: count of total lines added, removed, or modified by the user
        """
        if self._lines_changed is not None:
            return self._lines_changed
        additions = 0
        deletions = 0
        repos = await self.repos
        responses = await asyncio.gather(
            *(
                self.queries.query_rest(f"/repos/{repo}/stats/contributors")
                for repo in repos
            )
        )
        for r in responses:
            if not isinstance(r, list):
                continue
            for author_obj in r:
                # Handle malformed response from the API by skipping this repo
                if not isinstance(author_obj, dict) or not isinstance(
                    author_obj.get("author", {}), dict
                ):
                    continue
                author = author_obj.get("author", {}).get("login", "")
                if author != self.username:
                    continue

                for week in author_obj.get("weeks", []):
                    additions += week.get("a", 0)
                    deletions += week.get("d", 0)

        self._lines_changed = (additions, deletions)
        return self._lines_changed

    @property
    async def views(self) -> int:
        """
        Note: only returns views for the last 14 days (as-per GitHub API)
        :return: total number of page views the user's projects have received
        """
        if self._views is not None:
            return self._views

        total = 0
        repos = await self.repos
        responses = await asyncio.gather(
            *(self.queries.query_rest(f"/repos/{repo}/traffic/views") for repo in repos)
        )
        for r in responses:
            if not isinstance(r, dict):
                continue
            for view in r.get("views", []):
                total += view.get("count", 0)

        self._views = total
        return total


###############################################################################
# Main Function
###############################################################################


async def main() -> None:
    """
    Used mostly for testing; this module is not usually run standalone
    """
    access_token = os.getenv("ACCESS_TOKEN")
    user = os.getenv("GITHUB_ACTOR")
    if access_token is None or user is None:
        raise RuntimeError(
            "ACCESS_TOKEN and GITHUB_ACTOR environment variables cannot be None!"
        )
    async with aiohttp.ClientSession() as session:
        s = Stats(user, access_token, session)
        print(await s.to_str())


if __name__ == "__main__":
    asyncio.run(main())

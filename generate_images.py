#!/usr/bin/python3

import asyncio
import html
import os
import re

import aiohttp

from github_stats import Stats


################################################################################
# Helper Functions
################################################################################


def generate_output_folder() -> None:
    """
    Create the output folder if it does not already exist
    """
    if not os.path.isdir("generated"):
        os.mkdir("generated")


################################################################################
# Individual Image Generation Functions
################################################################################


async def generate_overview(s: Stats, filter_note: str = "") -> None:
    """
    Generate an SVG badge with summary statistics
    :param s: Represents user's GitHub statistics
    :param filter_note: Optional date filter label shown in header
    """
    with open("templates/overview.svg", "r") as f:
        output = f.read()

    output = re.sub("{{ name }}", await s.name, output)
    output = re.sub("{{ filter_note }}", filter_note, output)
    output = re.sub("{{ stars }}", f"{await s.stargazers:,}", output)
    output = re.sub("{{ forks }}", f"{await s.forks:,}", output)
    output = re.sub("{{ contributions }}", f"{await s.total_contributions:,}", output)
    changed = (await s.lines_changed)[0] + (await s.lines_changed)[1]
    output = re.sub("{{ lines_changed }}", f"{changed:,}", output)
    output = re.sub("{{ views }}", f"{await s.views:,}", output)
    output = re.sub("{{ repos }}", f"{len(await s.repos):,}", output)

    generate_output_folder()
    with open("generated/overview.svg", "w") as f:
        f.write(output)


def render_languages_svg(
    lang_stats: dict, title: str, output_path: str, filter_note: str = ""
) -> None:
    """
    Render a languages SVG badge from precomputed language stats
    """
    with open("templates/languages.svg", "r") as f:
        output = f.read()

    progress = ""
    lang_list = ""
    sorted_languages = sorted(
        lang_stats.items(), reverse=True, key=lambda t: t[1].get("size", 0)
    )
    delay_between = 150
    for i, (lang, data) in enumerate(sorted_languages):
        color = data.get("color")
        color = color if color is not None else "#000000"
        progress += (
            f'<span style="background-color: {color};'
            f'width: {data.get("prop", 0):0.3f}%;" '
            f'class="progress-item"></span>'
        )
        lang_list += f"""
<li style="animation-delay: {i * delay_between}ms;">
<svg xmlns="http://www.w3.org/2000/svg" class="octicon" style="fill:{color};"
viewBox="0 0 16 16" version="1.1" width="16" height="16"><path
fill-rule="evenodd" d="M8 4a4 4 0 100 8 4 4 0 000-8z"></path></svg>
<span class="lang">{lang}</span>
<span class="percent">{data.get("prop", 0):0.2f}%</span>
</li>

"""

    output = re.sub(r"{{ title }}", title, output)
    output = re.sub(r"{{ filter_note }}", filter_note, output)
    output = re.sub(r"{{ progress }}", progress, output)
    output = re.sub(r"{{ lang_list }}", lang_list, output)

    generate_output_folder()
    with open(output_path, "w") as f:
        f.write(output)


async def generate_languages_by_files(s: Stats, filter_note: str = "") -> None:
    """
    Generate an SVG badge with languages sorted by file count
    """
    render_languages_svg(
        await s.languages_by_files,
        "Languages (By File Count)",
        "generated/languages.svg",
        filter_note=filter_note,
    )


async def generate_languages_by_loc(s: Stats, filter_note: str = "") -> None:
    """
    Generate an SVG badge with languages sorted by lines of code
    """
    render_languages_svg(
        await s.languages_by_loc,
        "Languages (By Lines of Code)",
        "generated/languages_loc.svg",
        filter_note=filter_note,
    )


################################################################################
# Main Function
################################################################################


async def generate_repo_pins(s: Stats, pinned_repos: list[str]) -> None:
    """
    Generate static SVG pin cards for specified repositories
    """
    if not pinned_repos:
        return
    with open("templates/repo_pin.svg", "r") as f:
        template = f.read()

    infos = await asyncio.gather(*(s.get_repo_pin_info(r) for r in pinned_repos))
    generate_output_folder()
    for info in infos:
        if not info:
            continue
        lang_badge = ""
        if info.get("lang_name"):
            color = html.escape(info.get("lang_color") or "#8b949e")
            lname = html.escape(info["lang_name"])
            lang_badge = (
                '<span class="meta-item">'
                f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" width="12" height="12" style="fill:{color};">'
                '<path fill-rule="evenodd" d="M8 4a4 4 0 100 8 4 4 0 000-8z"></path></svg>'
                f"<span>{lname}</span></span>"
            )
        output = template
        output = output.replace("{{ repo_name }}", html.escape(info["name"]))
        output = output.replace("{{ description }}", html.escape(info["description"]))
        output = output.replace("{{ lang_badge }}", lang_badge)
        output = output.replace("{{ stars }}", f"{info['stars']:,}")
        output = output.replace("{{ forks }}", f"{info['forks']:,}")
        with open(f"generated/pin_{info['name']}.svg", "w") as f:
            f.write(output)


async def main() -> None:
    """
    Generate all badges
    """
    access_token = os.getenv("ACCESS_TOKEN")
    if not access_token:
        # access_token = os.getenv("GITHUB_TOKEN")
        raise Exception("A personal access token is required to proceed!")
    user = os.getenv("GITHUB_ACTOR")
    if user is None:
        raise RuntimeError("Environment variable GITHUB_ACTOR must be set.")
    exclude_repos = os.getenv("EXCLUDED")
    excluded_repos = (
        {x.strip() for x in exclude_repos.split(",")} if exclude_repos else None
    )
    exclude_langs = os.getenv("EXCLUDED_LANGS")
    excluded_langs = (
        {x.strip() for x in exclude_langs.split(",") if x.strip()}
        if exclude_langs
        else None
    )
    include_langs = os.getenv("INCLUDED_LANGS")
    included_langs = (
        {x.strip() for x in include_langs.split(",") if x.strip()}
        if include_langs
        else None
    )
    min_pushed_at = os.getenv("MIN_PUSHED_AT")
    raw_pinned_repos = os.getenv("PINNED_REPOS")
    pinned_repos = (
        [x.strip() for x in raw_pinned_repos.split(",") if x.strip()]
        if raw_pinned_repos
        else []
    )
    # Convert a truthy value to a Boolean
    raw_ignore_forked_repos = os.getenv("EXCLUDE_FORKED_REPOS")
    ignore_forked_repos = (
        not not raw_ignore_forked_repos
        and raw_ignore_forked_repos.strip().lower() != "false"
    )
    filter_note = (
        f"Since {min_pushed_at.strip()[:10]}"
        if min_pushed_at and min_pushed_at.strip()
        else ""
    )
    async with aiohttp.ClientSession() as session:
        s = Stats(
            user,
            access_token,
            session,
            exclude_repos=excluded_repos,
            exclude_langs=excluded_langs,
            include_langs=included_langs,
            min_pushed_at=min_pushed_at,
            ignore_forked_repos=ignore_forked_repos,
        )
        await s.get_stats()
        await asyncio.gather(
            generate_languages_by_files(s, filter_note=filter_note),
            generate_languages_by_loc(s, filter_note=filter_note),
            generate_overview(s, filter_note=filter_note),
            generate_repo_pins(s, pinned_repos),
        )


if __name__ == "__main__":
    asyncio.run(main())

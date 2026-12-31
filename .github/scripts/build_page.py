"""Build the page people see at the address the scripts are published to."""

import re
import shutil
from html import escape
from pathlib import Path, PurePosixPath
from string import Template
from urllib.parse import quote, unquote

from build_error import BuildError

SITE_DIR = Path(__file__).resolve().parents[1] / "site"
PAGE_NAME = "index.html"
SITE_FILES = ("page.css", "page.js")
# The icon of the page itself, too.
BROWSER_ICON = PurePosixPath("AuroraRepo", "icon.png")
ICONS_DIR = "icons"
REPOSITORY = "https://github.com/XboxUnity/AuroraScripts"
BRANCH = "master"

UTILITY_DIR = "UtilityScripts"
# In the order of the page: the folder, its heading, and what they do.
KINDS = (
    (UTILITY_DIR, "Utility scripts", "Tools you start yourself, under System &gt; Scripts in Aurora."),
    ("Filters", "Filters", "Choose which games Aurora shows, under View &gt; Filters &amp; Sort."),
    ("Sorts", "Sorts", "Change the order of your games, under View &gt; Filters &amp; Sort."),
    ("Subtitles", "Subtitles", "Change what Aurora shows about a game together with its title."),
)
# Published for those who have them, but not shown on the page.
# SkinDownloader: the site it gets its skins from is gone.
NOT_SHOWN = {(UTILITY_DIR, "SkinDownloader")}

ICON_NAME = "icon.png"
ICON_SIZE = 64
# The picture to show of an icon whose first one is nearly empty, counted from the left.
SHOWN_FRAME = {"DiscInstaller": 9}
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_WIDTH = slice(16, 20)
PNG_HEIGHT = slice(20, 24)
LEADING_MARK = re.compile(r"^_+")
ADDRESS = re.compile(r"https?://[^\s<]+")


def find_icon(members):
    """The icon in the folder of a script, or None. Animated ones are pictures beside an .xur file."""
    icons = [path for path in members if path.name.lower() == ICON_NAME]
    if not icons:
        icons = [path for path in members if path.suffix.lower() == ".png" and path.parent.name.lower() == "icon"]
    if not icons:
        return None
    return min(icons, key=lambda path: (len(path.parts), path.as_posix()))


def image_size(path):
    header = path.read_bytes()[: PNG_HEIGHT.stop]
    if not header.startswith(PNG_SIGNATURE):
        raise BuildError(f"{path.parent.name}/{path.name}: this is not a PNG picture")
    return int.from_bytes(header[PNG_WIDTH], "big"), int.from_bytes(header[PNG_HEIGHT], "big")


def icon_markup(root, output, name, members):
    icon = find_icon(members)
    if icon is None:
        return ""
    width, height = image_size(root / icon)
    target = PurePosixPath(ICONS_DIR, f"{name}.png")
    (output / ICONS_DIR).mkdir(exist_ok=True)
    shutil.copyfile(root / icon, output / target)
    extra = ""
    if width != height:
        left = SHOWN_FRAME.get(name, 0) * ICON_SIZE
        extra = f' class="frames" style="object-position: -{left}px 0"'
    return f'<div class="icon"><img src="{quote(str(target))}" alt="" width="64" height="64" loading="lazy"{extra}></div>'


def description_markup(description):
    # The lists for Aurora hold line breaks as the two characters \n.
    lines = [line.strip() for line in description.replace("\\n", "\n").split("\n")]
    text = "<br>".join(escape(line) for line in lines if line)
    return ADDRESS.sub(lambda match: f'<a href="{match[0]}">{match[0]}</a>', text)


def card(name, details, download, source, icon):
    title = LEADING_MARK.sub("", details["scriptTitle"])
    author = details["scriptAuthor"]
    description = details.get("scriptDescription", "")
    by = f"by {escape(author)}"
    if "scriptVersion" in details:
        by += f", version {escape(details['scriptVersion'])}"
    search = escape(" ".join((title, name, author, description.replace("\\n", " "))))
    return f"""            <li class="card" data-search="{search}">
              <div class="card-head">{icon}<div>
                <h4>{escape(title)}</h4>
                <p class="by">{by}</p>
              </div></div>
              <p class="about">{description_markup(description)}</p>
              <div class="actions">
                <a class="button" href="{quote(download)}" download aria-label="Download {escape(title)}">Download</a>
                <a href="{REPOSITORY}/{source}" aria-label="Source of {escape(title)}">Source</a>
              </div>
            </li>"""


def utility_cards(root, output, utilities):
    for name, details, members in utilities:
        icon = icon_markup(root, output, name, members)
        source = f"tree/{BRANCH}/" + quote(PurePosixPath(UTILITY_DIR, name).as_posix())
        yield name, details, card(name, details, f"{name}.7z", source, icon)


def content_cards(entries):
    for path, details in entries:
        address = path.as_posix()
        yield path.stem, details, card(path.stem, details, address, f"blob/{BRANCH}/{quote(address)}", "")


def build_page(root, output, utilities, content):
    """Write the page about what was built in `output`. Returns how many scripts it shows."""
    buttons = []
    sections = []
    total = 0
    for kind, heading, about in KINDS:
        if kind == UTILITY_DIR:
            made = utility_cards(root, output, utilities)
        else:
            made = content_cards(content[kind])
        shown = [(details, markup) for name, details, markup in made if (kind, name) not in NOT_SHOWN]
        if not shown:
            continue
        shown.sort(key=lambda entry: LEADING_MARK.sub("", entry[0]["scriptTitle"]).lower())
        total += len(shown)
        buttons.append(
            f'            <button type="button" data-kind="{kind}" aria-pressed="false">'
            f"{heading} <span data-count>{len(shown)}</span></button>"
        )
        cards = "\n".join(markup for _, markup in shown)
        sections.append(
            f'        <div class="kind" id="{kind}">\n          <h3>{heading}</h3>\n          <p>{about}</p>\n'
            f'          <ul class="cards">\n{cards}\n          </ul>\n        </div>'
        )
    page = Template((SITE_DIR / PAGE_NAME).read_text(encoding="utf-8")).substitute(
        repository=REPOSITORY, total=total, buttons="\n".join(buttons), sections="\n".join(sections)
    )
    (output / PAGE_NAME).write_text(page, encoding="utf-8", newline="\n")
    for name in SITE_FILES:
        shutil.copyfile(SITE_DIR / name, output / name)
    (output / ICONS_DIR).mkdir(exist_ok=True)
    shutil.copyfile(root / BROWSER_ICON, output / ICONS_DIR / f"{BROWSER_ICON.parent}.png")
    check_page(output, page)
    return total


def check_page(output, page):
    """Every file the page points to must have been built."""
    for address in re.findall(r'(?:href|src)="([^"#:]+)"', page):
        if not (output / unquote(address)).is_file():
            raise BuildError(f"{PAGE_NAME}: nothing was built for {address}")

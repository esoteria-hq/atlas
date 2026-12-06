"""The user's Project folders over the device line (`coding.projects`, under Commands;
`desktop/src/main/project-folders/`): the git projects in their home folder on their Mac, each
with its name, path, current branch and where its `origin` is: the GitHub repository it names, or
its address elsewhere. The Mac finds them by a bounded walk of the home folder and reads each
one's git files as text, never running git in it, and never sends the sign-in a remote's address
can hold."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# The bound: the most project folders one read gives, and the longest name, path, branch and
# remote's address.
MOST_PROJECT_FOLDERS = 200
LONGEST_NAME = 255
LONGEST_PATH = 1024
LONGEST_BRANCH = 255
LONGEST_ADDRESS = 1024

# A folder in the home folder macOS keeps Atlas out of until the user lets it in (Files' folders but
# iCloud Drive, which is in ~/Library, never walked).
type GuardedFolder = Literal["desktop", "documents", "downloads"]


class CodingProjectsParams(BaseModel):
    """List the project folders in the user's home folder on this Mac."""

    model_config = ConfigDict(extra="forbid")


class GitHubOrigin(BaseModel):
    """`origin` is a GitHub address (https or ssh): the repository it names, as owner/name."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["github"]
    repo: Annotated[str, Field(pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", max_length=201)]


class OtherOrigin(BaseModel):
    """`origin` is somewhere other than GitHub: another host, a folder, or a name only the user's
    own git settings turn into an address. Its `address` is as git's config writes it, without
    the sign-in an address can carry, and a folder in the home folder as `~/…`."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["other"]
    address: Annotated[str, Field(min_length=1, max_length=LONGEST_ADDRESS)]


class NoOrigin(BaseModel):
    """The project has no `origin`."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["none"]


type ProjectOrigin = Annotated[GitHubOrigin | OtherOrigin | NoOrigin, Field(discriminator="kind")]


class ProjectFolder(BaseModel):
    """One git project: its folder's `name`, its `path` from the home folder (`~/…`), the branch
    its HEAD names (null for a HEAD on a commit, or one that can't be read), and its origin."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=LONGEST_NAME)]
    path: Annotated[str, Field(pattern=r"^~/", max_length=LONGEST_PATH)]
    branch: Annotated[str, Field(min_length=1, max_length=LONGEST_BRANCH)] | None
    origin: ProjectOrigin


class CodingProjectsResult(BaseModel):
    """What the walk found, nearest the home folder first. `cut` when it stopped at its count or
    its time before looking everywhere, so there may be more; `not_allowed` names the folders
    macOS hasn't let Atlas into yet, which it didn't look in."""

    model_config = ConfigDict(extra="forbid")

    folders: Annotated[list[ProjectFolder], Field(max_length=MOST_PROJECT_FOLDERS)]
    cut: bool
    not_allowed: Annotated[list[GuardedFolder], Field(max_length=3)]

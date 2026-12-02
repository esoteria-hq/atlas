"""Retain immutable cloud files and independent XLSX checks. Other Office files may get a
separate cloud-made PDF preview through publish_pdf_copy."""

import logging
import shlex
import sqlite3
from collections.abc import Callable
from contextlib import suppress
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import PurePosixPath

from atlas import config, home_paths
from atlas.document_models import DocumentSpec, Verification
from atlas.integrations import document_runtime
from atlas.integrations.cloud_computer import Asker, CloudComputer, CloudComputerError, CommandRun
from atlas.integrations.cloud_computer_files import upload_pieces
from atlas.integrations.cloud_computer_timings import phase
from atlas.store import document_checks, home_moves, published_files, task_folders, tasks

# Where LibreOffice leaves the PDF copies, inside the task's folder.
_COPIES = ".atlas-previews"
_COPY_SECONDS = 120
# Removing a copy that couldn't be converted.
_REMOVE_SECONDS = 30


async def cloud_file_digest(
    database: sqlite3.Connection, computer: CloudComputer, task: tasks.Task, path: str, now: float
) -> str:
    """The digest of `task`'s cloud computer file `path` as it is now, read without its bytes:
    whether a version already published still is the file. Raises what the cloud computer
    raises for a file it can't find."""
    folder = task_folders.folder_of(database, task.session_id, now=datetime.fromtimestamp(now, UTC))
    info = await computer.file_info(path, task_id=task.id, epoch=task.epoch, folder=folder)
    return info.digest


async def publish_cloud_file(
    database: sqlite3.Connection,
    computer: CloudComputer,
    task: tasks.Task,
    path: str,
    expected_digest: str | None,
    now: float,
    guard: Callable[[], None] | None = None,
    *,
    source_epoch: int | None = None,
    copy_of: str | None = None,
) -> published_files.PublishedFile:
    with phase("artifact", task.session_id):
        epoch = task.epoch if source_epoch is None else source_epoch
        folder = task_folders.folder_of(
            database, task.session_id, now=datetime.fromtimestamp(now, UTC)
        )
        info = await computer.file_info(path, task_id=task.id, epoch=epoch, folder=folder)
        if info.size > config.cloud_capabilities().file_bytes:
            raise ValueError("This file is too big to publish.")
        if expected_digest and info.digest != expected_digest:
            raise ValueError("This file changed before publication. Read it again.")
        content = await computer.read_file(
            path,
            expected_digest=info.digest,
            task_id=task.id,
            epoch=epoch,
            folder=folder,
        )
        verification: Verification | None = None
        if PurePosixPath(info.name).suffix.lower() == ".xlsx":
            try:
                checked = await document_runtime.generate(
                    DocumentSpec(name=info.name, mode="inspect"), content
                )
                verification = checked.verification
                verification.warnings.append(
                    "Publication did not perform visual layout inspection."
                )
            except (ValueError, OSError) as error:
                verification = Verification(
                    structure="unavailable",
                    content="unavailable",
                    layout="unavailable",
                    calculation="unavailable",
                    warnings=["Workbook verification unavailable: " + str(error)],
                )
        current = tasks.find(database, task.id)
        if current is None or current.superseded or current.epoch != task.epoch:
            raise ValueError("This task lost access before publication.")
        if guard:
            guard()
        file = published_files.publish(
            database,
            task_id=task.id,
            session_id=task.session_id,
            name=info.name,
            content=content,
            digest=info.digest,
            now=now,
            source_path=published_files.normal_path(path, folder=folder),
            copy_of=copy_of,
        )
        if verification is not None:
            document_checks.save(database, file.id, verification.model_dump_json())
        return file


async def publish_pdf_copy(
    database: sqlite3.Connection,
    computer: CloudComputer,
    task: tasks.Task,
    file: published_files.PublishedFile,
    asker: Asker,
    now: float,
) -> published_files.PublishedFile | None:
    """Convert a published Office file on the cloud computer to PDF with LibreOffice and publish
    the PDF as its copy, made in the task's folder (`~/chats/<name>/`). An old task's `work/…`
    or `downloads/…` is where the move put it, which only the cloud computer's file routes find,
    so the command converts a copy of the published bytes put in the task folder and removes it
    after. None when it isn't such a file or the conversion fails: the copy only adds pages to
    look at, so the file stays published without one."""
    source = file.source_path or ""
    if file.kind != "office" or not source:
        return None
    folder = task_folders.folder_of(database, task.session_id, now=datetime.fromtimestamp(now, UTC))
    asker = replace(asker, folder=folder)
    try:
        if source.startswith("~/") or not home_moves.may_have_moved(
            database, computer.address, task.id
        ):
            inside = _in_task_folder(source, folder)
            ran = await computer.run(pdf_copy_command(inside), _COPY_SECONDS, asker)
        else:
            inside = f"{_COPIES}/{file.id}/{file.name}"
            ran = await _convert_a_copy(database, computer, file, inside, asker)
        copy = f"{home_paths.shown(folder)}/{_COPIES}/{PurePosixPath(inside).stem}.pdf"
        if ran.exit_code != 0:
            raise ValueError(f"LibreOffice exited {ran.exit_code}: {ran.output[-500:]}")
        return await publish_cloud_file(database, computer, task, copy, None, now, copy_of=file.id)
    except (ValueError, OSError, CloudComputerError) as error:
        logging.getLogger(__name__).warning("%s has no PDF copy: %s", file.name, error)
        return None


async def _convert_a_copy(
    database: sqlite3.Connection,
    computer: CloudComputer,
    file: published_files.PublishedFile,
    inside: str,
    asker: Asker,
) -> CommandRun:
    """Put the published bytes at `inside` in the task folder and convert them, the copy's
    folder removed after by the same command; should the upload or the command fail before its
    `rm` (a command that times out is stopped), by one more."""
    uploaded = shlex.quote(str(PurePosixPath(inside).parent))
    try:
        await upload_pieces(
            inside,
            published_files.whole(database, file),
            lambda body: computer.files("upload", body, asker),
        )
        converted = pdf_copy_command(inside)
        command = f'{converted}; s=$?; rm -rf -- {uploaded}; exit "$s"'
        return await computer.run(command, _COPY_SECONDS, asker)
    except BaseException:
        with suppress(CloudComputerError):
            await computer.run(f"rm -rf -- {uploaded}", _REMOVE_SECONDS, asker)
        raise


def _in_task_folder(source: str, folder: str) -> str:
    """A published file's `source` relative to the task folder `folder`: a `~/` path, or a new
    task's `work/…`, which is in its task folder, or `downloads/…`, the home folder's."""
    if source.startswith("work/"):
        return source
    return _from_task_folder(source if source.startswith("~/") else f"~/{source}", folder)


def _from_task_folder(path: str, folder: str) -> str:
    """The home folder's `path` (`~/…`) relative to the task folder `folder` the command starts
    in: `../../Acme/deck.pptx` for `~/Acme/deck.pptx` from `chats/<name>`."""
    if folder == home_paths.TOP:
        return path.removeprefix("~/")
    if path.startswith(f"~/{folder}/"):
        return path.removeprefix(f"~/{folder}/")
    return "../" * len(folder.split("/")) + path.removeprefix("~/")


def pdf_copy_command(inside: str) -> str:
    """The terminal command, run in the task's folder, that leaves the PDF copy of the file at
    `inside` (a path relative to that folder) in `.atlas-previews/`. The cloud computer's
    conformance runs it on a real deck (`infra/cloud-computer/conformance/office_copy.py`)."""
    # `./` keeps a name starting with `-` from reading as an option; LibreOffice 7.4 refuses `--`.
    return (
        "soffice --headless --norestore "
        f'"-env:UserInstallation=file://$PWD/{_COPIES}/.profile" '
        f"--convert-to pdf --outdir {_COPIES} {shlex.quote('./' + inside)}"
    )

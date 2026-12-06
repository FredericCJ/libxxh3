#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Write tar.gz archives whose bytes depend only on their content.

Usage:
  tools/repro_archive.py normalize [--mtime SECONDS] ARCHIVE...
  tools/repro_archive.py pack [--mtime SECONDS] --root NAME --output FILE
                              DIRECTORY

normalize rewrites each ARCHIVE in place, such as a package that CPack
wrote. pack archives the content of DIRECTORY under the root directory
NAME. Both write the same canonical form:
- the members in the byte order of their names, so that a directory
  comes before its content;
- owner and group 0, without user or group names;
- mode 0755 for directories and for files that anyone may execute, 0644
  for the other files and 0777 for symbolic links;
- the modification time SECONDS for every member: --mtime, or else the
  SOURCE_DATE_EPOCH environment variable, which ci/run_job.sh sets to
  the time of the commit;
- the POSIX.1-2001 (pax) format, compressed by gzip at level 9, with
  neither a file name nor a time in the gzip header.
Only directories, regular files and symbolic links are accepted, and only
relative names without "..". The same content therefore gives the same
archive, whatever the build directory, the umask, the user, the file
system or the time of the build.

Each problem is printed on standard error; the exit status is 1 when
there is any, and 2 for a usage error. A failed normalize leaves the
archive unchanged.
"""

import argparse
import dataclasses
import gzip
import io
import os
import pathlib
import sys
import tarfile
import tempfile

ENVIRONMENT = "SOURCE_DATE_EPOCH"
COMPRESSION = 9
EXECUTABLE = 0o111
DIRECTORY_MODE = 0o755
EXECUTABLE_MODE = 0o755
FILE_MODE = 0o644
LINK_MODE = 0o777
DESCRIPTION = (__doc__ or "").partition("\n")[0]


class ArchiveError(Exception):
    """An archive or a directory that cannot be written canonically."""


@dataclasses.dataclass(frozen=True)
class Member:
    """One member of a canonical archive: its name, kind and content."""

    name: str
    kind: bytes
    executable: bool = False
    data: bytes = b""
    target: str = ""


class Options(argparse.Namespace):
    """The parsed command line."""

    command: str
    mtime: int | None
    archives: list[pathlib.Path]
    root: str
    output: pathlib.Path
    directory: pathlib.Path


def check_name(name: str) -> str:
    """Return NAME if it is relative and has no "..", or raise."""
    parts = pathlib.PurePosixPath(name).parts
    if not parts or name.startswith("/") or ".." in parts:
        raise ArchiveError(f"unsafe member name '{name}'")
    return "/".join(parts)


def archive_member(archive: tarfile.TarFile, info: tarfile.TarInfo) -> Member:
    """Return the member of ARCHIVE that INFO describes."""
    name = check_name(info.name)
    if info.isdir():
        return Member(name, tarfile.DIRTYPE)
    if info.issym():
        return Member(name, tarfile.SYMTYPE, target=info.linkname)
    stream = archive.extractfile(info) if info.isfile() else None
    if stream is None:
        raise ArchiveError(
            f"'{name}' is not a file, a directory or a symbolic link"
        )
    return Member(
        name,
        tarfile.REGTYPE,
        executable=bool(info.mode & EXECUTABLE),
        data=stream.read(),
    )


def read_archive(path: pathlib.Path) -> list[Member]:
    """Return the members of the tar.gz archive at PATH."""
    try:
        with tarfile.open(path, "r:gz") as archive:
            return [archive_member(archive, info) for info in archive]
    except (OSError, tarfile.TarError, EOFError) as error:
        raise ArchiveError(f"{path}: {error}") from error


def read_directory(directory: pathlib.Path, root: str) -> list[Member]:
    """Return the content of DIRECTORY as members under ROOT."""
    if not directory.is_dir():
        raise ArchiveError(f"{directory}: not a directory")
    members = [Member(check_name(root), tarfile.DIRTYPE)]
    for path in sorted(directory.rglob("*")):
        name = check_name(f"{root}/{path.relative_to(directory).as_posix()}")
        if path.is_symlink():
            target = path.readlink().as_posix()
            members.append(Member(name, tarfile.SYMTYPE, target=target))
        elif path.is_dir():
            members.append(Member(name, tarfile.DIRTYPE))
        elif path.is_file():
            members.append(
                Member(
                    name,
                    tarfile.REGTYPE,
                    executable=bool(path.stat().st_mode & EXECUTABLE),
                    data=path.read_bytes(),
                )
            )
        else:
            raise ArchiveError(
                f"{path}: not a file, a directory or a symbolic link"
            )
    return members


def canonical_info(member: Member, mtime: int) -> tarfile.TarInfo:
    """Return the canonical tar header of MEMBER."""
    info = tarfile.TarInfo(member.name)
    info.type = member.kind
    info.mtime = mtime
    info.uid = 0
    info.gid = 0
    info.uname = ""
    info.gname = ""
    if member.kind == tarfile.DIRTYPE:
        info.mode = DIRECTORY_MODE
    elif member.kind == tarfile.SYMTYPE:
        info.mode = LINK_MODE
        info.linkname = member.target
    else:
        info.mode = EXECUTABLE_MODE if member.executable else FILE_MODE
        info.size = len(member.data)
    return info


def write_archive(
    members: list[Member], mtime: int, output: pathlib.Path
) -> None:
    """Write MEMBERS canonically to OUTPUT, through a temporary file."""
    names = [member.name for member in members]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        raise ArchiveError(f"duplicate members: {', '.join(duplicates)}")
    ordered = sorted(members, key=lambda member: member.name.encode())
    handle, temporary = tempfile.mkstemp(
        prefix=f".{output.name}.", dir=output.parent
    )
    try:
        with (
            os.fdopen(handle, "wb") as raw,
            gzip.GzipFile(
                filename="",
                mode="wb",
                compresslevel=COMPRESSION,
                fileobj=raw,
                mtime=0,
            ) as compressed,
            tarfile.open(
                fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT
            ) as archive,
        ):
            for member in ordered:
                info = canonical_info(member, mtime)
                if member.kind == tarfile.REGTYPE:
                    archive.addfile(info, io.BytesIO(member.data))
                else:
                    archive.addfile(info)
        pathlib.Path(temporary).chmod(FILE_MODE)
        pathlib.Path(temporary).replace(output)
    except BaseException:
        pathlib.Path(temporary).unlink(missing_ok=True)
        raise


def timestamp(option: int | None) -> int:
    """Return the member time: OPTION, or else SOURCE_DATE_EPOCH."""
    if option is not None:
        return option
    text = os.environ.get(ENVIRONMENT, "")
    if not text:
        raise ArchiveError(f"no time: give --mtime or set {ENVIRONMENT}")
    if not text.isdigit():
        raise ArchiveError(f"{ENVIRONMENT} is not a number: '{text}'")
    return int(text)


def seconds(text: str) -> int:
    """Parse a time in seconds since the epoch, for argparse."""
    if not text.isdigit():
        raise argparse.ArgumentTypeError(f"not a number of seconds: '{text}'")
    return int(text)


def parse_arguments() -> Options:
    """Parse the command line."""
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    commands = parser.add_subparsers(dest="command", required=True)
    normalize = commands.add_parser(
        "normalize", help="rewrite archives in place"
    )
    normalize.add_argument("--mtime", type=seconds)
    normalize.add_argument("archives", nargs="+", type=pathlib.Path)
    pack = commands.add_parser("pack", help="archive a directory")
    pack.add_argument("--mtime", type=seconds)
    pack.add_argument("--root", required=True)
    pack.add_argument("--output", required=True, type=pathlib.Path)
    pack.add_argument("directory", type=pathlib.Path)
    return parser.parse_args(namespace=Options())


def main() -> int:
    """Run the command of the command line; return the exit status."""
    options = parse_arguments()
    try:
        mtime = timestamp(options.mtime)
        if options.command == "pack":
            members = read_directory(options.directory, options.root)
            write_archive(members, mtime, options.output)
            print(f"repro_archive: wrote {options.output}")
        else:
            for path in options.archives:
                write_archive(read_archive(path), mtime, path)
                print(f"repro_archive: normalized {path}")
    except ArchiveError as error:
        print(f"repro_archive: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

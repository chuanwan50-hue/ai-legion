"""Standalone offline atomic updater for sandboxed opencode.json files.

Public entry point:
    apply(home: Path, before: bytes | None, after: bytes) -> None

Only writes to ``home/.config/opencode/opencode.json`` when ``home`` is an
absolute path inside a newly created sandbox subdirectory beneath
``ALLOWED_ROOT`` whose final path component is ``user``.
"""

from __future__ import annotations

import errno
import fcntl
import hmac
import json
import math
import os
from pathlib import Path
import secrets
import stat
from typing import Final, NamedTuple

ALLOWED_ROOT: Final[Path] = Path(
    os.environ.get('BEAVER_RUN_ROOT',str(Path(__file__).resolve().parents[1]/'运行'))
)
MAX_JSON_BYTES: Final[int] = 1024 * 1024
MAX_JSON_DEPTH: Final[int] = 64
DEFAULT_FILE_MODE: Final[int] = 0o600
SAFE_FILE_MODE_MASK: Final[int] = 0o644

_UNSAFE_DIR_MODE_MASK: Final[int] = stat.S_IWGRP | stat.S_IWOTH
_TARGET_NAME: Final[str] = "opencode.json"
_TARGET_SUBDIRS: Final[tuple[str, str]] = (".config", "opencode")
_TMP_PREFIX: Final[str] = ".opencode.json.tmp."
_READ_CHUNK_SIZE: Final[int] = 65536
_TMP_CREATE_ATTEMPTS: Final[int] = 8
_MACOS_MAXPATHLEN: Final[int] = 1024

__all__ = [
    "ALLOWED_ROOT",
    "DEFAULT_FILE_MODE",
    "MAX_JSON_BYTES",
    "MAX_JSON_DEPTH",
    "RegistryConflictError",
    "RegistryError",
    "RegistrySecurityError",
    "RegistryValidationError",
    "SAFE_FILE_MODE_MASK",
    "apply",
]


class RegistryError(Exception):
    """Base error raised when apply() refuses or fails to update the target."""


class RegistryValidationError(RegistryError, ValueError):
    """Raised when payload bytes or size violate strict UTF-8 JSON rules."""


class RegistrySecurityError(RegistryError):
    """Raised on path escape, symlink, hardlink, ownership, or mode violations."""


class RegistryConflictError(RegistryError):
    """Raised on CAS mismatch, unexpected existence/absence, or concurrent change."""


class _TargetSnapshot(NamedTuple):
    st_dev: int
    st_ino: int
    mode: int


def _validate_arguments(home: Path, before: bytes | None, after: bytes) -> None:
    if not isinstance(home, Path):
        raise TypeError("home must be a pathlib.Path")
    if before is not None and type(before) is not bytes:
        raise TypeError("before must be bytes or None")
    if type(after) is not bytes:
        raise TypeError("after must be bytes")
    if before is not None and len(before) > MAX_JSON_BYTES:
        raise RegistryValidationError(
            f"before exceeds maximum allowed size of {MAX_JSON_BYTES} bytes"
        )


def _validate_home_path(home: Path) -> None:
    raw = os.fspath(home)
    if "\x00" in raw:
        raise RegistrySecurityError("home path must not contain NUL bytes")
    try:
        raw.encode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise RegistrySecurityError("home path must be valid UTF-8") from exc
    if not home.is_absolute():
        raise RegistrySecurityError("home must be an absolute path")
    parts = home.parts
    if ".." in parts:
        raise RegistrySecurityError("home path must not contain '..'")
    root_parts = ALLOWED_ROOT.parts
    if parts[: len(root_parts)] != root_parts:
        raise RegistrySecurityError(f"home must be inside {ALLOWED_ROOT}")
    rel_parts = parts[len(root_parts) :]
    if len(rel_parts) < 2:
        raise RegistrySecurityError(
            f"home must be inside a sandbox subdirectory under {ALLOWED_ROOT}"
        )
    if rel_parts[-1] != "user":
        raise RegistrySecurityError("home path final component must be 'user'")


def _no_duplicate_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    obj: dict[str, object] = {}
    for key, value in pairs:
        if key in obj:
            raise RegistryValidationError(f"duplicate JSON object key: {key!r}")
        obj[key] = value
    return obj


def _reject_constant(token: str) -> object:
    raise RegistryValidationError(f"non-finite JSON constant rejected: {token!r}")


def _parse_finite_float(token: str) -> float:
    value = float(token)
    if not math.isfinite(value):
        raise RegistryValidationError(f"non-finite JSON float rejected: {token!r}")
    return value


def _ensure_no_surrogates(value: str) -> None:
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise RegistryValidationError(
            "JSON string must not contain unpaired UTF-16 surrogates"
        ) from exc


def _validate_after_json(after: bytes) -> None:
    if len(after) > MAX_JSON_BYTES:
        raise RegistryValidationError(
            f"after exceeds maximum allowed size of {MAX_JSON_BYTES} bytes"
        )
    if not after:
        raise RegistryValidationError("after must not be empty")
    try:
        text = after.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise RegistryValidationError(f"after must be valid UTF-8: {exc}") from exc
    if text.startswith("\ufeff"):
        raise RegistryValidationError("after must not start with a UTF-8 BOM")
    try:
        parsed = json.loads(
            text,
            strict=True,
            object_pairs_hook=_no_duplicate_pairs,
            parse_constant=_reject_constant,
            parse_float=_parse_finite_float,
        )
    except RegistryValidationError:
        raise
    except (json.JSONDecodeError, ValueError, RecursionError) as exc:
        raise RegistryValidationError(f"after must be a strict JSON object: {exc}") from exc
    if type(parsed) is not dict:
        raise RegistryValidationError("after must be a JSON object")

    stack: list[tuple[object, int]] = [(parsed, 1)]
    while stack:
        node, depth = stack.pop()
        if depth > MAX_JSON_DEPTH:
            raise RegistryValidationError(
                f"JSON nesting depth exceeds maximum of {MAX_JSON_DEPTH}"
            )
        if type(node) is dict:
            for key, val in node.items():
                _ensure_no_surrogates(key)
                if type(val) is str:
                    _ensure_no_surrogates(val)
                elif type(val) in (dict, list):
                    stack.append((val, depth + 1))
        elif type(node) is list:
            for item in node:
                if type(item) is str:
                    _ensure_no_surrogates(item)
                elif type(item) in (dict, list):
                    stack.append((item, depth + 1))


def _verify_fd_path(fd: int, expected: str) -> None:
    if not hasattr(fcntl, "F_GETPATH"):
        return
    try:
        raw = fcntl.fcntl(fd, fcntl.F_GETPATH, bytes(_MACOS_MAXPATHLEN))
    except OSError as exc:
        raise RegistrySecurityError(f"failed to resolve canonical path: {exc}") from exc
    actual = os.fsdecode(raw.split(b"\x00", 1)[0])
    if actual != expected:
        raise RegistrySecurityError(
            f"canonical path mismatch: expected {expected!r}, got {actual!r}"
        )


def _check_dir_stat(st: os.stat_result, label: str, *, allow_root_owner: bool) -> None:
    if not stat.S_ISDIR(st.st_mode):
        raise RegistrySecurityError(f"expected directory at {label}")
    imode = stat.S_IMODE(st.st_mode)
    if imode & _UNSAFE_DIR_MODE_MASK:
        raise RegistrySecurityError(
            f"directory is writable by group or others ({oct(imode)}): {label}"
        )
    euid = os.geteuid()
    allowed_uids = (0, euid) if allow_root_owner else (euid,)
    if st.st_uid not in allowed_uids:
        raise RegistrySecurityError(
            f"directory owner uid {st.st_uid} is not permitted: {label}"
        )


def _is_symlink_entry(dir_fd: int, name: str) -> bool:
    try:
        st = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    except OSError:
        return False
    return stat.S_ISLNK(st.st_mode)


def _open_verified_target_dir(home: Path) -> tuple[int, os.stat_result]:
    dir_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    components = (*home.parts[1:], *_TARGET_SUBDIRS)
    root_depth = len(ALLOWED_ROOT.parts) - 1
    expected_dir = os.fspath(home.joinpath(*_TARGET_SUBDIRS))

    try:
        cur_fd = os.open("/", dir_flags)
    except OSError as exc:
        raise RegistryError(f"failed to open root directory: {exc}") from exc

    cur_label = "/"
    try:
        cur_st = os.fstat(cur_fd)
        _check_dir_stat(cur_st, cur_label, allow_root_owner=True)

        for idx, part in enumerate(components):
            next_label = f"/{part}" if cur_label == "/" else f"{cur_label}/{part}"
            try:
                next_fd = os.open(part, dir_flags, dir_fd=cur_fd)
            except OSError as exc:
                if exc.errno == errno.ELOOP or _is_symlink_entry(cur_fd, part):
                    raise RegistrySecurityError(
                        f"symlink rejected in path: {next_label}"
                    ) from exc
                if exc.errno == errno.ENOENT:
                    raise RegistryError(
                        f"required parent directory does not exist: {next_label}"
                    ) from exc
                if exc.errno == errno.ENOTDIR:
                    raise RegistrySecurityError(
                        f"parent path is not a directory: {next_label}"
                    ) from exc
                if exc.errno in (errno.EACCES, errno.EPERM):
                    raise RegistrySecurityError(
                        f"cannot access directory: {next_label}"
                    ) from exc
                raise RegistryError(
                    f"failed to open directory {next_label}: {exc}"
                ) from exc

            os.close(cur_fd)
            cur_fd = next_fd
            cur_label = next_label
            cur_st = os.fstat(cur_fd)
            _check_dir_stat(cur_st, cur_label, allow_root_owner=(idx < root_depth))

        _verify_fd_path(cur_fd, expected_dir)
        return cur_fd, cur_st
    except BaseException:
        os.close(cur_fd)
        raise


def _read_bounded(fd: int, max_bytes: int, label: str) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = os.read(fd, min(_READ_CHUNK_SIZE, max_bytes - total + 1))
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise RegistryValidationError(
                f"existing file exceeds maximum allowed size of {max_bytes} bytes: {label}"
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _inspect_target(
    dir_fd: int, expected_dir: str, before: bytes | None
) -> tuple[_TargetSnapshot | None, int]:
    expected_target = f"{expected_dir}/{_TARGET_NAME}"
    open_flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC

    try:
        fd = os.open(_TARGET_NAME, open_flags, dir_fd=dir_fd)
    except FileNotFoundError as exc:
        if before is None:
            try:
                os.stat(_TARGET_NAME, dir_fd=dir_fd, follow_symlinks=False)
            except FileNotFoundError:
                return None, DEFAULT_FILE_MODE
            raise RegistryConflictError(
                f"target entry appeared concurrently: {expected_target}"
            ) from exc
        raise RegistryConflictError(
            f"target file does not exist: {expected_target}"
        ) from exc
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise RegistrySecurityError(
                f"target must not be a symlink: {expected_target}"
            ) from exc
        raise RegistrySecurityError(
            f"cannot open target safely: {expected_target}: {exc}"
        ) from exc

    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise RegistrySecurityError(
                f"target must be a regular file: {expected_target}"
            )
        if st.st_nlink != 1:
            raise RegistrySecurityError(
                f"target must not be a hard link (nlink={st.st_nlink}): {expected_target}"
            )
        if before is None:
            raise RegistryConflictError(
                f"target file already exists while before is None: {expected_target}"
            )
        if st.st_uid != os.geteuid():
            raise RegistrySecurityError(
                f"target owner uid {st.st_uid} is not permitted: {expected_target}"
            )
        imode = stat.S_IMODE(st.st_mode)
        if imode & ~SAFE_FILE_MODE_MASK:
            raise RegistrySecurityError(
                f"target has unsafe file permissions ({oct(imode)}): {expected_target}"
            )
        _verify_fd_path(fd, expected_target)
        if st.st_size > MAX_JSON_BYTES:
            raise RegistryValidationError(
                f"existing file exceeds maximum allowed size of {MAX_JSON_BYTES} bytes: "
                f"{expected_target}"
            )
        data = _read_bounded(fd, MAX_JSON_BYTES, expected_target)
        if not hmac.compare_digest(data, before):
            raise RegistryConflictError(
                f"target file bytes do not match before: {expected_target}"
            )
        return _TargetSnapshot(st.st_dev, st.st_ino, imode), imode
    finally:
        os.close(fd)


def _fsync_fd(fd: int) -> None:
    os.fsync(fd)


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    written = 0
    total = len(data)
    while written < total:
        count = os.write(fd, view[written:])
        if count <= 0:
            raise OSError(errno.EIO, "short write while staging target file")
        written += count


def _cleanup_staging_file(
    dir_fd: int, tmp_name: str, expected_dev_ino: tuple[int, int]
) -> None:
    if tmp_name == _TARGET_NAME or not tmp_name.startswith(_TMP_PREFIX):
        return
    try:
        st = os.stat(tmp_name, dir_fd=dir_fd, follow_symlinks=False)
        if (
            stat.S_ISREG(st.st_mode)
            and st.st_nlink == 1
            and (st.st_dev, st.st_ino) == expected_dev_ino
        ):
            os.unlink(tmp_name, dir_fd=dir_fd)
    except OSError:
        pass


def _write_staging_file(
    dir_fd: int, after: bytes, target_mode: int
) -> tuple[str, tuple[int, int]]:
    create_flags = (
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
    )
    tmp_fd = -1
    tmp_name = ""
    for _ in range(_TMP_CREATE_ATTEMPTS):
        candidate = f"{_TMP_PREFIX}{os.getpid()}.{secrets.token_hex(12)}"
        try:
            tmp_fd = os.open(candidate, create_flags, DEFAULT_FILE_MODE, dir_fd=dir_fd)
            tmp_name = candidate
            break
        except FileExistsError:
            continue
        except OSError as exc:
            raise RegistryError(f"failed to create staging file: {exc}") from exc
    else:
        raise RegistryError("failed to allocate unique staging file name")

    tmp_dev_ino: tuple[int, int] | None = None
    try:
        tmp_st = os.fstat(tmp_fd)
        tmp_dev_ino = (tmp_st.st_dev, tmp_st.st_ino)
        _write_all(tmp_fd, after)
        os.fchmod(tmp_fd, target_mode)
        _fsync_fd(tmp_fd)
    except BaseException:
        os.close(tmp_fd)
        if tmp_dev_ino is not None:
            _cleanup_staging_file(dir_fd, tmp_name, tmp_dev_ino)
        raise
    os.close(tmp_fd)
    return tmp_name, tmp_dev_ino


def _reverify_before_commit(
    home: Path,
    dir_fd: int,
    expected_dir_dev_ino: tuple[int, int],
    expected_dir: str,
    before: bytes | None,
    initial_snap: _TargetSnapshot | None,
) -> None:
    check_fd, check_st = _open_verified_target_dir(home)
    try:
        if (check_st.st_dev, check_st.st_ino) != expected_dir_dev_ino:
            raise RegistryConflictError(
                f"target directory changed before commit: {expected_dir}"
            )
    finally:
        os.close(check_fd)

    current_snap, _ = _inspect_target(dir_fd, expected_dir, before)
    if current_snap != initial_snap:
        raise RegistryConflictError(
            f"target file identity or permissions changed before commit: "
            f"{expected_dir}/{_TARGET_NAME}"
        )


def _verify_staging_file(
    dir_fd: int,
    tmp_name: str,
    expected_dev_ino: tuple[int, int],
    expected_mode: int,
    expected_size: int,
) -> None:
    try:
        st = os.stat(tmp_name, dir_fd=dir_fd, follow_symlinks=False)
    except OSError as exc:
        raise RegistryConflictError(f"staging file disappeared before commit: {exc}") from exc
    if (
        not stat.S_ISREG(st.st_mode)
        or st.st_nlink != 1
        or (st.st_dev, st.st_ino) != expected_dev_ino
        or stat.S_IMODE(st.st_mode) != expected_mode
        or st.st_size != expected_size
    ):
        raise RegistrySecurityError("staging file changed unexpectedly before commit")


def apply(home: Path, before: bytes | None, after: bytes) -> None:
    """Atomically create or update ``home/.config/opencode/opencode.json``.

    Args:
        home: Absolute ``Path`` inside a sandbox directory under ``ALLOWED_ROOT``
            whose final component is ``user``. Parent directories
            ``home/.config/opencode`` must already exist.
        before: ``None`` to require the target file does not exist, or the exact
            expected current bytes of the target file.
        after: Exact replacement bytes; must be a strict UTF-8 JSON object
            within ``MAX_JSON_BYTES`` and ``MAX_JSON_DEPTH``, with no BOM,
            duplicate keys, unpaired surrogates, or non-finite numbers.
    """
    _validate_arguments(home, before, after)
    _validate_home_path(home)
    _validate_after_json(after)

    expected_dir = os.fspath(home.joinpath(*_TARGET_SUBDIRS))
    dir_fd, dir_st = _open_verified_target_dir(home)
    dir_dev_ino = (dir_st.st_dev, dir_st.st_ino)
    try:
        try:
            fcntl.flock(dir_fd, fcntl.LOCK_EX)
        except OSError as exc:
            raise RegistryError(f"failed to lock target directory: {exc}") from exc

        initial_snap, target_mode = _inspect_target(dir_fd, expected_dir, before)
        if before is not None and hmac.compare_digest(before, after):
            return

        tmp_name: str | None = None
        tmp_dev_ino: tuple[int, int] | None = None
        committed = False
        try:
            tmp_name, tmp_dev_ino = _write_staging_file(dir_fd, after, target_mode)
            _reverify_before_commit(
                home, dir_fd, dir_dev_ino, expected_dir, before, initial_snap
            )
            _verify_staging_file(dir_fd, tmp_name, tmp_dev_ino, target_mode, len(after))
            os.rename(tmp_name, _TARGET_NAME, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
            committed = True
            _fsync_fd(dir_fd)
        except RegistryError:
            if tmp_name is not None and tmp_dev_ino is not None and not committed:
                _cleanup_staging_file(dir_fd, tmp_name, tmp_dev_ino)
            raise
        except OSError as exc:
            if tmp_name is not None and tmp_dev_ino is not None and not committed:
                _cleanup_staging_file(dir_fd, tmp_name, tmp_dev_ino)
            raise RegistryError(f"atomic update failed: {exc}") from exc
        except BaseException:
            if tmp_name is not None and tmp_dev_ino is not None and not committed:
                _cleanup_staging_file(dir_fd, tmp_name, tmp_dev_ino)
            raise
    finally:
        os.close(dir_fd)

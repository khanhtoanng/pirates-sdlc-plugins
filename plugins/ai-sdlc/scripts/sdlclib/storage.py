"""Publish a complete revision only if the previous one is still current."""
import os
from pathlib import Path
import tempfile


def replace_record(path, previous, text):
    lock = path.with_name("." + path.name + ".lock")
    # The OS releases this lock even if the process dies before replace().
    if lock.is_symlink():
        raise ValueError("TASK_CONFLICT: linked lock file")
    with lock.open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("TASK_CONFLICT: concurrent update, resume first") from exc
        if path.is_symlink() or path.read_bytes() != previous:
            raise ValueError("TASK_CONFLICT: record changed, resume first")
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            staged = Path(tmp.name)
            try:
                tmp.write(text.encode("utf8"))
                tmp.flush()
                os.fsync(tmp.fileno())
                tmp.close()
                staged.replace(path)
            finally:
                staged.unlink(missing_ok=True)

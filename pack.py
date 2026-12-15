"""打包河狸工坊并输出 SHA-256 校验值。

用法：python pack.py FOLDER OUTPUT.zip
示例：python pack.py out/河狸工坊-Mac out/Beaver-Workshop-0.1.10-Mac.zip
"""

import pathlib, sys, zipfile, hashlib

p = pathlib.Path(sys.argv[1]).resolve()
z = pathlib.Path(sys.argv[2]).resolve()
assert not z.is_relative_to(p)
files = sorted(f for f in p.rglob("*") if f.is_file() and f.name != ".DS_Store")
with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
    for f in files:
        assert (
            not f.is_symlink()
            and f.suffix not in (".sqlite3", ".log", ".bak", ".pyc", ".env")
            and "__pycache__" not in f.parts
        )
        bundle.write(f, f.relative_to(p.parent))
with zipfile.ZipFile(z) as bundle:
    assert len(bundle.namelist()) == len(files) and bundle.testzip() is None
print(z.name, len(files), z.stat().st_size, hashlib.sha256(z.read_bytes()).hexdigest())

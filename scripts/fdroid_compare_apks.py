"""Compare APK payloads independently of ZIP metadata and signing."""
import hashlib
import re
import sys
from pathlib import Path
from zipfile import ZipFile

SIGNATURE = re.compile(r"META-INF/(?:MANIFEST\.MF|[^/]+\.(?:SF|RSA|DSA|EC)|SIG-[^/]+)", re.IGNORECASE)


def entries(path):
    with ZipFile(path) as apk:
        return {
            name: hashlib.sha256(apk.read(name)).hexdigest()
            for name in apk.namelist()
            if not name.endswith("/") and not SIGNATURE.fullmatch(name)
        }


def compare(left, right):
    first = entries(left)
    second = entries(right)
    added = sorted(second.keys() - first.keys())
    removed = sorted(first.keys() - second.keys())
    changed = sorted(name for name in first.keys() & second.keys() if first[name] != second[name])
    print(f"{left} to {right}")
    print(f"{len(added)} added, {len(removed)} removed and {len(changed)} changed payload entries")
    for change, names in (("added", added), ("removed", removed), ("changed", changed)):
        for name in names:
            print(f"{change}\t{name}")


if __name__ == "__main__":
    first, second, upstream = map(Path, sys.argv[1:])
    compare(first, second)
    compare(first, upstream)

"""Download official MovingAI archives with file-level provenance."""
import hashlib
import io
import json
from pathlib import Path
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parent
MAPS = ["random-32-32-20", "room-32-32-4", "warehouse-10-20-10-2-1"]


def main():
    directory = ROOT / "data"
    directory.mkdir(exist_ok=True)
    manifest = []
    for name in MAPS:
        for suffix in (".map.zip", ".map-scen-random.zip"):
            url = "https://movingai.com/benchmarks/mapf/" + name + suffix
            blob = urllib.request.urlopen(url, timeout=60).read()
            archive = zipfile.ZipFile(io.BytesIO(blob))
            for entry in archive.infolist():
                if not entry.filename.endswith((".map", ".scen")):
                    continue
                target = directory / Path(entry.filename).name
                content = archive.read(entry)
                target.write_bytes(content)
                manifest.append({"file": target.name, "url": url,
                                 "sha256": hashlib.sha256(content).hexdigest()})
        print("Downloaded", name)
    (directory / "provenance.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()

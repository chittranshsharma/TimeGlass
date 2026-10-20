"""Generate dependency metadata for review; this is not a legal clearance."""

import argparse
import json
import shutil
import subprocess
from importlib.metadata import distributions
from pathlib import Path


def inventory() -> dict:
    python = []
    for package in distributions():
        metadata = package.metadata
        license_name = metadata.get("License-Expression")
        if not license_name:
            classifiers = metadata.get_all("Classifier") or []
            license_name = "; ".join(item for item in classifiers if item.startswith("License ::"))
        if not license_name:
            # Legacy License fields sometimes contain full license texts, not identifiers.
            value = metadata.get("License", "")
            license_name = value if len(value) < 200 else "See installed distribution license files"
        python.append({"name": metadata["Name"], "version": package.version, "license": license_name or "UNKNOWN: review package license files"})
    pnpm = shutil.which("pnpm")
    if not pnpm:
        raise RuntimeError("pnpm is needed for the JavaScript inventory")
    result = subprocess.run([pnpm, "licenses", "list", "--json"], capture_output=True, text=True, timeout=60, check=True)
    node = json.loads(result.stdout)
    # Exclude machine-specific paths and author emails from the committed report.
    javascript = []
    for license_name, packages in node.items():
        for package in packages:
            for version in package.get("versions", [package.get("version", "unknown")]):
                javascript.append({"name": package["name"], "version": version, "license": license_name})
    return {"scope": "Installed development dependencies, including transitive dependencies; not legal clearance or container OS inventory", "python": sorted(python, key=lambda item: item["name"].lower()), "javascript": sorted(javascript, key=lambda item: item["name"].lower())}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = inventory()
    with args.output.open("w", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
    print(f"Recorded {len(report['python'])} Python and {len(report['javascript'])} JavaScript entries. Review UNKNOWN licenses before release.")

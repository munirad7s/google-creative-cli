import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

tag = os.environ["GITHUB_REF_NAME"]
version = tag.removeprefix("v")
repository = os.environ["GITHUB_REPOSITORY"]
server = json.loads(Path("server.json").read_text())
if server["version"] != version:
    raise SystemExit(f"server.json has version {server['version']}, the tag is {tag}")


def wait_for_pypi(package):
    url = f"https://pypi.org/pypi/{package['identifier']}/{package['version']}/json"
    while True:
        try:
            urllib.request.urlopen(url, timeout=10)
            return
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise
            time.sleep(15)


packages = []
for package in server["packages"]:
    if package["registryType"] == "pypi":
        if os.environ.get("PYPI_PUBLISH") != "true":
            continue
        wait_for_pypi(package)
    packages.append(package)

bundle = Path("dist") / f"gcreative-{version}.mcpb"
packages.append(
    {
        "registryType": "mcpb",
        "identifier": f"https://github.com/{repository}/releases/download/{tag}/{bundle.name}",
        "fileSha256": hashlib.sha256(bundle.read_bytes()).hexdigest(),
        "transport": {"type": "stdio"},
    }
)
server["packages"] = packages
Path("server.json").write_text(json.dumps(server, indent=2) + "\n")
print(json.dumps(server["packages"], indent=2))

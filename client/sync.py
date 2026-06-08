import json
import hashlib
import time
from pathlib import Path
import requests


CONFIG_PATH = Path("config.json")


def load_config():
    with CONFIG_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()

    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)

    return h.hexdigest()


def local_files(sync_folder: Path):
    result = {}

    for path in sync_folder.rglob("*"):
        if path.is_file():
            rel = path.relative_to(sync_folder).as_posix()
            stat = path.stat()

            result[rel] = {
                "path": rel,
                "size": stat.st_size,
                "mtime": stat.st_mtime,
                "sha256": sha256_file(path),
            }

    return result


def server_files(server, headers):
    r = requests.get(f"{server}/files", headers=headers, timeout=60)
    r.raise_for_status()
    return {f["path"]: f for f in r.json()["files"]}


def upload_file(server, headers, sync_folder: Path, rel_path: str):
    local_path = sync_folder / rel_path

    with local_path.open("rb") as f:
        files = {"upload": f}
        r = requests.post(
            f"{server}/upload/{rel_path}",
            headers=headers,
            files=files,
            timeout=300,
        )

    r.raise_for_status()
    print(f"Uploaded {rel_path}")


def download_file(server, headers, sync_folder: Path, rel_path: str):
    local_path = sync_folder / rel_path
    local_path.parent.mkdir(parents=True, exist_ok=True)

    r = requests.get(
        f"{server}/download/{rel_path}",
        headers=headers,
        stream=True,
        timeout=300,
    )
    r.raise_for_status()

    temp_path = local_path.with_suffix(local_path.suffix + ".tmp")

    with temp_path.open("wb") as f:
        for chunk in r.iter_content(chunk_size=1024 * 1024):
            if chunk:
                f.write(chunk)

    temp_path.replace(local_path)
    print(f"Downloaded {rel_path}")


def sync_once():
    config = load_config()

    server = config["server"].rstrip("/")
    token = config["token"]
    sync_folder = Path(config["sync_folder"]).expanduser()
    sync_folder.mkdir(parents=True, exist_ok=True)

    headers = {"Authorization": f"Bearer {token}"}

    local = local_files(sync_folder)
    remote = server_files(server, headers)

    all_paths = set(local) | set(remote)

    for path in sorted(all_paths):
        local_file = local.get(path)
        remote_file = remote.get(path)

        if local_file and not remote_file:
            upload_file(server, headers, sync_folder, path)

        elif remote_file and not local_file:
            download_file(server, headers, sync_folder, path)

        elif local_file and remote_file:
            if local_file["sha256"] == remote_file["sha256"]:
                continue

            if local_file["mtime"] >= remote_file["mtime"]:
                upload_file(server, headers, sync_folder, path)
            else:
                download_file(server, headers, sync_folder, path)


def main():
    while True:
        try:
            sync_once()
        except Exception as e:
            print(f"Sync error: {e}")

        time.sleep(10)


if __name__ == "__main__":
    main()
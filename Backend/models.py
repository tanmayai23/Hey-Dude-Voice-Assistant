"""Downloads the small AI models that run on this laptop, once each, and checks that they are the expected files."""
import hashlib
import os
import tarfile
import tempfile


def folder(name):
    return os.path.join(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir(), "HeyDude", name)


def fetch(url, sha256, into, wanted, what):
    """Unpack the wanted files of a .tar.bz2 into a folder, unless they are all there. Raises if it cannot."""
    if all(os.path.exists(os.path.join(into, name)) for name in wanted):
        return
    import requests
    os.makedirs(into, exist_ok=True)
    print(f"⬇️  Downloading the {what}, once")
    inside = url.rsplit("/", 1)[1].removesuffix(".tar.bz2")
    with tempfile.TemporaryFile() as archive:
        digest = hashlib.sha256()
        with requests.get(url, stream=True, timeout=(10, 30)) as response:
            response.raise_for_status()
            for block in response.iter_content(1 << 16):
                digest.update(block)
                archive.write(block)
        if digest.hexdigest() != sha256:
            raise OSError(f"the downloaded {what} is not the expected file")
        archive.seek(0)
        with tarfile.open(fileobj=archive, mode="r:bz2") as tar:
            for name in wanted:
                data, path = tar.extractfile(f"{inside}/{name}").read(), os.path.join(into, name)
                with open(path + ".part", "wb") as file:
                    file.write(data)
                os.replace(path + ".part", path)
    print(f"✅ The {what} is ready")

from pathlib import Path
from zipfile import ZipFile

def extract_zips(directory: Path, prefix_filter: str, delete_zip: bool = False) -> None:
    """
    Extract .zip files in a directory whose filenames start with a given prefix.

    Args:
        directory: Directory containing the zip files.
        prefix_filter: Filename prefix to filter zip files.
        delete_zip: If True, delete zip files after extraction.
    """
    for zip_path in directory.glob(f"{prefix_filter}*.zip"):
        extract_to: Path = zip_path.parent

        with ZipFile(zip_path, "r") as z:
            z.extractall(extract_to)

        if delete_zip:
            zip_path.unlink()

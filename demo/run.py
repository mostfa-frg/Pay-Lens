from pathlib import Path
import nbformat
from nbclient import NotebookClient

for path in sorted(Path("notebooks").glob("[0-9][0-9]_*.ipynb")):
    book = nbformat.read(path, as_version=4)
    NotebookClient(
        book,
        timeout=70,
        kernel_name="python3",
        resources={"metadata": {"path": str(path.parent)}},
    ).execute()
    nbformat.write(book, path)
    print("PASS", path, flush=True)

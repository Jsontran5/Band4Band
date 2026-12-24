"""Keep each browser check's databases, browser profile and captures together."""
from contextlib import contextmanager
import os
from pathlib import Path
from tempfile import TemporaryDirectory


@contextmanager
def ui_workspace(prefix):
    # Only the directory allocated here belongs to this run. Never sweep data/.
    with TemporaryDirectory(prefix=prefix) as temporary:
        yield Path(temporary)


def screenshot_directory(folder):
    destination = os.environ.get('FINANCE_QA_SCREENSHOTS')
    if destination:
        # Keep only images, in a new subdirectory so runs cannot overwrite each other.
        output = Path(destination) / folder.name
    else:
        output = folder / 'screenshots'
    output.mkdir(parents=True)
    return output

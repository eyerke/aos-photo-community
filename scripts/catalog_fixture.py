"""One disposable Lightroom-shaped master for packaged Mac checks."""
from contextlib import closing
from pathlib import Path
import sqlite3


def create_catalog(cat: Path, raw: Path, rating: int, pick: int, settings: str):
    with closing(sqlite3.connect(cat)) as db:
        db.executescript("""
            CREATE TABLE Adobe_images (id_local INTEGER PRIMARY KEY, rating INT, pick INT, rootFile INT, masterImage INT);
            CREATE TABLE AgLibraryFile (id_local INT, folder INT, baseName TEXT, extension TEXT);
            CREATE TABLE AgLibraryFolder (id_local INT, rootFolder INT, pathFromRoot TEXT);
            CREATE TABLE AgLibraryRootFolder (id_local INT, absolutePath TEXT);
            CREATE TABLE Adobe_imageDevelopSettings (image INT, text TEXT);
            INSERT INTO AgLibraryFolder VALUES (1,1,'');
        """)
        db.execute("INSERT INTO AgLibraryRootFolder VALUES (1,?)", (str(raw.parent),))
        db.execute("INSERT INTO AgLibraryFile VALUES (1,1,?,?)", (raw.stem, raw.suffix[1:]))
        db.execute("INSERT INTO Adobe_images VALUES (1,?,?,1,NULL)", (rating, pick))
        db.execute("INSERT INTO Adobe_imageDevelopSettings VALUES (1,?)", (settings,))
        db.commit()

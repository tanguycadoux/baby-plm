"""Tests for the list of recent files."""

from pathlib import Path

from baby_plm.app import MemoryRecentFilesStore, RecentFiles, with_recent_file


def recent(
    store: MemoryRecentFilesStore, limit: int = 10, existing: bool = True
) -> RecentFiles:
    return RecentFiles(store, limit, exists=lambda _: existing)


def test_with_recent_file_puts_the_file_first_without_duplicate() -> None:
    paths = [Path("/a"), Path("/b"), Path("/c")]

    assert with_recent_file(paths, Path("/c"), 10) == [
        Path("/c"),
        Path("/a"),
        Path("/b"),
    ]


def test_with_recent_file_keeps_the_newest_files() -> None:
    paths = [Path("/a"), Path("/b")]

    assert with_recent_file(paths, Path("/c"), 2) == [Path("/c"), Path("/a")]


def test_added_files_are_saved_newest_first() -> None:
    store = MemoryRecentFilesStore()
    files = recent(store)

    files.add(Path("/projects/a.bplm"))
    files.add(Path("/projects/b.bplm"))
    files.add(Path("/projects/a.bplm"))

    assert store.paths == ["/projects/a.bplm", "/projects/b.bplm"]
    assert files.paths == [Path("/projects/a.bplm"), Path("/projects/b.bplm")]


def test_list_is_bounded() -> None:
    store = MemoryRecentFilesStore()
    files = recent(store, limit=3)

    for name in "abcde":
        files.add(Path(f"/{name}.bplm"))

    assert files.paths == [Path("/e.bplm"), Path("/d.bplm"), Path("/c.bplm")]


def test_relative_paths_are_made_absolute() -> None:
    store = MemoryRecentFilesStore()

    recent(store).add(Path("a.bplm"))

    assert Path(store.paths[0]).is_absolute()


def test_missing_files_are_forgotten(tmp_path: Path) -> None:
    kept = tmp_path / "kept.bplm"
    kept.write_bytes(b"")
    store = MemoryRecentFilesStore([str(tmp_path / "gone.bplm"), str(kept)])

    assert RecentFiles(store).paths == [kept]
    assert store.paths == [str(kept)]


def test_remove_and_clear() -> None:
    store = MemoryRecentFilesStore(["/a.bplm", "/b.bplm"])
    files = recent(store)

    files.remove(Path("/a.bplm"))
    assert files.paths == [Path("/b.bplm")]

    files.clear()
    assert files.paths == []
    assert store.paths == []


def test_stored_duplicates_and_blanks_are_ignored() -> None:
    store = MemoryRecentFilesStore(["/a.bplm", "", "/a.bplm", "/b.bplm"])

    assert recent(store).paths == [Path("/a.bplm"), Path("/b.bplm")]

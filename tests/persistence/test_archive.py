"""Tests for saving and loading ``.bplm`` files."""

import json
import zipfile
from pathlib import Path
from typing import Any

import pytest

from baby_plm.domain import (
    FABRICATION,
    Dependency,
    DurationMode,
    ImageRef,
    Position,
    Project,
)
from baby_plm.persistence import (
    FORMAT_VERSION,
    InvalidArchiveError,
    InvalidJsonError,
    InvalidProjectContentError,
    MissingImageError,
    MissingProjectDataError,
    ProjectFileError,
    UnserializableProjectError,
    UnsupportedFormatVersionError,
    load_project,
    project_from_bytes,
    project_to_bytes,
    project_to_dict,
    save_project,
)
from tests.persistence.conftest import (
    CUT_IMAGE,
    WELD_IMAGE,
    assert_same_project,
    v1_data,
)

IMAGES = {CUT_IMAGE: b"\x89PNG cut", WELD_IMAGE: b"\xff\xd8 weld"}


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "frame.bplm"


def write_archive(path: Path, members: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in members.items():
            archive.writestr(name, content)


def write_project_data(path: Path, data: dict[str, Any]) -> None:
    write_archive(path, {"project.json": json.dumps(data).encode()})


# Round trip


def test_round_trip_keeps_project_and_images(path: Path, project: Project) -> None:
    save_project(path, project, IMAGES)

    loaded = load_project(path)

    assert_same_project(loaded.project, project)
    assert loaded.images == IMAGES


def test_load_accepts_str_paths(path: Path, project: Project) -> None:
    save_project(str(path), project, IMAGES)

    assert_same_project(load_project(str(path)).project, project)


def test_saving_twice_gives_identical_files(tmp_path: Path, project: Project) -> None:
    first, second = tmp_path / "a.bplm", tmp_path / "b.bplm"
    save_project(first, project, IMAGES)
    save_project(second, project, IMAGES)

    assert first.read_bytes() == second.read_bytes()


# Archive layout


def test_archive_holds_project_data_and_images(path: Path, project: Project) -> None:
    save_project(path, project, IMAGES)

    with zipfile.ZipFile(path) as archive:
        assert archive.namelist() == [
            "project.json",
            "images/cut.png",
            "images/weld.jpg",
        ]
        assert archive.read("images/cut.png") == IMAGES[CUT_IMAGE]


def test_project_data_is_readable_json(path: Path, project: Project) -> None:
    save_project(path, project, IMAGES)

    with zipfile.ZipFile(path) as archive:
        text = archive.read("project.json").decode("utf-8")

    assert text.startswith('{\n  "format_version": 3,\n')
    assert text.endswith("}\n")
    assert json.loads(text) == project_to_dict(project)


def test_non_ascii_text_is_kept_readable(path: Path) -> None:
    save_project(path, Project("Châssis soudé"), {})

    with zipfile.ZipFile(path) as archive:
        assert "Châssis soudé" in archive.read("project.json").decode("utf-8")


def test_unreferenced_images_are_not_written(path: Path, project: Project) -> None:
    save_project(path, project, {**IMAGES, ImageRef("unused.png"): b"unused"})

    with zipfile.ZipFile(path) as archive:
        assert "images/unused.png" not in archive.namelist()


def test_missing_image_is_refused(path: Path, project: Project) -> None:
    with pytest.raises(MissingImageError) as info:
        save_project(path, project, {CUT_IMAGE: IMAGES[CUT_IMAGE]})

    assert info.value.image_ref == WELD_IMAGE
    assert not path.exists()


# Atomic write


def test_save_leaves_no_temporary_file(path: Path, project: Project) -> None:
    save_project(path, project, IMAGES)

    assert list(path.parent.iterdir()) == [path]


def test_save_replaces_existing_file(path: Path, project: Project) -> None:
    save_project(path, Project("Old"), {})

    save_project(path, project, IMAGES)

    assert load_project(path).project.name == "Frame"


def test_failed_save_keeps_existing_file(
    path: Path, project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    save_project(path, project, IMAGES)
    original = path.read_bytes()

    def fail(*args: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("baby_plm.persistence.archive.os.fsync", fail)
    with pytest.raises(OSError, match="disk full"):
        save_project(path, Project("Other"), {})

    assert path.read_bytes() == original
    assert list(path.parent.iterdir()) == [path]


def test_unserializable_project_keeps_existing_file(
    path: Path, project: Project
) -> None:
    save_project(path, Project("Old"), {})
    original = path.read_bytes()

    with pytest.raises(UnserializableProjectError):
        save_project(path, project, {})

    assert path.read_bytes() == original
    assert list(path.parent.iterdir()) == [path]


def test_save_in_document_portal_writes_in_place(
    tmp_path: Path, project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    document = tmp_path / "doc" / "1a2b3c" / "frame.bplm"
    document.parent.mkdir(parents=True)
    replace_calls: list[object] = []
    monkeypatch.setattr(
        "baby_plm.persistence.archive.os.replace",
        lambda *args: replace_calls.append(args),
    )

    save_project(document, project, IMAGES)

    assert replace_calls == []
    assert list(document.parent.iterdir()) == [document]
    assert_same_project(load_project(document).project, project)


def test_unserializable_project_in_document_portal_keeps_existing_file(
    tmp_path: Path, project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    document = tmp_path / "doc" / "1a2b3c" / "frame.bplm"
    document.parent.mkdir(parents=True)
    save_project(document, Project("Old"), {})
    original = document.read_bytes()

    with pytest.raises(UnserializableProjectError):
        save_project(document, project, {})

    assert document.read_bytes() == original


def test_save_in_mounted_document_portal_writes_in_place(
    tmp_path: Path, project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    portal = tmp_path / "portal mount"
    document = portal / "1a2b3c" / "frame.bplm"
    document.parent.mkdir(parents=True)
    escaped = str(portal).replace(" ", "\\040")
    mount_info = tmp_path / "mountinfo"
    mount_info.write_text(
        "22 1 0:21 / / rw,relatime shared:1 - ext4 /dev/sda1 rw\n"
        f"98 22 0:52 / {escaped} rw,nosuid shared:50 - fuse.portal portal rw\n"
    )
    monkeypatch.setattr("baby_plm.persistence.archive._MOUNT_INFO", mount_info)
    replace_calls: list[object] = []
    monkeypatch.setattr(
        "baby_plm.persistence.archive.os.replace",
        lambda *args: replace_calls.append(args),
    )

    save_project(document, project, IMAGES)

    assert replace_calls == []
    assert list(document.parent.iterdir()) == [document]
    assert_same_project(load_project(document).project, project)


def test_save_outside_document_portal_renames_a_temporary_file(
    path: Path, project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(path.parent / "runtime"))
    monkeypatch.setattr(
        "baby_plm.persistence.archive._MOUNT_INFO", path.parent / "no mountinfo"
    )
    replace_calls: list[tuple[Path, Path]] = []
    monkeypatch.setattr(
        "baby_plm.persistence.archive.os.replace",
        lambda source, target: replace_calls.append((source, target)),
    )

    save_project(path, project, IMAGES)

    [(source, target)] = replace_calls
    assert target == path
    assert source != path


# Invalid files


def test_errors_share_a_base_class() -> None:
    for error in (
        InvalidArchiveError,
        MissingProjectDataError,
        InvalidJsonError,
        InvalidProjectContentError,
        UnsupportedFormatVersionError,
        UnserializableProjectError,
    ):
        assert issubclass(error, ProjectFileError)


def test_not_a_zip_is_rejected(path: Path) -> None:
    path.write_text("not a zip")

    with pytest.raises(InvalidArchiveError):
        load_project(path)


def test_corrupted_member_is_rejected(path: Path, project: Project) -> None:
    save_project(path, project, IMAGES)
    data = bytearray(path.read_bytes())
    start = data.index(b"project.json") + len(b"project.json")
    data[start : start + 20] = bytes(20)  # damage the compressed data
    path.write_bytes(bytes(data))

    with pytest.raises(InvalidArchiveError):
        load_project(path)


def test_missing_project_data_is_rejected(path: Path) -> None:
    write_archive(path, {"images/cut.png": b"cut"})

    with pytest.raises(MissingProjectDataError):
        load_project(path)


@pytest.mark.parametrize("content", [b"{not json", b"\xff\xfe", b""])
def test_invalid_json_is_rejected(path: Path, content: bytes) -> None:
    write_archive(path, {"project.json": content})

    with pytest.raises(InvalidJsonError):
        load_project(path)


def test_non_object_json_is_rejected(path: Path) -> None:
    write_archive(path, {"project.json": b"[1, 2]"})

    with pytest.raises(InvalidProjectContentError):
        load_project(path)


def test_invalid_content_is_rejected(path: Path) -> None:
    write_project_data(path, {"format_version": FORMAT_VERSION})

    with pytest.raises(InvalidProjectContentError):
        load_project(path)


def test_newer_version_is_rejected(path: Path, project: Project) -> None:
    data = project_to_dict(project)
    data["format_version"] = FORMAT_VERSION + 1
    write_project_data(path, data)

    with pytest.raises(UnsupportedFormatVersionError):
        load_project(path)


def test_missing_image_in_archive_is_rejected(path: Path, project: Project) -> None:
    write_project_data(path, project_to_dict(project))

    with pytest.raises(InvalidProjectContentError, match=r"cut\.png"):
        load_project(path)


def test_v1_file_is_opened(path: Path) -> None:
    write_archive(
        path,
        {
            "project.json": json.dumps(v1_data()).encode(),
            "images/cut.png": IMAGES[CUT_IMAGE],
        },
    )

    loaded = load_project(path)

    project = loaded.project
    cut, weld = project.operations.values()
    assert project.name == "Frame"
    assert (cut.label, weld.label) == ("Cut", "Weld")
    assert all(o.type_id == FABRICATION.id for o in (cut, weld))
    assert all(o.duration_mode is DurationMode.MANUAL for o in (cut, weld))
    assert project.children_of(None) == (cut.id, weld.id)
    assert project.custom_operation_types == ()
    assert project.collapsed_groups == frozenset()
    assert project.dependencies == (Dependency(cut.id, weld.id),)
    assert project.positions == {cut.id: Position(0.0, 120.5)}
    assert loaded.images == {CUT_IMAGE: IMAGES[CUT_IMAGE]}


def test_v1_file_is_saved_in_the_current_version(path: Path) -> None:
    write_archive(
        path,
        {
            "project.json": json.dumps(v1_data()).encode(),
            "images/cut.png": IMAGES[CUT_IMAGE],
        },
    )
    loaded = load_project(path)

    save_project(path, loaded.project, loaded.images)

    with zipfile.ZipFile(path) as archive:
        data = json.loads(archive.read("project.json"))
    assert data["format_version"] == FORMAT_VERSION


def test_malformed_v1_file_is_rejected(path: Path) -> None:
    data = v1_data()
    data["project"]["operations"].append(1)
    write_project_data(path, data)

    with pytest.raises(InvalidProjectContentError):
        load_project(path)


def test_missing_file_raises_os_error(path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_project(path)


# In memory (clipboard)


def test_bytes_round_trip_keeps_project_and_images(project: Project) -> None:
    loaded = project_from_bytes(project_to_bytes(project, IMAGES))

    assert_same_project(loaded.project, project)
    assert loaded.images == IMAGES


def test_bytes_match_the_saved_file(path: Path, project: Project) -> None:
    save_project(path, project, IMAGES)

    assert project_to_bytes(project, IMAGES) == path.read_bytes()


def test_project_to_bytes_requires_referenced_images(project: Project) -> None:
    with pytest.raises(MissingImageError):
        project_to_bytes(project, {})


def test_project_from_bytes_rejects_invalid_data() -> None:
    with pytest.raises(InvalidArchiveError):
        project_from_bytes(b"not a zip")

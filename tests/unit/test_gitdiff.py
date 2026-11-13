import pytest

from kb.gitdiff import parse_name_status_z


def test_nul_separated_changes_rename_and_copy_keep_all_affected_paths():
    data = (
        b"A\0new.java\0M\0changed.java\0D\0gone.java\0"
        b"R100\0old.java\0renamed.java\0C75\0src.java\0copy.java\0"
    )
    assert parse_name_status_z(data) == {
        "new.java",
        "changed.java",
        "gone.java",
        "old.java",
        "renamed.java",
        "src.java",
        "copy.java",
    }


def test_names_with_whitespace_and_unicode_are_preserved():
    assert parse_name_status_z("M\0dir/a\nb ü.java\0".encode()) == {"dir/a\nb ü.java"}
    assert parse_name_status_z(b"") == set()


@pytest.mark.parametrize("data", [b"M\0", b"R100\0one\0", b"A\0file", b"X\0file\0", b"A\0\0"])
def test_malformed_records_fail_instead_of_losing_changes(data):
    with pytest.raises(ValueError):
        parse_name_status_z(data)

import hashlib
import os

import pytest

from factory_step_ledger.canonical import (
    canonical_json,
    is_sha256_hex,
    sha256_file,
    sha256_tree,
)


def test_canonical_json_sorts_keys_and_drops_whitespace():
    assert canonical_json({"b": 1, "a": [1, 2], "c": "é"}) == '{"a":[1,2],"b":1,"c":"é"}'.encode()


def test_canonical_json_refuses_nan():
    with pytest.raises(ValueError):
        canonical_json({"x": float("nan")})


@pytest.mark.parametrize(
    "value, expected",
    [("a" * 64, True), ("A" * 64, False), ("a" * 63, False), (None, False), (1, False)],
)
def test_is_sha256_hex(value, expected):
    assert is_sha256_hex(value) is expected


def test_sha256_file_matches_hashlib(tmp_path):
    path = tmp_path / "f.bin"
    path.write_bytes(b"x" * 3_000_000)
    assert sha256_file(path) == hashlib.sha256(b"x" * 3_000_000).hexdigest()


def test_tree_digest_is_stable_and_content_sensitive(tmp_path):
    tree = tmp_path / "tree"
    (tree / "sub").mkdir(parents=True)
    (tree / "a.txt").write_text("a")
    (tree / "sub" / "b.txt").write_text("b")
    first = sha256_tree(tree)
    assert sha256_tree(tree) == first

    (tree / "sub" / "b.txt").write_text("B")
    assert sha256_tree(tree) != first


def test_tree_digest_covers_file_names(tmp_path):
    one, two = tmp_path / "one", tmp_path / "two"
    one.mkdir()
    two.mkdir()
    (one / "a.txt").write_text("same")
    (two / "b.txt").write_text("same")
    assert sha256_tree(one) != sha256_tree(two)


def test_tree_digest_does_not_follow_symlinks(tmp_path):
    tree = tmp_path / "tree"
    tree.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("v1")
    os.symlink(outside, tree / "link")
    before = sha256_tree(tree)
    outside.write_text("v2")
    assert sha256_tree(tree) == before


def test_tree_digest_of_missing_path_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        sha256_tree(tmp_path / "missing")

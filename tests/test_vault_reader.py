import json

import pytest

from src.core.vault_reader import MAX_READ, read_note, search_vault
from tests.test_desktop_capture_server import _config, _run


@pytest.fixture
def vault(tmp_path):
    root = tmp_path / "vault"
    outside = tmp_path / "outside.md"
    outside.write_text("# Outside\nzebra")
    for path, text in {
        "plans/blog/story.md": "# The zebra story\n\nA plan.",
        "personal/memory/tools.md": "---\nname: tools\n---\nWe chose zebra over lion.",
        "projects/app/events/raw.md": "zebra raw capture",
        "projects/app/commits/abc.md": "zebra commit",
        "clients/acme/note.md": "zebra client",
        "wiki/concepts/open.md": "---\ntitle: Open zebra\norigin: dev\n---\ntext",
        "wiki/concepts/client.md": "---\ntitle: Client zebra\norigin: knowit\n---\ntext",
        "wiki/concepts/unmarked.md": "zebra without an origin",
        "wiki/sources/plan.md": "zebra source",
    }.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text)
    (root / "plans/link.md").symlink_to(outside)
    return root


def test_search_shows_only_curated_notes_title_hits_first(vault):
    paths = [note["path"] for note in search_vault(vault, "ZEBRA")]

    assert set(paths) == {"plans/blog/story.md", "personal/memory/tools.md", "wiki/concepts/open.md"}
    assert paths[-1] == "personal/memory/tools.md"
    assert search_vault(vault, "zebra missing") == []


@pytest.mark.parametrize(
    "path",
    [
        "../outside.md",
        "/etc/hosts",
        "plans/link.md",
        "projects/app/events/raw.md",
        "clients/acme/note.md",
        "wiki/concepts/client.md",
        "wiki/concepts/unmarked.md",
        "",
    ],
)
def test_read_refuses_what_search_does_not_show(vault, path):
    with pytest.raises(ValueError):
        read_note(vault, path)


def test_a_long_note_is_read_in_parts(vault):
    (vault / "plans/long.md").write_text("a" * MAX_READ + "end")

    assert f"offset {MAX_READ}" in read_note(vault, "plans/long.md")
    assert read_note(vault, "plans/long.md", MAX_READ) == "end"


def test_the_server_searches_and_reports_a_refused_read(tmp_path, vault):
    def call(name, arguments):
        return {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}}

    found, refused = _run(
        _config(tmp_path),
        call("search_autograph", {"query": "zebra story"}),
        call("read_autograph", {"path": "clients/acme/note.md"}),
    )

    assert json.loads(found["result"]["content"][0]["text"])[0]["path"] == "plans/blog/story.md"
    assert refused["result"]["isError"] and "zebra" not in refused["result"]["content"][0]["text"]

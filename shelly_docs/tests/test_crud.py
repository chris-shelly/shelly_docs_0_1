from pathlib import Path
import pytest
from ruamel.yaml import YAML
from rich import print
import sys

import src.shelly_docs.be.crud.crud as crud

from src.shelly_docs.db.kb import get_kb_db
from src.shelly_docs.db import execute_query, execute_query_many

yaml = YAML()


class TestGetMDDocsInDir:
    def test_finds_md_files(self, kb_a):
        docs = crud.get_md_docs_in_dir(Path(kb_a))
        names = sorted([d.name for d in docs])
        assert names == ["input_a.md", "input_b.md"]

    def test_ignores_non_md(self, kb_a):
        (Path(kb_a) / "notes.txt").write_text("not markdown")
        docs = crud.get_md_docs_in_dir(Path(kb_a))
        names = [d.name for d in docs]
        assert "notes.txt" not in names

    def test_recursive(self, kb_a):
        sub = Path(kb_a) / "subdir"
        sub.mkdir()
        (sub / "nested.md").write_text("# Nested\n")
        docs = crud.get_md_docs_in_dir(Path(kb_a))
        names = [d.name for d in docs]
        assert "nested.md" in names

    def test_empty_dir(self, tmp_path):
        empty = tmp_path / "empty"
        empty.mkdir()
        docs = crud.get_md_docs_in_dir(empty)
        assert docs == []


class TestGetItems:
    def test_returns_items_from_all_files(self, kb_a, config):
        items = crud.get_items(kb_a, config)
        keys = [i['key'] for i in items]
        # template has ABC-1, ABC-2, ABC-2-1 in input_a.md and XYZ-1, XYZ-2, ABC-3 in input_b.md
        assert "ABC-1" in keys
        assert "XYZ-1" in keys
        assert "ABC-3" in keys

    def test_filters_by_config_tags(self, kb_a):
        items = crud.get_items(kb_a, {"item_tags": ["ABC"]})
        keys = [i['key'] for i in items]
        assert "ABC-1" in keys
        assert "XYZ-1" not in keys
        assert "XYZ-2" not in keys

    def test_empty_dir(self, tmp_path):
        empty = tmp_path / "empty_kb"
        empty.mkdir()
        # Need a shellydocs.yaml for get_items to work (it calls get_config internally
        # only if we use write_items_to_state; get_items takes config directly)
        items = crud.get_items(str(empty), {"item_tags": ["ABC"]})
        assert items == []


class TestWriteItemsToState:
    def test_creates_state_yaml(self, kb_a):
        crud.write_items_to_state(kb_a)
        assert (Path(kb_a) / "state.yaml").exists()

    def test_state_contains_all_items(self, kb_a):
        crud.write_items_to_state(kb_a)
        state = yaml.load((Path(kb_a) / "state.yaml").read_text())
        print("\ntest_state_contains_all_items()::state", state)

        item_keys = list(state["items"].keys())
        assert "ABC-1" in item_keys
        assert "ABC-2" in item_keys
        assert "ABC-2-1" in item_keys
        assert "XYZ-1" in item_keys
        assert "XYZ-2" in item_keys
        assert "ABC-3" in item_keys
        assert state['ids']['ABC']['next'] == "ABC-4"
        assert state['ids']['ABC']['ABC-1']['next'] == "ABC-1-1"
        assert state['ids']['ABC']['ABC-2']['next'] == "ABC-2-2"
        assert state['ids']['ABC']['ABC-2-1']['next'] == "ABC-2-1-1"

        assert state['ids']['XYZ']['next'] == "XYZ-3"

    def test_state_ids_assignment_out_of_order(self, kb_b):
        """
        Check if ID assignment functions properly if the keys are added out of order
        """
        print("\ntest_state_ids_assignment_out_of_order()")
        crud.write_items_to_state(kb_b)
        state = yaml.load((Path(kb_b) / "state.yaml").read_text())
        print("\ntest_state_ids_assignment_out_of_order()::state")
        yaml.dump(state, sys.stdout)

        item_keys = list(state["items"].keys())
        assert "DOC-1" in item_keys
        assert "DOC-2" in item_keys
        assert "DOC-4" in item_keys
        assert "DOC-5" in item_keys
        assert state['ids']['DOC']['DOC-1']['next'] == "DOC-1-2"
        assert state['ids']['DOC']['DOC-2-1']['next'] == "DOC-2-1-4"
        assert state['ids']['DOC']['DOC-2']['next'] == "DOC-2-2"
        assert state['ids']['DOC']['DOC-4']['next'] == "DOC-4-1"
        assert state['ids']['DOC']['DOC-5']['next'] == "DOC-5-1"
        assert state['ids']['DOC']['next'] == "DOC-6"

    def test_overwrites_existing_state(self, kb_a):
        crud.write_items_to_state(kb_a)
        crud.write_items_to_state(kb_a)
        state = yaml.load((Path(kb_a) / "state.yaml").read_text())
        # Should not have duplicated items
        keys = list(state["items"].keys())
        assert len(keys) == len(set(keys))

    def test_character_encoding(self, kb_f):
        """
        Using a KB with an item that has characters not supported by 'path.read_text()' by default, update the knowledge base
        """
        crud.write_items_to_state(kb_f)
        assert (Path(kb_f) / "state.yaml").exists()

class TestGetState:
    def test_reads_state(self, kb_a):
        state = crud.get_state(kb_a)
        assert "items" in state
        assert isinstance(state["items"], dict)

    #def test_missing_state_raises(self, kb_a):
    #    # delete the state then test
    #    state_file = Path(kb_a) / "state.yaml"
    #    state_file.write_text("")
    #    with pytest.raises(Exception):
    #        crud.get_state(kb_a)


class TestGetItem:
    def test_gets_existing_item(self, kb_a):
        item = crud.get_item(kb_a, "ABC-1")
        assert "Alpha" == item["name"]

    def test_missing_item_raises(self, kb_a):
        with pytest.raises(KeyError):
            crud.get_item(kb_a, "NOPE-99")


class TestPutItem:
    def test_append_new_item_no_parent(self, kb_a, config):
        path = kb_a
        new_item = {
            "path": "input_a.md",
            "markdown": "# ABC-99 Brand New\nSome content here.\n",
            "title": "ABC-99 Brand New",
            "parent": None,
        }
        crud.put_item(path, "ABC-99", new_item, config)
        text = (Path(path) / "input_a.md").read_text()
        assert "ABC-99 Brand New" in text
        # Verify the database was updated
        conn = get_kb_db(Path(kb_a))
        results = execute_query(conn, "SELECT * FROM items WHERE key = :key", {"key": "ABC-99"})
        assert len(results) == 1
        assert results[0]["key"] == "ABC-99"
        assert results[0]["name"] == "Brand New"
        assert results[0]["parent"] is None
        assert results[0]["level"] == 1
        assert results[0]["document"] == "input_a.md#abc-99-brand-new"
        # input_a.md is 16 lines, plus a blank separator line
        assert results[0]["start_line"] == 19
        assert results[0]["end_line"] == 21

    def test_update_existing_item(self, kb_a, config):
        path = kb_a
        updated_item = {
            "path": "input_a.md",
            "markdown": "# ABC-1 Alpha Updated\nNew content for ABC-1.\n",
            "title": "ABC-1 Alpha Updated",
            "parent": None,
        }
        crud.put_item(path, "ABC-1", updated_item, config)
        text = (Path(path) / "input_a.md").read_text()
        assert "Alpha Updated" in text
        assert "New content for ABC-1." in text
        # the existing row is updated in place, not duplicated
        conn = get_kb_db(Path(path))
        results = execute_query(conn, "SELECT * FROM items WHERE key = :key", {"key": "ABC-1"})
        assert len(results) == 1
        assert results[0]["name"] == "Alpha Updated"
        assert results[0]["content"] == "New content for ABC-1."
        assert results[0]["document"] == "input_a.md#abc-1-alpha-updated"
        assert results[0]["level"] == 1
        assert results[0]["start_line"] == 1
        assert results[0]["end_line"] == 3

    def test_create_new_file(self, kb_a, config):
        path = kb_a
        new_item = {
            "path": "brand_new.md",
            "markdown": "# ABC-50 Fresh\nFresh content.\n",
            "title": "ABC-50 Fresh",
            "parent": None,
        }
        crud.put_item(path, "ABC-50", new_item, config)
        assert (Path(path) / "brand_new.md").exists()
        text = (Path(path) / "brand_new.md").read_text()
        assert "ABC-50 Fresh" in text
        # a brand new document used to skip the database entirely
        conn = get_kb_db(Path(path))
        results = execute_query(conn, "SELECT * FROM items WHERE key = :key", {"key": "ABC-50"})
        assert len(results) == 1
        assert results[0]["document"] == "brand_new.md#abc-50-fresh"
        assert results[0]["level"] == 1
        assert results[0]["start_line"] == 1
        assert results[0]["end_line"] == 3

    def test_invalid_tag_raises(self, kb_a, config):
        path = kb_a
        bad_item = {
            "path": "input_a.md",
            "markdown": "# NOPE-1 Bad Tag\n",
            "title": "NOPE-1 Bad Tag",
            "parent": None,
        }
        with pytest.raises(ValueError, match="does not match any configured item_tags"):
            crud.put_item(path, "NOPE-1", bad_item, config)

    def test_duplicate_key_different_file_raises(self, kb_a, config):
        path = kb_a
        # ABC-1 exists in input_a.md, try to add it to input_b.md
        dup_item = {
            "path": "input_b.md",
            "markdown": "# ABC-1 Duplicate\nDuplicated.\n",
            "title": "ABC-1 Duplicate",
            "parent": None,
        }
        with pytest.raises(ValueError, match="already exists in a different file"):
            crud.put_item(path, "ABC-1", dup_item, config)

    def test_insert_child_after_parent(self, kb_a, config):
        path = kb_a
        child_item = {
            "path": "input_a.md",
            "markdown": "## ABC-2-2 New Child\nChild content.\n",
            "title": "ABC-2-2 New Child",
            "parent": "ABC-2",
            "level": 2,
        }
        crud.put_item(path, "ABC-2-2", child_item, config)
        text = (Path(path) / "input_a.md").read_text()
        assert "ABC-2-2 New Child" in text
        conn = get_kb_db(Path(path))
        results = execute_query(conn, "SELECT * FROM items WHERE key = :key", {"key": "ABC-2-2"})
        assert len(results) == 1
        assert results[0]["parent"] == "ABC-2"
        assert results[0]["level"] == 2
        assert results[0]["document"] == "input_a.md#abc-2-2-new-child"

    def test_insert_child_no_siblings(self, kb_a, config):
        path = kb_a
        # XYZ-1 occupies lines 1-4 of input_b.md and has no children, so the new child goes
        # directly after the parent. 'level' is deliberately omitted, so put_item has to
        # derive it from the markdown.
        child_item = {
            "path": "input_b.md",
            "markdown": "## XYZ-1-1 Only Child\nChild content.\n",
            "title": "XYZ-1-1 Only Child",
            "parent": "XYZ-1",
        }
        crud.put_item(path, "XYZ-1-1", child_item, config)
        lines = (Path(path) / "input_b.md").read_text().splitlines()
        assert lines[4] == "## XYZ-1-1 Only Child"
        conn = get_kb_db(Path(path))
        results = execute_query(conn, "SELECT * FROM items WHERE key = :key", {"key": "XYZ-1-1"})
        assert len(results) == 1
        assert results[0]["level"] == 2
        assert results[0]["start_line"] == 5

    def test_insert_child_of_last_item_in_file(self, kb_a, config):
        path = kb_a
        # ABC-3 is the last Item in input_b.md, so its end_line is NULL and the child has to
        # be appended. input_b.md also has no trailing newline.
        child_item = {
            "path": "input_b.md",
            "markdown": "## ABC-3-1 Tail Child\nTail content.\n",
            "title": "ABC-3-1 Tail Child",
            "parent": "ABC-3",
        }
        crud.put_item(path, "ABC-3-1", child_item, config)
        text = (Path(path) / "input_b.md").read_text()
        # the new block starts on its own line, rather than welded onto the last one
        assert "\n## ABC-3-1 Tail Child\n" in text
        conn = get_kb_db(Path(path))
        results = execute_query(conn, "SELECT * FROM items WHERE key = :key", {"key": "ABC-3-1"})
        assert len(results) == 1
        assert results[0]["parent"] == "ABC-3"
        assert results[0]["start_line"] == 13

    def test_db_updated_after_put(self, kb_a, config):
        path = kb_a
        new_item = {
            "path": "input_a.md",
            "markdown": "# ABC-77 State Check\nChecking state.\n",
            "title": "ABC-77 State Check",
            "parent": None,
        }
        crud.put_item(path, "ABC-77", new_item, config)
        conn = get_kb_db(Path(path))
        results = execute_query(conn, "SELECT * FROM items WHERE key = :key", {"key": "ABC-77"})
        assert len(results) == 1
        # put_item writes to the database only. state.yaml is refreshed by the caller.
        assert "ABC-77" not in crud.get_state(path)["items"]
        crud.write_items_to_state(path)
        assert "ABC-77" in crud.get_state(path)["items"]


class TestGetSiblingPositioning:
    def test_sibling_at_end_of_file_returns_append(self, kb_a):
        conn = get_kb_db(Path(kb_a))
        # ABC-2-1 is a child of ABC-2 and the last Item in input_a.md, so it has no end_line
        # and a new ABC-2-2 has to be appended
        new_item = {
            "parent": "ABC-2",
            "path": "input_a.md",
            "level": 2,
        }
        assert crud.get_sibling_positioning(conn, new_item) == -1

    def test_returns_sibling_end_line(self, kb_b):
        conn = get_kb_db(Path(kb_b))
        # in input_b.md, DOC-1-1 is the only child of DOC-1 and ends on line 5
        new_item = {
            "parent": "DOC-1",
            "path": "input_b.md",
            "level": 2,
        }
        assert crud.get_sibling_positioning(conn, new_item) == 5

    def test_no_siblings_returns_none(self, kb_a):
        conn = get_kb_db(Path(kb_a))
        # XYZ-1 has no children, so a new XYZ-1-1 should find no siblings
        new_item = {
            "parent": "XYZ-1",
            "path": "input_b.md",
            "level": 2,
        }
        assert crud.get_sibling_positioning(conn, new_item) is None

    def test_ignores_non_direct_children(self, kb_b):
        conn = get_kb_db(Path(kb_b))
        # DOC-2-1-1/-2/-3 are children of DOC-2-1, not of DOC-2. Matching on the `parent`
        # column keeps them out; the old substring test ("DOC-2" in "DOC-2-1-3") did not.
        new_item = {
            "parent": "DOC-2",
            "path": "input_a.md",
            "level": 3,
        }
        assert crud.get_sibling_positioning(conn, new_item) is None


class TestDeleteItem:
    def test_removes_item_from_file(self, kb_a):
        path = kb_a
        crud.delete_item(path, "ABC-1")
        text = (Path(path) / "input_a.md").read_text()
        assert "ABC-1 Alpha" not in text
        # the row has to go too, or put_item would read it back as a cross-file duplicate
        conn = get_kb_db(Path(path))
        assert execute_query(conn, "SELECT * FROM items WHERE key = :key", {"key": "ABC-1"}) == []
        assert execute_query(conn, "SELECT * FROM item_keys WHERE key = :key", {"key": "ABC-1"}) == []

    def test_state_updated(self, kb_a):
        path = kb_a
        crud.delete_item(path, "ABC-1")
        state = crud.get_state(path)
        assert "ABC-1" not in state["items"]

    def test_missing_key_raises(self, kb_a):
        with pytest.raises(KeyError):
            crud.delete_item(kb_a, "NOPE-99")

    def test_missing_file_raises(self, kb_a):
        path = kb_a
        state = crud.get_state(path)
        # Manually add a fake item pointing to a nonexistent file
        state["items"]["FAKE-1"] = {
            "title": "FAKE-1 Ghost",
            "path": "ghost.md#fake-1-ghost",
        }
        yaml.dump(state, Path(path) / "state.yaml")
        with pytest.raises(FileNotFoundError):
            crud.delete_item(path, "FAKE-1")

    def test_heading_not_found_raises(self, kb_a):
        path = kb_a
        state = crud.get_state(path)
        # Add a fake item pointing to a real file but with wrong heading
        state["items"]["FAKE-2"] = {
            "title": "FAKE-2 Phantom",
            "path": "input_a.md#fake-2-phantom",
        }
        yaml.dump(state, Path(path) / "state.yaml")
        with pytest.raises(ValueError, match="not found in"):
            crud.delete_item(path, "FAKE-2")


class TestConvertNewItemMD:
    def test_converts_single_item(self, kb_a, config):
        new_item_obj = {
            "kb_path": kb_a,
            "filepath": "input_a.md",
            "markdown": "# ABC-10 Single\nSingle item content.\n",
        }
        result = crud.convert_new_item_md(new_item_obj)
        assert len(result) == 1
        assert "ABC-10" in result[0]["key"]

    def test_converts_multiple_items(self, kb_a, config):
        # Write a file whose content matches the markdown we'll pass,
        # so that heading validation against the file succeeds for all items.
        multi_md = "# ABC-10 First\nContent one.\n# ABC-11 Second\nContent two.\n"
        (Path(kb_a) / "multi.md").write_text(multi_md)
        new_item_obj = {
            "kb_path": kb_a,
            "filepath": "multi.md",
            "markdown": multi_md,
        }
        result = crud.convert_new_item_md(new_item_obj)
        assert len(result) == 2
        keys = [r["key"] for r in result]
        assert "ABC-10" in keys
        assert "ABC-11" in keys


class TestParseMDText:
    """Test `parse_md_text()`, getting the AST of a Markdown document/snippet, given the markdown string"""

    def test_parse_md_text(self, kb_a):
        parsed_md_doc = crud.parse_md_text(Path(f"{kb_a}/input_a.md").read_text())
        expected = {
            'type': 'Document',
            'footnotes': {},
            'line_number': 1,
            'children': [
                {
                    'type': 'Heading',
                    'line_number': 1,
                    'level': 1,
                    'children': [{'type': 'RawText', 'content': 'ABC-1 Alpha'}],
                },
                {
                    'type': 'Paragraph',
                    'line_number': 2,
                    'children': [
                        {'type': 'RawText', 'content': 'I have some text here.'}
                    ],
                },
                {
                    'type': 'Heading',
                    'line_number': 5,
                    'level': 1,
                    'children': [{'type': 'RawText', 'content': 'ABC-2 Beta'}],
                },
                {
                    'type': 'CodeFence',
                    'line_number': 6,
                    'language': 'yaml',
                    'children': [
                        {'type': 'RawText', 'content': 'field1: 8\nfield2: value\nfield3: 2026-08-19\n'}
                    ],
                },
                {
                    'type': 'Paragraph',
                    'line_number': 11,
                    'children': [
                        {
                            'type': 'RawText',
                            'content': 'I have some more text here.',
                        }
                    ],
                },
                {
                    'type': 'Heading',
                    'line_number': 13,
                    'level': 2,
                    'children': [{'type': 'RawText', 'content': 'My Subheading'}],
                },
                {
                    'type': 'Paragraph',
                    'line_number': 15,
                    'children': [{'type': 'RawText', 'content': 'yo'}],
                },
                {
                    'type': 'Heading',
                    'line_number': 17,
                    'level': 2,
                    'children': [
                        {'type': 'RawText', 'content': 'ABC-2-1 Beta - Bruh'}
                    ],
                },
            ],
        }
        assert parsed_md_doc == expected


class TestParseMDDoc:
    """Test `parse_md_doc()`, getting the AST of a Markdown document, given its path"""

    def test_parse_md_doc(self, kb_a):
        parsed_md_doc = crud.parse_md_doc(Path(f"{kb_a}/input_a.md"))
        expected = {
            'type': 'Document',
            'footnotes': {},
            'line_number': 1,
            'children': [
                {
                    'type': 'Heading',
                    'line_number': 1,
                    'level': 1,
                    'children': [{'type': 'RawText', 'content': 'ABC-1 Alpha'}],
                },
                {
                    'type': 'Paragraph',
                    'line_number': 2,
                    'children': [
                        {'type': 'RawText', 'content': 'I have some text here.'}
                    ],
                },
                {
                    'type': 'Heading',
                    'line_number': 5,
                    'level': 1,
                    'children': [{'type': 'RawText', 'content': 'ABC-2 Beta'}],
                },
                {
                    'type': 'CodeFence',
                    'line_number': 6,
                    'language': 'yaml',
                    'children': [
                        {'type': 'RawText', 'content': 'field1: 8\nfield2: value\nfield3: 2026-08-19\n'}
                    ],
                },
                {
                    'type': 'Paragraph',
                    'line_number': 11,
                    'children': [
                        {
                            'type': 'RawText',
                            'content': 'I have some more text here.',
                        }
                    ],
                },
                {
                    'type': 'Heading',
                    'line_number': 13,
                    'level': 2,
                    'children': [{'type': 'RawText', 'content': 'My Subheading'}],
                },
                {
                    'type': 'Paragraph',
                    'line_number': 15,
                    'children': [{'type': 'RawText', 'content': 'yo'}],
                },
                {
                    'type': 'Heading',
                    'line_number': 17,
                    'level': 2,
                    'children': [
                        {'type': 'RawText', 'content': 'ABC-2-1 Beta - Bruh'}
                    ],
                },
            ],
        }
        assert parsed_md_doc == expected

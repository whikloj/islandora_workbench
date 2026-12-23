"""unittest tests for the rollback files and output CSV that Workbench writes.

These do not require a live Drupal. They characterize current behavior so that
code can be moved around (see the refactoring discussion) without changing what
ends up on disk. Where the current behavior looks accidental, the test says so.
"""

import copy
import csv
import datetime
import json
import os
import shutil
import sys
import tempfile
from unittest import mock

import pytest
from ruamel.yaml import YAML

from islandora_workbench import utils
from islandora_workbench.checks import internal
from islandora_workbench.data_io import rollback, output_csv
from islandora_workbench.drupal import field_definitions, fields
from islandora_workbench.exceptions import WorkbenchException

from tests.workbench_test_class import TestReporter

FIXED_START_TIME = datetime.datetime(2026, 3, 4, 5, 6, 7)


def base_config(tmp_dir: str, **overrides) -> dict:
    """The subset of config keys the rollback/output functions read."""
    config = {
        "task": "create",
        "host": "https://islandora.example",
        "username": "admin",
        "password": "s3cret",
        "use_workbench_permissions": False,
        "standalone_media_url": False,
        "secure_ssl_only": True,
        "include_password_in_rollback_config_file": False,
        "config_file": os.path.join(tmp_dir, "create.yml"),
        "current_config_file_path": os.path.join(tmp_dir, "create.yml"),
        "input_dir": tmp_dir,
        "input_csv": "metadata.csv",
        "content_type": "islandora_object",
        "id_field": "id",
        "csv_start_row": 0,
        "csv_stop_row": "",
        "rollback_dir": None,
        "rollback_file_include_node_info": False,
        "rollback_file_comments": None,
        "timestamp_rollback": False,
        "recovery_mode_starting_from_node_id": False,
        "output_csv": os.path.join(tmp_dir, "output.csv"),
        "output_csv_include_input_csv": False,
        "check": False,
    }
    config.update(overrides)
    return config


@pytest.fixture
def setup():
    temp = tempfile.mkdtemp(suffix="_rollback_tests")

    ctx = {
        "log": TestReporter(),
        "config": base_config(temp),
        "EXECUTION_START_TIME": FIXED_START_TIME,
    }

    # The secondary-task environment variable changes rollback file names.
    env_patcher = mock.patch.dict(os.environ, {}, clear=False)
    env_patcher.start()
    context = {"tmp_dir": temp, "ctx": ctx}
    yield context
    env_patcher.stop()
    os.environ.pop("ISLANDORA_WORKBENCH_SECONDARY_TASKS", None)
    if os.path.exists(temp):
        shutil.rmtree(temp)


def read(path: str) -> str:
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def load_config(path):
    with open(path) as f:
        return YAML(typ="safe").load(f)


def data_lines(path):
    """Return the data lines from the CSV file, excluding header and comment lines."""
    return [
        line for line in read(path).splitlines() if line and not line.startswith("#")
    ]


class TestRollbackCsvFilePath:

    def test_default_name_in_input_dir(self, setup):
        """Test that the default rollback csv file path is in the expected location of input_dir."""
        path = rollback.get_rollback_csv_filepath(setup["ctx"])
        assert path == os.path.join(os.path.abspath(setup["tmp_dir"]), "rollback.csv")

    def test_rollback_dir_takes_precedence_over_input_dir(self, setup):
        """Test that the rollback directory takes precedence over the input directory."""
        rollback_dir = os.path.join(setup["tmp_dir"], "rb")
        setup["ctx"]["config"]["rollback_dir"] = rollback_dir
        path = rollback.get_rollback_csv_filepath(setup["ctx"])
        assert path == os.path.join(os.path.abspath(rollback_dir), "rollback.csv")

    def test_timestamp_rollback(self, setup):
        """Test that the timestamp is added to the rollback csv file name."""
        setup["ctx"]["config"]["timestamp_rollback"] = True
        path = rollback.get_rollback_csv_filepath(setup["ctx"])
        assert os.path.basename(path) == "rollback.2026_03_04_05_06_07.csv"

    def test_recovery_mode(self, setup):
        """Test that recovery mode adds a timestamp and recovery_mode suffix to the rollback csv file name."""
        setup["ctx"]["config"]["recovery_mode_starting_from_node_id"] = "123"
        path = rollback.get_rollback_csv_filepath(setup["ctx"])
        assert (
            os.path.basename(path) == "rollback.2026_03_04_05_06_07.recovery_mode.csv"
        )

    def test_non_numeric_recovery_mode_value_is_ignored(self, setup):
        """Test that a non-numeric recovery mode value is ignored."""
        setup["ctx"]["config"]["recovery_mode_starting_from_node_id"] = "abc"
        path = rollback.get_rollback_csv_filepath(setup["ctx"])
        assert os.path.basename(path) == "rollback.csv"

    def test_timestamp_wins_over_recovery_mode(self, setup):
        """Test that the timestamp mode takes precedence over the recovery mode when naming the rollback file."""
        setup["ctx"]["config"]["timestamp_rollback"] = True
        setup["ctx"]["config"]["recovery_mode_starting_from_node_id"] = "123"
        path = rollback.get_rollback_csv_filepath(setup["ctx"])
        assert os.path.basename(path) == "rollback.2026_03_04_05_06_07.csv"

    def test_template_for_create_task(self, setup):
        """Test that the rollback csv file name template is used for generating the rollback csv file name."""
        setup["ctx"]["config"][
            "rollback_csv_filename_template"
        ] = "${input_csv_filename}_${csv_start_row}-${csv_stop_row}"
        setup["ctx"]["config"]["csv_start_row"] = 2
        setup["ctx"]["config"]["csv_stop_row"] = 9
        path = rollback.get_rollback_csv_filepath(setup["ctx"])

        assert os.path.basename(path) == "metadata_2-9.csv"

    def test_template_uses_config_file_name_without_extension(self, setup):
        """Test that the rollback csv file name template uses the config file name without the extension."""
        setup["ctx"]["config"]["rollback_csv_filename_template"] = "${config_filename}"
        path = rollback.get_rollback_csv_filepath(setup["ctx"])
        assert path == os.path.join(setup["tmp_dir"], "create.csv")

    def test_template_for_create_from_files_supports_config_filename(self, setup):
        """Test that the rollback csv file name template for create_from_files supports the config_filename placeholder."""
        setup["ctx"]["config"]["rollback_csv_filename_template"] = "${config_filename}"
        setup["ctx"]["config"]["task"] = "create_from_files"
        path = rollback.get_rollback_csv_filepath(setup["ctx"])
        assert path == os.path.join(setup["tmp_dir"], "create.csv")

    def test_template_with_unknown_placeholder_exits(self, setup):
        """Test that the rollback csv file name template with an unknown placeholder exits."""
        setup["ctx"]["config"]["task"] = "create_from_files"
        setup["ctx"]["config"][
            "rollback_csv_filename_template"
        ] = "${input_csv_filename}"

        with pytest.raises(WorkbenchException):
            rollback.get_rollback_csv_filepath(setup["ctx"])

    def test_template_with_identifier_characters_exits(self, setup):
        """Test that using $config_filename_x causes the string to be read as a placeholder and not the string "$config_filename_x"."""
        setup["ctx"]["config"]["rollback_csv_filename_template"] = "$config_filename_x"
        with pytest.raises(WorkbenchException):
            rollback.get_rollback_csv_filepath(setup["ctx"])

    def test_template_is_unsupported_for_other_tasks(self, setup):
        # Test of what looks like an accident: only "create" and
        # "create_from_files" assign the basename, so any other task that sets a
        # template ends without that template and just rollback.csv.
        setup["ctx"]["config"]["task"] = "update"
        setup["ctx"]["config"]["rollback_csv_filename_template"] = "${config_filename}"
        path = rollback.get_rollback_csv_filepath(setup["ctx"])
        assert path == os.path.join(setup["tmp_dir"], "rollback.csv")

    def test_secondary_task_appends_config_file_identifier(self, setup):
        """Test that when a secondary task is running, the rollback csv file name includes the config file identifier."""
        secondary = [os.path.abspath(os.path.join(setup["tmp_dir"], "create.yml"))]
        os.environ["ISLANDORA_WORKBENCH_SECONDARY_TASKS"] = json.dumps(secondary)
        path = rollback.get_rollback_csv_filepath(setup["ctx"])
        expected_id = utils.get_config_file_identifier(setup["ctx"]["config"])
        assert os.path.basename(path) == f"rollback.{expected_id}.csv"

    def test_secondary_task_env_var_for_other_config_is_ignored(self, setup):
        """Test that the secondary task environment variable for unknown config is ignored."""
        os.environ["ISLANDORA_WORKBENCH_SECONDARY_TASKS"] = json.dumps(
            ["/somewhere/else.yml"]
        )
        path = rollback.get_rollback_csv_filepath(setup["ctx"])
        assert os.path.basename(path) == "rollback.csv"

    def test_explicit_path_is_used_as_is(self, setup):
        """Test that an explicit rollback csv file path is used as is, without any modifications."""
        explicit = os.path.join(setup["tmp_dir"], "custom", "my_rollback.csv")
        setup["ctx"]["config"]["rollback_csv_file_path"] = explicit
        path = rollback.get_rollback_csv_filepath(setup["ctx"])
        assert path == explicit

    def test_explicit_path_with_timestamp(self, setup):
        """Test that an explicit rollback csv file path with a timestamp is used expected."""
        explicit = os.path.join(setup["tmp_dir"], "my_rollback.csv")
        setup["ctx"]["config"]["rollback_csv_file_path"] = explicit
        setup["ctx"]["config"]["timestamp_rollback"] = True
        path = rollback.get_rollback_csv_filepath(setup["ctx"])
        assert path == os.path.join(
            setup["tmp_dir"], "my_rollback.2026_03_04_05_06_07.csv"
        )

    def test_empty_explicit_path_falls_back_to_default(self, setup):
        """Test that an empty explicit rollback csv file path falls back to the default."""
        setup["ctx"]["config"]["rollback_csv_file_path"] = ""
        path = rollback.get_rollback_csv_filepath(setup["ctx"])
        assert os.path.basename(path) == "rollback.csv"


class TestRollbackConfigFilePath:

    def test_default_name_in_workbench_dir(self, setup):
        """Test that without "rollback_config_file_path" the file lands next to sys.path[0]."""
        path = rollback.get_rollback_config_filepath(setup["ctx"])
        assert path == os.path.join(setup["tmp_dir"], "rollback.yml")

    def test_timestamp_rollback(self, setup):
        """Test that the timestamp is added to the rollback config file name."""
        setup["ctx"]["config"]["timestamp_rollback"] = True
        path = rollback.get_rollback_config_filepath(setup["ctx"])
        assert path == os.path.join(
            setup["tmp_dir"], "rollback.2026_03_04_05_06_07.yml"
        )

    def test_recovery_mode(self, setup):
        """Test that recovery mode adds a timestamp and recovery_mode suffix to the rollback config file name."""
        setup["ctx"]["config"]["recovery_mode_starting_from_node_id"] = 45
        path = rollback.get_rollback_config_filepath(setup["ctx"])
        assert (
            os.path.basename(path) == "rollback.2026_03_04_05_06_07.recovery_mode.yml"
        )

    def test_template(self, setup):
        """Test that the rollback config file name template is used for generating the rollback config file name."""
        setup["ctx"]["config"][
            "rollback_config_filename_template"
        ] = "${input_csv_filename}-${csv_start_row}"
        path = rollback.get_rollback_config_filepath(setup["ctx"])
        assert os.path.basename(path) == "metadata-0.yml"

    def test_template_with_bad_placeholder_exits(self, setup):
        """Test that a bad placeholder in the rollback config file name template causes a SystemExit."""
        setup["ctx"]["config"]["rollback_config_filename_template"] = "${csv_start_row}"
        setup["ctx"]["config"]["task"] = "create_from_files"
        with pytest.raises(WorkbenchException):
            rollback.get_rollback_config_filepath(setup["ctx"])

    def test_explicit_path(self, setup):
        """Test that an explicit rollback config file path is used."""
        explicit = os.path.join(setup["tmp_dir"], "rb_config.yml")
        setup["ctx"]["config"]["rollback_config_file_path"] = explicit
        assert rollback.get_rollback_config_filepath(setup["ctx"]) == explicit

    def test_explicit_path_with_timestamp(self, setup):
        """Test that an explicit rollback config file path with a timestamp is used."""
        explicit = os.path.join(setup["tmp_dir"], "rb_config.yml")
        setup["ctx"]["config"]["rollback_config_file_path"] = explicit
        setup["ctx"]["config"]["timestamp_rollback"] = True
        path = rollback.get_rollback_config_filepath(setup["ctx"])
        assert path == os.path.join(
            setup["tmp_dir"], "rb_config.2026_03_04_05_06_07.yml"
        )


class TestRollbackConfigComments:

    def test_header_comment_lines(self, setup):
        """Test that the header comment lines are correctly generated."""
        comments = rollback.get_rollback_config_comments(setup["ctx"])
        lines = comments.splitlines()
        assert (
            lines[0]
            == '# Generated by a "create" task started 2026:03:04 05:06:07 using'
        )
        assert lines[1].startswith('# config file "')
        assert 'input CSV "metadata.csv".' in lines[1]
        assert comments.endswith("\n")

    def test_task_name_is_reported(self, setup):
        """Test that the task name is reported in the rollback config comments."""
        setup["ctx"]["config"]["task"] = "create_from_files"
        comments = rollback.get_rollback_config_comments(setup["ctx"])
        assert '"create_from_files" task' in comments

    def test_user_comments_are_appended_one_per_line(self, setup):
        """Test that user comments are appended to the rollback config comments, one per line."""
        setup["ctx"]["config"]["rollback_file_comments"] = ["Batch 7", "Ingested by Jo"]
        comments = rollback.get_rollback_config_comments(setup["ctx"])
        lines = comments.splitlines()
        assert lines[2:] == ["# Batch 7", "# Ingested by Jo"]

    def test_empty_comment_list_adds_nothing(self, setup):
        """Test that an empty list of user comments adds nothing to the rollback config comments."""
        setup["ctx"]["config"]["rollback_file_comments"] = []
        comments = rollback.get_rollback_config_comments(setup["ctx"])
        assert len(comments.splitlines()) == 2


class TestPrepRollbackCsv:

    def test_header_only_node_id(self, setup):
        """Test that the rollback CSV is created with only the node_id header when node info is not included."""
        path = os.path.join(setup["tmp_dir"], "rollback.csv")
        rollback.prep_rollback_csv(setup["ctx"], path)
        lines = read(path).splitlines()
        assert lines[0] == "node_id"
        assert all(line.startswith("#") for line in lines[1:])

    def test_header_with_node_info_uses_configured_id_field(self, setup):
        """Test that the rollback CSV header includes the configured ID field when node info is included."""
        path = os.path.join(setup["tmp_dir"], "rollback.csv")
        setup["ctx"]["config"]["rollback_file_include_node_info"] = True
        setup["ctx"]["config"]["id_field"] = "record_id"
        rollback.prep_rollback_csv(
            setup["ctx"],
            path,
        )
        assert (
            read(path).splitlines()[0] == "node_id,record_id,title,field_member_of,file"
        )

    def test_existing_file_is_replaced(self, setup):
        """Test that an existing rollback CSV file is replaced when prep_rollback_csv is called."""
        path = os.path.join(setup["tmp_dir"], "rollback.csv")
        with open(path, "w") as f:
            f.write("node_id\n999\n")
        rollback.prep_rollback_csv(setup["ctx"], path)
        assert "999" not in read(path)

    def test_user_comments_land_in_the_csv(self, setup):
        """Test that user comments are included in the rollback CSV file."""
        path = os.path.join(setup["tmp_dir"], "rollback.csv")
        setup["ctx"]["config"]["rollback_file_comments"] = ["keep me"]
        rollback.prep_rollback_csv(setup["ctx"], path)
        assert "# keep me" in read(path)

    def test_unwritable_location_exits(self, setup):
        """Test that attempting to write the rollback CSV to an unwritable location causes a SystemExit."""
        with tempfile.NamedTemporaryFile() as not_a_dir:
            path = os.path.join(setup["tmp_dir"], not_a_dir.name, "rollback.csv")
            with pytest.raises(WorkbenchException):
                rollback.prep_rollback_csv(setup["ctx"], path)


class TestWriteRollbackNodeId:

    def test_node_ids_only(self, setup):
        """Test that the rollback CSV contains only the node ids when node info is not included."""
        mgr = rollback.RollbackMgr(setup["ctx"])
        mgr.write_rollback_node_id(10, "a", "A", "a.tif", "")
        mgr.write_rollback_node_id("11", "b", "B", "b.tif", "")

        assert data_lines(mgr.rollback_csv_filepath) == ["node_id", "10", "11"]

    def test_node_info_columns(self, setup):
        """Test that the rollback CSV contains the correct columns when node info is included."""
        setup["ctx"]["config"]["rollback_file_include_node_info"] = True
        mgr = rollback.RollbackMgr(setup["ctx"])
        mgr.write_rollback_node_id("10", "a", "A title", "a.tif", "5")
        assert data_lines(mgr.rollback_csv_filepath) == [
            "node_id,id,title,field_member_of,file",
            "10,a,A title,5,a.tif",
        ]

    def test_node_info_quotes_values_containing_commas(self, setup):
        """Test that values containing commas are correctly quoted in the rollback CSV when node info is included."""
        setup["ctx"]["config"]["rollback_file_include_node_info"] = True
        mgr = rollback.RollbackMgr(setup["ctx"])
        mgr.write_rollback_node_id("10", "a", "Smith, John: a life", "dir/a.tif", "")
        with open(mgr.rollback_csv_filepath, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(line for line in f if not line.startswith("#")))
        assert rows[0]["title"] == "Smith, John: a life"

    def test_node_info_preserves_unicode_titles(self, setup):
        """Test that Unicode titles are preserved in the rollback CSV when node info is included."""
        setup["ctx"]["config"]["rollback_file_include_node_info"] = True
        mgr = rollback.RollbackMgr(setup["ctx"])
        mgr.write_rollback_node_id("10", "a", "Œuvres complètes — 日本語", "a.tif", "")
        assert "10,a,Œuvres complètes — 日本語,,a.tif" in data_lines(
            mgr.rollback_csv_filepath
        )

    def test_empty_id_for_pages_and_create_from_files(self, setup):
        """Test that an empty id field is written for pages and create_from_files tasks when node info is included."""
        setup["ctx"]["config"]["rollback_file_include_node_info"] = True
        setup["ctx"]["config"]["task"] = "create_from_files"
        mgr = rollback.RollbackMgr(setup["ctx"])
        mgr.write_rollback_node_id("10", "", "page 1", "book/001.tif", "9")
        assert "10,,page 1,9,book/001.tif" in data_lines(mgr.rollback_csv_filepath)

    def test_secondary_task_rows_go_to_suffixed_file(self, setup):
        """Test that when a secondary task is running, the rollback CSV rows are written to the suffixed file."""
        secondary = [os.path.abspath(os.path.join(setup["tmp_dir"], "create.yml"))]
        os.environ["ISLANDORA_WORKBENCH_SECONDARY_TASKS"] = json.dumps(secondary)
        mgr = rollback.RollbackMgr(setup["ctx"])
        mgr.write_rollback_node_id("10", "a", "A", "a.tif", "")
        path = mgr.rollback_csv_filepath
        assert os.path.basename(path) != "rollback.csv"
        assert ["node_id", "10"] == data_lines(path)


class TestWriteRollbackConfig:

    def test_is_a_delete_task_config_pointing_at_the_rollback_csv(self, setup):
        """Test the contents of the rollback config file to ensure it is a delete task pointing at the rollback CSV."""
        mgr = rollback.RollbackMgr(setup["ctx"])
        loaded = load_config(mgr.rollback_config_filepath)
        assert loaded["task"] == "delete"
        assert loaded["host"] == "https://islandora.example"
        assert loaded["input_csv"] == mgr.rollback_csv_filepath
        assert loaded["input_dir"] == setup["tmp_dir"]
        assert loaded["secure_ssl_only"] == True
        assert loaded["use_workbench_permissions"] == False
        assert loaded["standalone_media_url"] == False

    def test_password_is_omitted_by_default(self, setup):
        """Test that the password is omitted from the rollback config file by default."""
        mgr = rollback.RollbackMgr(setup["ctx"])
        loaded = load_config(mgr.rollback_config_filepath)
        assert loaded["username"] == "admin"
        assert loaded["password"] is None
        assert "s3cret" not in read(mgr.rollback_config_filepath)

    def test_password_included_when_requested(self, setup):
        """Test that the password is included in the rollback config file when requested."""
        setup["ctx"]["config"]["include_password_in_rollback_config_file"] = True
        mgr = rollback.RollbackMgr(setup["ctx"])
        assert load_config(mgr.rollback_config_filepath)["password"] == "s3cret"

    def test_credentials_file_replaces_username_and_password(self, setup):
        """Test that a credentials file replaces the username and password in the rollback config file."""
        setup["ctx"]["config"]["credentials_file_path"] = "/etc/wb/creds.yml"
        mgr = rollback.RollbackMgr(setup["ctx"])
        loaded = load_config(mgr.rollback_config_filepath)
        assert loaded["credentials_file_path"] == "/etc/wb/creds.yml"
        assert "username" not in loaded
        assert "password" not in loaded

    def test_comments_precede_the_yaml(self, setup):
        """Test that comments are correctly placed before the YAML content in the rollback config file."""
        setup["ctx"]["config"]["rollback_file_comments"] = ["Batch 7"]
        mgr = rollback.RollbackMgr(setup["ctx"])
        lines = read(mgr.rollback_config_filepath).splitlines()
        first_yaml_line = next(
            i for i, line in enumerate(lines) if not line.startswith("#")
        )
        header = lines[:first_yaml_line]
        assert header[0].startswith('# Generated by a "create" task')
        assert "# Batch 7" in header
        # Every comment is in the leading block; none appear among the YAML lines.
        assert not any(line.startswith("#") for line in lines[first_yaml_line:])
        assert lines[first_yaml_line].startswith("task:")
        # Comments are YAML comments, so the file must still load cleanly.
        assert load_config(mgr.rollback_config_filepath)["task"] == "delete"


def make_node_json(**overrides) -> str:
    """A reduced version of the JSON Drupal returns when a node is created."""
    node = {
        "nid": [{"value": 321}],
        "uuid": [{"value": "0f9c5d0e-1111-2222-3333-444455556666"}],
        "vid": [{"value": 400}],
        "langcode": [{"value": "en"}],
        "published": [{"value": True}],
        "type": [{"target_id": "islandora_object"}],
        "status": [{"value": True}],
        "title": [{"value": "A test node"}],
        "created": [{"value": 1700000000}],
        "promote": [{"value": False}],
        "sticky": [{"value": False}],
    }
    node.update(overrides)
    return json.dumps(node)


def rows(context):
    with open(context["config"]["output_csv"], newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class TestWriteToOutputCsv:

    field_definitions = {
        "node_id": {"type": "integer"},
        "uuid": {"type": "string"},
        "title": {"type": "string"},
        "content_type": {"type": "string"},
        "langcode": {"type": "string"},
    }

    def test_header_and_first_row(self, setup):
        """Test that the output CSV is created with the correct header and first row based on the node JSON."""

        setup["ctx"][
            "INTEGRATION_MODULE_VERSION"
        ] = "1.0.0"  # Needed for get_field_definition calls

        with mock.patch(
            "islandora_workbench.data_io.output_csv.get_field_definitions",
            return_value=self.field_definitions,
        ):
            writer = output_csv.OutputCSVWriter(setup["ctx"], "id", [])
            writer.write_to_output_csv("rec-1", make_node_json())
        lines = rows(setup["ctx"])
        assert len(lines) == 1
        line = lines[0]
        assert line["id"] == "rec-1"
        assert line["node_id"] == "321"
        assert line["uuid"] == "0f9c5d0e-1111-2222-3333-444455556666"
        assert line["title"] == "A test node"
        assert line["content_type"] == "islandora_object"
        assert line["langcode"] == "en"

    def test_id_field_is_first_column(self, setup):
        """Test that the configured id_field is used as the ID in the output CSV."""
        with mock.patch(
            "islandora_workbench.data_io.output_csv.get_field_definitions",
            return_value=self.field_definitions,
        ):
            writer = output_csv.OutputCSVWriter(setup["ctx"], "record_id", [])
            writer.write_to_output_csv("r1", make_node_json())
        assert writer.output_csv_path == setup["ctx"]["config"]["output_csv"]
        with open(setup["ctx"]["config"]["output_csv"], encoding="utf-8") as f:
            header = f.readline().strip().split(",")
        assert header[0] == "record_id"

    def test_true_and_false_are_written_as_0_or_1(self, setup):
        """Test that boolean values in the node JSON are written as "0" or "1" in the output CSV."""
        with mock.patch(
            "islandora_workbench.data_io.output_csv.get_field_definitions",
            return_value=self.field_definitions,
        ):
            writer = output_csv.OutputCSVWriter(setup["ctx"], "id", [])
            writer.write_to_output_csv(
                "a",
                make_node_json(status=[{"value": True}], promote=[{"value": False}]),
            )
            writer.write_to_output_csv(
                "b",
                make_node_json(status=[{"value": False}], promote=[{"value": True}]),
            )
        a, b = rows(setup["ctx"])
        assert (a["published"], a["promote"]) == ("1", "0")
        assert (b["published"], b["promote"]) == ("0", "1")

    def test_header_is_written_only_once(self, setup):
        """Test that the node_id header is only written once."""
        with mock.patch(
            "islandora_workbench.data_io.output_csv.get_field_definitions",
            return_value=self.field_definitions,
        ):
            writer = output_csv.OutputCSVWriter(setup["ctx"], "id", [])
            for i in range(3):
                writer.write_to_output_csv(f"r{i}", make_node_json())
        text = read(setup["ctx"]["config"]["output_csv"])
        assert (
            text.count("id,node_id,") == 1
        )  # Need the id,node_id or id, matches on id, node_id, and uuid,.
        assert [r["id"] for r in rows(setup["ctx"])] == ["r0", "r1", "r2"]

    def test_rows_are_appended_to_an_existing_file_with_header(self, setup):
        """Test that a secondary call appends rows to the existing output CSV file without duplicating the header."""
        with mock.patch(
            "islandora_workbench.data_io.output_csv.get_field_definitions",
            return_value=self.field_definitions,
        ):
            writer = output_csv.OutputCSVWriter(setup["ctx"], "id", [])
            writer.write_to_output_csv("r0", make_node_json())
            # A later run (i.e. a secondary task or recovery mode) appends.
            writer.write_to_output_csv("r1", make_node_json())
        assert len(rows(setup["ctx"])) == 2
        text = read(setup["ctx"]["config"]["output_csv"])
        # Still only one header line.
        assert text.count("id,node_id,") == 1

    def test_internal_drupal_fields_are_not_written(self, setup):
        """Test that internal Drupal fields are not included in the output CSV."""
        with mock.patch(
            "islandora_workbench.data_io.output_csv.get_field_definitions",
            return_value=self.field_definitions,
        ):
            writer = output_csv.OutputCSVWriter(setup["ctx"], "id", [])
            writer.write_to_output_csv("a", make_node_json())
        with open(setup["ctx"]["config"]["output_csv"], encoding="utf-8") as f:
            header = f.readline().strip().split(",")
        for removed in ["nid", "vid", "type", "status", "created", "sticky"]:
            assert removed not in header

    def test_unicode_title_round_trips(self, setup):
        """Test that a Unicode title is preserved when written to the output CSV."""
        with mock.patch(
            "islandora_workbench.data_io.output_csv.get_field_definitions",
            return_value=self.field_definitions,
        ):
            writer = output_csv.OutputCSVWriter(setup["ctx"], "id", [])
            writer.write_to_output_csv(
                "a", make_node_json(title=[{"value": "Ça va, 日本語"}])
            )
        assert rows(setup["ctx"])[0]["title"] == "Ça va, 日本語"

    def test_create_from_files_forces_id_field_to_id(self, setup):
        """Test that when the task is "create_from_files", the id_field is forced to "ID" in the output CSV."""
        with mock.patch(
            "islandora_workbench.data_io.output_csv.get_field_definitions",
            return_value=self.field_definitions,
        ):
            writer = output_csv.OutputCSVWriter(setup["ctx"], "ID", [])
            writer.write_to_output_csv("scan01.tif", make_node_json())
        assert rows(setup["ctx"])[0]["ID"] == "scan01.tif"

    def test_unix_line_endings(self, setup):
        """Test that the output CSV uses Unix line endings."""
        with mock.patch(
            "islandora_workbench.data_io.output_csv.get_field_definitions",
            return_value=self.field_definitions,
        ):
            writer = output_csv.OutputCSVWriter(setup["ctx"], "id", [])
            writer.write_to_output_csv("a", make_node_json())
        assert "\r" not in read(setup["ctx"]["config"]["output_csv"])


class TestWriteToOutputCsvIncludingInputCsv:
    """Behavior when output_csv_include_input_csv is true."""

    FIELD_DEFS = {"field_description": {"field_type": "text"}}

    def test_input_columns_are_added_after_node_columns(self, setup):
        """Test that when output_csv_include_input_csv is true, the input CSV columns are added after the node columns in the output CSV."""
        setup["ctx"]["config"]["output_csv_include_input_csv"] = True
        with (
            mock.patch(
                "islandora_workbench.data_io.output_csv.get_field_definitions",
                return_value=self.FIELD_DEFS,
            ),
            mock.patch(
                "islandora_workbench.data_io.output_csv.serialize_field_json",
                return_value="SERIALIZED",
            ),
        ):
            writer = output_csv.OutputCSVWriter(setup["ctx"], "ID", [])
            writer.write_to_output_csv(
                "a", make_node_json(), {"title": "T", "extra_note": "hello"}
            )
        with open(setup["ctx"]["config"]["output_csv"], encoding="utf-8") as f:
            header = f.readline().strip().split(",")
        assert "extra_note" in header
        assert header.index("extra_note") > header.index("title")
        assert rows(setup["ctx"])[0]["extra_note"] == "hello"

    def test_reserved_input_columns_are_dropped(self, setup):
        """Test that reserved input CSV columns are dropped from the output CSV when output_csv_include_input_csv is true."""
        setup["ctx"]["config"]["output_csv_include_input_csv"] = True

        input_row = {
            "id": "a",
            "title": "T",
            "file": "a.tif",
            "parent_id": "p",
            "url_alias": "/a",
            "image_alt_text": "alt",
            "checksum": "abc",
        }
        with (
            mock.patch(
                "islandora_workbench.data_io.output_csv.get_field_definitions",
                return_value=self.FIELD_DEFS,
            ),
            mock.patch(
                "islandora_workbench.data_io.output_csv.serialize_field_json",
                return_value="SERIALIZED",
            ),
        ):
            writer = output_csv.OutputCSVWriter(setup["ctx"], "ID", [])
            writer.write_to_output_csv("a", make_node_json(), input_row)
        row = rows(setup["ctx"])[0]
        for reserved in [
            "file",
            "parent_id",
            "url_alias",
            "image_alt_text",
            "checksum",
        ]:
            assert reserved not in row

    def test_additional_files_columns_are_dropped(self, setup):
        """Test that additional files columns are dropped from the output CSV when output_csv_include_input_csv is true."""
        setup["ctx"]["config"]["output_csv_include_input_csv"] = True
        setup["ctx"]["config"]["additional_files"] = [
            {"transcript": "http://pcdm.org/use#Transcript"}
        ]
        with (
            mock.patch(
                "islandora_workbench.data_io.output_csv.get_field_definitions",
                return_value=self.FIELD_DEFS,
            ),
            mock.patch(
                "islandora_workbench.data_io.output_csv.serialize_field_json",
                return_value="SERIALIZED",
            ),
        ):
            writer = output_csv.OutputCSVWriter(setup["ctx"], "ID", [])
            writer.write_to_output_csv(
                "a", make_node_json(), {"ID": "a", "title": "T", "transcript": "t.txt"}
            )
        assert "transcript" not in rows(setup["ctx"])[0]

    def test_drupal_field_values_are_serialized_into_field_columns(self, setup):
        """Test that Drupal field values are serialized into the corresponding field columns in the output CSV when output_csv_include_input_csv is true."""
        setup["ctx"]["config"]["output_csv_include_input_csv"] = True
        with (
            mock.patch(
                "islandora_workbench.data_io.output_csv.get_field_definitions",
                return_value=self.FIELD_DEFS,
            ),
            mock.patch(
                "islandora_workbench.data_io.output_csv.serialize_field_json",
                return_value="SERIALIZED",
            ),
        ):
            writer = output_csv.OutputCSVWriter(setup["ctx"], "ID", [])
            writer.write_to_output_csv(
                "a",
                make_node_json(field_description=[{"value": "something"}]),
                {"ID": "a", "title": "T"},
            )
        assert rows(setup["ctx"])[0]["field_description"] == "SERIALIZED"

    def test_input_value_overrides_serialized_value_for_same_column(self, setup):
        """Test that when output_csv_include_input_csv is true, the input CSV value overrides the serialized Drupal field value for the same column in the output CSV."""
        setup["ctx"]["config"]["output_csv_include_input_csv"] = True
        with (
            mock.patch(
                "islandora_workbench.data_io.output_csv.get_field_definitions",
                return_value=self.FIELD_DEFS,
            ),
            mock.patch(
                "islandora_workbench.data_io.output_csv.serialize_field_json",
                return_value="SERIALIZED",
            ),
        ):
            writer = output_csv.OutputCSVWriter(setup["ctx"], "ID", [])
            writer.write_to_output_csv(
                "a", make_node_json(), {"ID": "a", "field_description": "typed in CSV"}
            )
        assert rows(setup["ctx"])[0]["field_description"] == "typed in CSV"

    def test_published_and_langcode_come_from_drupal_not_input(self, setup):
        """Test that the published and langcode values come from Drupal and not the input CSV when output_csv_include_input_csv is true."""
        setup["ctx"]["config"]["output_csv_include_input_csv"] = True
        with (
            mock.patch(
                "islandora_workbench.data_io.output_csv.get_field_definitions",
                return_value=self.FIELD_DEFS,
            ),
            mock.patch(
                "islandora_workbench.data_io.output_csv.serialize_field_json",
                return_value="SERIALIZED",
            ),
        ):
            writer = output_csv.OutputCSVWriter(setup["ctx"], "ID", [])
            writer.write_to_output_csv(
                "a",
                make_node_json(),
                {"ID": "a", "published": "0", "langcode": "fr", "promote": "1"},
            )
        row = rows(setup["ctx"])[0]
        assert row["published"] == "1"
        assert row["langcode"] == "en"
        assert row["promote"] == "0"

    def test_input_row_none_writes_only_node_data(self, setup):
        """Test that when output_csv_include_input_csv is true and the input row is None, only the node data is written to the output CSV."""
        setup["ctx"]["config"]["output_csv_include_input_csv"] = True
        with (
            mock.patch(
                "islandora_workbench.data_io.output_csv.get_field_definitions",
                return_value=self.FIELD_DEFS,
            ),
            mock.patch(
                "islandora_workbench.data_io.output_csv.serialize_field_json",
                return_value="SERIALIZED",
            ),
        ):
            writer = output_csv.OutputCSVWriter(setup["ctx"], "node_id", [])
            writer.write_to_output_csv("a", make_node_json(), None)
        row = rows(setup["ctx"])[0]
        assert row["node_id"] == "321"

    def test_flag_off_ignores_input_row(self, setup):
        """Test that when output_csv_include_input_csv is false, the input row is ignored and not included in the output CSV."""
        setup["ctx"]["config"]["output_csv_include_input_csv"] = False
        with (
            mock.patch(
                "islandora_workbench.data_io.output_csv.get_field_definitions",
                return_value=self.FIELD_DEFS,
            ),
            mock.patch(
                "islandora_workbench.data_io.output_csv.serialize_field_json",
                return_value="SERIALIZED",
            ),
        ):
            writer = output_csv.OutputCSVWriter(setup["ctx"], "node_id", [])
            writer.write_to_output_csv(
                "a", make_node_json(), {"id": "a", "extra_note": "hello"}
            )
        row = rows(setup["ctx"])[0]
        assert "extra_note" not in row

    def test_callers_row_is_not_mutated_when_deep_copied(self, setup):
        """Test that when output_csv_include_input_csv is true, the input row passed to write_to_output_csv is not changed if it is deep copied."""
        # Documented requirement in the docstring: callers pass a deepcopy
        # because the function deletes reserved columns from the row it is given.
        setup["ctx"]["config"]["output_csv_include_input_csv"] = True
        with (
            mock.patch(
                "islandora_workbench.data_io.output_csv.get_field_definitions",
                return_value=self.FIELD_DEFS,
            ),
            mock.patch(
                "islandora_workbench.data_io.output_csv.serialize_field_json",
                return_value="SERIALIZED",
            ),
        ):
            writer = output_csv.OutputCSVWriter(setup["ctx"], "node_id", [])
            original = {"id": "a", "title": "T", "file": "a.tif"}
            passed = copy.deepcopy(original)
            writer.write_to_output_csv("a", make_node_json(), passed)
        assert "file" not in passed
        assert "file" in original


class TestCheckRollbackFilePathDirectories:

    def test_writable_directories_pass(self, setup):
        """Test that when the directories for the rollback config file path exist and are writable, no exception is raised."""
        setup["ctx"]["config"]["rollback_config_file_path"] = os.path.join(
            setup["tmp_dir"], "rb.yml"
        )
        internal.check_rollback_file_path_directories(setup["ctx"])

    def test_missing_rollback_config_directory_exits(self, setup):
        """Test that when the directory for the rollback config file path does not exist, a SystemExit is raised."""
        setup["ctx"]["config"]["rollback_config_file_path"] = os.path.join(
            setup["tmp_dir"], "nope", "rb.yml"
        )
        with pytest.raises(WorkbenchException) as cm:
            internal.check_rollback_file_path_directories(setup["ctx"])
        assert "rollback configuration file path" in str(cm.value)

    def test_missing_rollback_csv_directory_exits(self, setup):
        """Test that when the directory for the rollback CSV file path does not exist, a SystemExit is raised."""
        setup["ctx"]["config"]["rollback_csv_file_path"] = os.path.join(
            setup["tmp_dir"], "nope", "rb.csv"
        )
        setup["ctx"]["config"]["rollback_config_file_path"] = os.path.join(
            setup["tmp_dir"], "rb.yml"
        )
        with pytest.raises(WorkbenchException) as cm:
            internal.check_rollback_file_path_directories(setup["ctx"])
        assert "rollback CSV file path" in str(cm.value)

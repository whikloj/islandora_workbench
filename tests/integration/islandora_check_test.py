"""unittest tests that require a live Drupal at the hostname defined in workbench_test_class.py
 WB_INTEGRATION_TEST_HOST. In most cases, the host URL, credentials, etc. are in a
 configuration file referenced in the test.

This test file contains tests for --check. Files islandora_test.py, islandora_paged_content_test.py,
and islandora_hooks_test.py also contain tests that interact with an Islandora instance.
"""

import os
import tempfile

import re

import pytest
import requests
import urllib.parse
import unittest

from tests.workbench_test_class import (
    WorkbenchTest,
    AdminUser,
    collect_nids_from_create_output,
    cleanup_paths,
    WB_INTEGRATION_TEST_HOST,
    run_workbench,
)


class TestFailToConnect(WorkbenchTest):
    """Test that the workbench fails to connect to a bad host URL."""

    def test_failed_to_connect(self, workbench_user):
        configuration = {
            "task": "create",
            "host": "https://somebadhost.org",
            "nodes_only": True,
            "secure_ssl_only": False,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        try:
            proc = run_workbench(cmd, cwd=self.workbench_dir, check=False)
            output = proc.stdout.strip()
            assert re.search(
                "Workbench could not connect to https://somebadhost.org", output
            )
        finally:
            cleanup_paths(
                config_file_path,
                os.path.join(tempfile.gettempdir(), "metadata.csv.preprocessed"),
                os.path.join(tempfile.gettempdir(), "metadata.csv.preprocessed.hash"),
            )


class TestCreateCheck(WorkbenchTest):
    """Test that the workbench can check the configuration for a create action."""

    def test_create_check(self, workbench_user):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "secure_ssl_only": False,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)

        cmd = ["--config", config_file_path, "--check"]
        proc = run_workbench(cmd, cwd=self.workbench_dir)
        output = proc.stdout.strip()
        try:
            assert re.search("Configuration and input data appear to be valid", output)
        finally:
            cleanup_paths(
                config_file_path,
                os.path.join(tempfile.gettempdir(), "metadata.csv.preprocessed"),
                os.path.join(tempfile.gettempdir(), "metadata.csv.preprocessed.hash"),
            )


@unittest.skipIf(
    "GITHUB_ACTIONS" in os.environ,
    "Passes when tests locally run but not in Github workflows.",
)
class TestCheckFromGoogleSpreadsheetCheck(WorkbenchTest):
    """Note: This test fetches data from https://docs.google.com/spreadsheets/d/13Mw7gtBy1A3ZhYEAlBzmkswIdaZvX18xoRBxfbgxqWc/edit#gid=0."""

    default_config = {
        "task": "create",
        "host": WB_INTEGRATION_TEST_HOST,
        "input_csv": "https://docs.google.com/spreadsheets/d/13Mw7gtBy1A3ZhYEAlBzmkswIdaZvX18xoRBxfbgxqWc/edit#gid=0",
        "nodes_only": True,
        "secure_ssl_only": False,
    }

    @pytest.fixture(scope="class")
    def alter_requests_bundle(self):
        # Temporarily disable the REQUESTS_CA_BUNDLE environment variable to avoid SSL verification issues.
        temp_bundle = os.environ.get("REQUESTS_CA_BUNDLE", None)
        if temp_bundle:
            os.environ["REQUESTS_CA_BUNDLE"] = ""

        yield "bundle altered"

        # Restore the REQUESTS_CA_BUNDLE environment variable if it was set.
        if temp_bundle:
            os.environ["REQUESTS_CA_BUNDLE"] = temp_bundle

        cleanup_paths(
            os.path.join(self.temp_dir, "google_sheet.csv"),
            os.path.join(self.temp_dir, "google_sheet.csv.preprocessed"),
            os.path.join(self.temp_dir, "google_sheet.csv.preprocessed.hash"),
        )

    def test_create_from_google_spreadsheet_check(
        self, alter_requests_bundle, workbench_user
    ):
        configuration = self.default_config
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)

        cmd = ["--config", config_file_path, "--check"]
        proc = run_workbench(cmd, cwd=self.workbench_dir)
        output = proc.stdout.strip()

        cleanup_paths(
            config_file_path,
            os.path.join(self.temp_dir, "rollback.csv"),
            os.path.join(self.temp_dir, "rollback.yml"),
        )

        assert re.search("Extracting CSV data from https://docs.google.com", output)
        assert re.search("Configuration and input data appear to be valid", output)
        assert re.search("OK, all 2 rows in the CSV file", output)

    def test_google_gid_1(self, alter_requests_bundle, workbench_user):
        configuration = self.default_config
        configuration["google_sheets_gid"] = 1867618389
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        proc = run_workbench(cmd, cwd=self.workbench_dir)
        output = proc.stdout.strip()
        cleanup_paths(config_file_path)

        assert re.search("OK, all 3 rows in the CSV file", output)

    def test_google_gid_2(self, alter_requests_bundle, workbench_user):
        configuration = self.default_config
        configuration["google_sheets_gid"] = 390347846
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        proc = run_workbench(cmd, cwd=self.workbench_dir)
        output = proc.stdout.strip()
        cleanup_paths(config_file_path)

        assert re.search("OK, all 5 rows in the CSV file", output)

    def test_google_gid_3(self, alter_requests_bundle, workbench_user):
        configuration = self.default_config
        configuration["google_sheets_gid"] = 953977578
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        proc = run_workbench(cmd, cwd=self.workbench_dir)
        output = proc.stdout.strip()
        cleanup_paths(config_file_path)

        assert re.search("OK, all 1 rows in the CSV file", output)


class TestUpdateCheck(WorkbenchTest):
    """Test workbench --check for an update action."""

    def test_update_check(self, workbench_user):
        configuration = {
            "task": "update",
            "host": WB_INTEGRATION_TEST_HOST,
            "secure_ssl_only": False,
            "input_csv": "update.csv",
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        proc = run_workbench(cmd, cwd=self.workbench_dir)
        output = proc.stdout.strip()
        try:
            assert re.search("Configuration and input data appear to be valid", output)
        finally:
            cleanup_paths(
                config_file_path,
                os.path.join(self.temp_dir, "update.csv.preprocessed"),
                os.path.join(self.temp_dir, "update.csv.preprocessed.hash"),
            )


class TestDeleteCheck(WorkbenchTest):
    """Test workbench --check for a delete action."""

    def test_delete_check(self, workbench_user):
        configuration = {
            "task": "delete",
            "host": WB_INTEGRATION_TEST_HOST,
            "secure_ssl_only": False,
            "input_csv": "delete.csv",
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        proc = run_workbench(cmd, cwd=self.workbench_dir)
        output = proc.stdout.strip()
        try:
            assert re.search("Configuration and input data appear to be valid", output)
        finally:
            cleanup_paths(
                config_file_path,
                os.path.join(self.temp_dir, "delete.csv.preprocessed"),
                os.path.join(self.temp_dir, "delete.csv.preprocessed.hash"),
            )


class TestAddMediaCheck(WorkbenchTest):
    """Test workbench --check for an add_media action."""

    def test_add_media_check(self, workbench_user):
        configuration = {
            "task": "add_media",
            "host": WB_INTEGRATION_TEST_HOST,
            "secure_ssl_only": False,
            "input_csv": "add_media.csv",
            "media_type": "file",
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        proc = run_workbench(cmd, cwd=self.workbench_dir)
        output = proc.stdout.strip()
        try:
            assert re.search("Configuration and input data appear to be valid", output)
        finally:
            cleanup_paths(
                config_file_path,
                os.path.join(self.temp_dir, "add_media.csv.preprocessed"),
                os.path.join(self.temp_dir, "add_media.csv.preprocessed.hash"),
            )


class TestCreateMaxNodeTitleLengthCheck(WorkbenchTest):
    """Test workbench --check for a create action with max node title length."""

    def test_for_too_long_titles(self, workbench_user):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/max_node_title_length_test",
            "input_csv": "create_max_node_title_length.csv",
            "nodes_only": True,
            "max_node_title_length": 30,
            "secure_ssl_only": False,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        proc = run_workbench(cmd, cwd=self.workbench_dir)
        output = proc.stdout.strip()
        try:
            assert re.search(
                'CSV field "title" in record with ID 03 contains a value that is longer .32 characters',
                output,
            )
            assert re.search(
                'CSV field "title" in record with ID 04 contains a value that is longer .34 characters',
                output,
            )
            assert re.search(
                'CSV field "title" in record with ID 05 contains a value that is longer .36 characters',
                output,
            )
        finally:
            cleanup_paths(
                config_file_path,
                os.path.join(configuration["input_dir"], "rollback.csv"),
                os.path.join(configuration["input_dir"], "rollback.yml"),
                os.path.join(
                    self.temp_dir, "create_max_node_title_length.csv.preprocessed"
                ),
                os.path.join(
                    self.temp_dir, "create_max_node_title_length.csv.preprocessed.hash"
                ),
            )


class TestUpdateWithMaxNodeTitleLengthCheck(WorkbenchTest):
    """Test workbench --check for an update action with max node title length."""

    @pytest.fixture(scope="function")
    def setup_nodes(self):
        # First, we create some nodes so we have the node IDs for the update CSV file. We are
        # reusing the CSV data used by the TestCreateWithMaxNodeTitleLength test class.
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/max_node_title_length_test",
            "input_csv": "create_max_node_title_length.csv",
            "nodes_only": True,
            "max_node_title_length": 30,
            "secure_ssl_only": False,
        }
        workbench_user = AdminUser()
        configuration = workbench_user.alter_configuration(configuration)
        create_config_file_path = self.write_config_and_get_path(configuration)

        create_cmd = ["--config", create_config_file_path]
        proc = run_workbench(create_cmd, cwd=self.workbench_dir)
        create_output = proc.stdout.strip()

        nids = collect_nids_from_create_output(create_output)

        assert len(nids) == 6

        # Now that we have our node IDs, we write out the CSV file used in --check.
        update_csv_file_path = os.path.join(
            self.tests_dir,
            "assets",
            "max_node_title_length_test",
            "update_max_node_title_length.csv",
        )
        update_csv_file_rows = list()
        test_titles = [
            "This title is 37 chars___________long",
            "This title is 39 chars_____________long",
            "This title is 29 _ chars long",
            "This title is 42 chars________________long",
            "This title is 44 chars__________________long",
            "This title is 28 chars long.",
        ]
        update_csv_file_rows.append("node_id,title")
        i = 0
        while i <= 5:
            update_csv_file_rows.append(f"{nids[i]},{test_titles[i]}")
            i = i + 1

        with tempfile.NamedTemporaryFile(
            mode="w+", delete=False, suffix="update_max_node_title_length.csv"
        ) as update_csv_file:
            update_csv_file.write("\n".join(update_csv_file_rows))
            update_csv_file_path = update_csv_file.name

        # Test runs here.
        yield {
            "update_csv_file_path": update_csv_file_path,
        }

        # Clean up -- Delete our test nodes we created.
        filtered_nids = list(set(nids))
        for nid in filtered_nids:
            quick_delete_cmd = [
                "--config",
                create_config_file_path,
                "--quick_delete_node",
                configuration["host"] + "/node/" + nid,
            ]
            run_workbench(quick_delete_cmd, cwd=self.workbench_dir)

        cleanup_paths(
            create_config_file_path,
            os.path.join(
                self.tests_dir,
                "assets",
                "max_node_title_length_test",
                "rollback.csv",
            ),
            os.path.join(
                self.tests_dir,
                "assets",
                "max_node_title_length_test",
                "rollback.yml",
            ),
            os.path.join(
                self.temp_dir, "create_max_node_title_length.csv.preprocessed"
            ),
            os.path.join(
                self.temp_dir, "create_max_node_title_length.csv.preprocessed.hash"
            ),
            os.path.join(
                self.temp_dir, "update_max_node_title_length.csv.preprocessed"
            ),
            os.path.join(
                self.temp_dir, "update_max_node_title_length.csv.preprocessed.hash"
            ),
        )

    def test_for_too_long_titles(self, setup_nodes, workbench_user):
        configuration = {
            "task": "update",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/max_node_title_length_test",
            "input_csv": setup_nodes["update_csv_file_path"],
            "max_node_title_length": 30,
            "secure_ssl_only": False,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)

        update_cmd = [
            "--config",
            config_file_path,
            "--check",
        ]

        proc = run_workbench(update_cmd, cwd=self.workbench_dir)
        check_output = proc.stdout.strip()
        cleanup_paths(config_file_path)

        assert re.search(
            r"contains a value that is longer \(37 characters\)", check_output
        )
        assert re.search(
            r"contains a value that is longer \(39 characters\)", check_output
        )
        assert re.search(
            r"contains a value that is longer \(42 characters\)", check_output
        )
        assert re.search(
            r"contains a value that is longer \(44 characters\)", check_output
        )


class TestTypedRelationBadRelatorCheck(WorkbenchTest):
    """Test workbench --check for a bad relator in typed relation fields."""

    def test_bad_relator_check_fail(self, workbench_user):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/typed_relation_test/input_data",
            "input_csv": "bad_typed_relation_fail.csv",
            "nodes_only": True,
            "secure_ssl_only": False,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        try:
            proc = run_workbench(cmd, cwd=self.workbench_dir, check=False)
            output = proc.stdout.strip()
            assert re.search(
                "does not use the structure required for typed relation fields", output
            )
        finally:
            cleanup_paths(
                config_file_path,
                os.path.join(self.temp_dir, "bad_typed_relation_fail.csv.preprocessed"),
                os.path.join(
                    self.temp_dir, "bad_typed_relation_fail.csv.preprocessed.hash"
                ),
                os.path.join(
                    self.tests_dir,
                    "assets",
                    "typed_relation_test",
                    "input_data",
                    "rollback.csv",
                ),
                os.path.join(
                    self.tests_dir,
                    "assets",
                    "typed_relation_test",
                    "input_data",
                    "rollback.yml",
                ),
            )


class TestTypedRelationBadUriCheck(WorkbenchTest):
    """Test workbench --check for a bad URI in typed relation fields."""

    def test_bad_uri_check_fail(self, workbench_user):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/typed_relation_test/input_data",
            "input_csv": "bad_uri_fail.csv",
            "nodes_only": True,
            "secure_ssl_only": False,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        try:
            proc = run_workbench(cmd, cwd=self.workbench_dir, check=False)
            output = proc.stdout.strip()
            assert re.search("example.com", output)
        finally:
            cleanup_paths(
                config_file_path,
                os.path.join(self.temp_dir, "bad_uri_fail.csv.preprocessed"),
                os.path.join(self.temp_dir, "bad_uri_fail.csv.preprocessed.hash"),
                os.path.join(
                    self.tests_dir,
                    "assets",
                    "typed_relation_test",
                    "input_data",
                    "rollback.csv",
                ),
                os.path.join(
                    self.tests_dir,
                    "assets",
                    "typed_relation_test",
                    "input_data",
                    "rollback.yml",
                ),
            )


class TestTypedRelationNewTypedRelationCheck(WorkbenchTest):
    """Test workbench --check for a new terms in a typed relation field."""

    def test_new_typed_relation_check(self, workbench_user):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/typed_relation_test/input_data",
            "input_csv": "new_typed_relation.csv",
            "nodes_only": True,
            "allow_adding_terms": True,
            "secure_ssl_only": False,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        try:
            proc = run_workbench(cmd, cwd=self.workbench_dir)
            output = proc.stdout.strip()
            assert re.search("new terms will be created as noted", output)
        finally:
            cleanup_paths(
                config_file_path,
                os.path.join(self.temp_dir, "new_typed_relation.csv.preprocessed"),
                os.path.join(self.temp_dir, "new_typed_relation.csv.preprocessed.hash"),
                os.path.join(
                    self.tests_dir,
                    "assets",
                    "typed_relation_test",
                    "input_data",
                    "rollback.csv",
                ),
                os.path.join(
                    self.tests_dir,
                    "assets",
                    "typed_relation_test",
                    "input_data",
                    "rollback.yml",
                ),
            )


class TestTypedRelationNoNamespaceCheck(WorkbenchTest):
    """Test workbench --check for a missing vocabulary namespace in typed relation fields."""

    def test_no_namespace_check_fail(self, workbench_user):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/typed_relation_test/input_data",
            "input_csv": "no_namespace.csv",
            "nodes_only": True,
            "allow_adding_terms": True,
            "secure_ssl_only": False,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        try:
            proc = run_workbench(cmd, cwd=self.workbench_dir, check=False)
            output = proc.stdout.strip()
            assert re.search("require a vocabulary namespace", output)
        finally:
            cleanup_paths(
                config_file_path,
                os.path.join(self.temp_dir, "no_namespace.csv.preprocessed"),
                os.path.join(self.temp_dir, "no_namespace.csv.preprocessed.hash"),
                os.path.join(
                    self.tests_dir,
                    "assets",
                    "typed_relation_test",
                    "input_data",
                    "rollback.csv",
                ),
                os.path.join(
                    self.tests_dir,
                    "assets",
                    "typed_relation_test",
                    "input_data",
                    "rollback.yml",
                ),
            )


class TestDelimiterCheck(WorkbenchTest):
    """Test workbench --check for a custom delimiter in the input CSV file."""

    def test_delimiter_check(self, workbench_user):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/delimiter_test",
            "media_type": "image",
            "input_csv": "metadata.tsv",
            "delimiter": "\t",
            "allow_missing_files": True,
            "exit_on_first_missing_file_during_check": False,
            "secure_ssl_only": False,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        try:
            proc = run_workbench(cmd, cwd=self.workbench_dir)
            output = proc.stdout.strip()
            assert re.search("input data appear to be valid", output)
        finally:
            cleanup_paths(
                config_file_path,
                os.path.join(self.temp_dir, "metadata.tsv.preprocessed"),
                os.path.join(self.temp_dir, "metadata.tsv.preprocessed.hash"),
                os.path.join(configuration["input_dir"], "rollback.csv"),
                os.path.join(configuration["input_dir"], "rollback.yml"),
            )


class TestGeolocationCheck(WorkbenchTest):
    """Test workbench --check for geolocation coordinates in the input CSV file."""

    def test_geolocation_check(self, workbench_user):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/geolocation_test/input_data",
            "input_csv": "bad_geocoorindates_fail.csv",
            "nodes_only": True,
            "secure_ssl_only": False,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        try:
            proc = run_workbench(cmd, cwd=self.workbench_dir, check=False)
            output = proc.stdout.strip()
            assert re.search(r"\+43\.45-123\.17", output)
        finally:
            cleanup_paths(
                config_file_path,
                os.path.join(self.temp_dir, "bad_geocoorindates_fail.csv.preprocessed"),
                os.path.join(
                    self.temp_dir, "bad_geocoorindates_fail.csv.preprocessed.hash"
                ),
                os.path.join(configuration["input_dir"], "rollback.csv"),
                os.path.join(configuration["input_dir"], "rollback.yml"),
            )


class TestHeaderColumnMismatchCheck(WorkbenchTest):
    """Test workbench --check for a header column mismatch in the input CSV file."""

    def test_header_column_mismatch_fail(self, workbench_user):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/header_column_mismatch_test",
            "nodes_only": True,
            "secure_ssl_only": False,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        try:
            proc = run_workbench(cmd, cwd=self.workbench_dir, check=False)
            output = proc.stdout.strip()
            assert re.search(
                "has a problem on row 2. There is a mismatch between the number of columns in the header row and the number of columns in the data row.",
                output,
            )
        finally:
            cleanup_paths(
                config_file_path,
                os.path.join(self.temp_dir, "metadata.csv.preprocessed"),
                os.path.join(self.temp_dir, "metadata.csv.preprocessed.hash"),
                os.path.join(
                    self.tests_dir,
                    "assets",
                    "header_column_mismatch_test",
                    "rollback.csv",
                ),
                os.path.join(
                    self.tests_dir,
                    "assets",
                    "header_column_mismatch_test",
                    "rollback.yml",
                ),
            )


class TestCreateWithFieldTemplatesCheck(WorkbenchTest):
    """Test workbench --check for a create action with CSV field templates."""

    def test_create_with_field_templates_check(self, workbench_user):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/create_with_field_templates_test",
            "nodes_only": True,
            "csv_field_templates": [
                {"field_rights": "This test is in the public domain."},
                {"field_description": "Testing CSV field templates."},
                {"field_model": "Image"},
            ],
            "secure_ssl_only": False,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        try:
            proc = run_workbench(cmd, cwd=self.workbench_dir, check=False)
            output = proc.stdout.strip()
            assert re.search(
                "all 3 rows in the CSV file have the same number of columns as there are headers .6.",
                output,
            )
        finally:
            cleanup_paths(
                config_file_path,
                os.path.join(self.temp_dir, "metadata.csv.preprocessed"),
                os.path.join(self.temp_dir, "metadata.csv.preprocessed.hash"),
                os.path.join(configuration["input_dir"], "rollback.csv"),
                os.path.join(configuration["input_dir"], "rollback.yml"),
            )


class TestTaxonomies(WorkbenchTest):
    """Test workbench --check for taxonomies creating new terms or checking for existing terms."""

    @pytest.fixture(scope="class")
    def taxonomy_setup(self):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "allow_adding_terms": True,
            "allow_missing_files": True,
            "input_dir": "tests/assets/taxonomies_test",
            "media_type": "image",
            "exit_on_first_missing_file_during_check": False,
            "secure_ssl_only": False,
        }
        workbench_user = AdminUser()
        configuration = workbench_user.alter_configuration(configuration)
        taxonomies_config_file_path = self.write_config_and_get_path(configuration)

        create_cmd = [
            "--config",
            taxonomies_config_file_path,
        ]

        proc = run_workbench(create_cmd, cwd=self.workbench_dir)
        create_output = proc.stdout

        # Write a file to the system's temp directory containing the node IDs of the
        # nodes created during this test so they can be deleted in tearDown().
        nids = collect_nids_from_create_output(create_output)

        yield configuration["host"]  # This when the test runs.

        # After the test runs, we clean up any terms we created in the genre taxonomy and
        # delete the nodes we created.
        requests.packages.urllib3.disable_warnings()
        # Delete all terms in the genre taxonomy created by these tests.
        terms_to_delete = [
            "XNewspapers",
            "XPostcards",
            "XCartoons",
            "XCertificates",
            "XPosters",
        ]
        for term_name in terms_to_delete:
            get_tid_url = (
                configuration["host"]
                + "/term_from_term_name?vocab=genre&name="
                + urllib.parse.quote(term_name.strip())
                + "&_format=json"
            )
            get_tid_response = requests.get(
                get_tid_url,
                auth=(configuration["username"], configuration["password"]),
                verify=False,
            )
            term_data = get_tid_response.json()
            if len(term_data):
                term_to_delete_tid = term_data[0]["tid"][0]["value"]
                delete_term_url = (
                    configuration["host"]
                    + "/taxonomy/term/"
                    + str(term_to_delete_tid)
                    + "?_format=json"
                )
                requests.delete(
                    delete_term_url,
                    auth=(configuration["username"], configuration["password"]),
                    verify=False,
                )

        for nid in nids:
            quick_delete_cmd = [
                "--config",
                taxonomies_config_file_path,
                "--quick_delete_node",
                configuration["host"] + "/node/" + nid,
            ]
            run_workbench(quick_delete_cmd, cwd=self.workbench_dir)

        cleanup_paths(
            taxonomies_config_file_path,
            os.path.join(self.temp_dir, "metadata.csv.preprocessed"),
            os.path.join(self.temp_dir, "metadata.csv.preprocessed.hash"),
            os.path.join(self.temp_dir, "term_id_not_in_taxonomy.csv.preprocessed"),
            os.path.join(
                self.temp_dir, "term_id_not_in_taxonomy.csv.preprocessed.hash"
            ),
            os.path.join(self.temp_dir, "term_name_not_in_taxonomy.csv.preprocessed"),
            os.path.join(
                self.temp_dir, "term_name_not_in_taxonomy.csv.preprocessed.hash"
            ),
            os.path.join(self.tests_dir, "assets", "taxonomies_test", "rollback.csv"),
            os.path.join(self.tests_dir, "assets", "taxonomies_test", "rollback.yml"),
        )

    def test_validate_term_names_exist(self, taxonomy_setup, workbench_user):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "allow_adding_terms": True,
            "allow_missing_files": True,
            "input_dir": "tests/assets/taxonomies_test",
            "media_type": "image",
            "exit_on_first_missing_file_during_check": False,
            "secure_ssl_only": False,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = [
            "--config",
            config_file_path,
            "--check",
        ]
        try:
            proc = run_workbench(cmd, cwd=self.workbench_dir)
            output = proc.stdout.strip()
            assert re.search(
                "term IDs/names in CSV file exist in their respective taxonomies",
                output,
            )
        finally:
            cleanup_paths(
                config_file_path,
                os.path.join(configuration["input_dir"], "rollback.csv"),
                os.path.join(configuration["input_dir"], "rollback.yml"),
            )

    def test_validate_term_name_does_not_exist(self, taxonomy_setup, workbench_user):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "allow_adding_terms": False,
            "allow_missing_files": True,
            "input_dir": "tests/assets/taxonomies_test",
            "input_csv": "term_name_not_in_taxonomy.csv",
            "media_type": "image",
            "secure_ssl_only": False,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = [
            "--config",
            config_file_path,
            "--check",
        ]
        try:
            proc = run_workbench(cmd, cwd=self.workbench_dir, check=False)
            stdout = proc.stdout.strip()
            assert re.search('"XPosters"', str(stdout))
        finally:
            cleanup_paths(
                config_file_path,
                os.path.join(configuration["input_dir"], "rollback.csv"),
                os.path.join(configuration["input_dir"], "rollback.yml"),
            )

    def test_validate_term_id_does_not_exist(self, taxonomy_setup, workbench_user):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "allow_adding_terms": False,
            "allow_missing_files": True,
            "input_dir": "tests/assets/taxonomies_test",
            "input_csv": "term_id_not_in_taxonomy.csv",
            "media_type": "image",
            "secure_ssl_only": False,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = [
            "--config",
            config_file_path,
            "--check",
        ]
        try:
            proc = run_workbench(cmd, cwd=self.workbench_dir, check=False)
            output = proc.stdout.strip()
            assert re.search("1000000", output)
        finally:
            cleanup_paths(
                config_file_path,
                os.path.join(configuration["input_dir"], "rollback.csv"),
                os.path.join(configuration["input_dir"], "rollback.yml"),
            )


class TestParentsPrecedeChildren(WorkbenchTest):
    """Test workbench --check for parents preceding children in the input CSV file."""

    def test_good_csv(self, workbench_user):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/parents_precede_children_test",
            "input_csv": "good.csv",
            "nodes_only": True,
            "secure_ssl_only": False,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        try:
            proc = run_workbench(cmd, cwd=self.workbench_dir)
            output = proc.stdout.strip()
            assert re.search("Configuration and input data appear to be valid", output)
        finally:
            cleanup_paths(
                config_file_path,
                os.path.join(self.temp_dir, "good.csv.preprocessed"),
                os.path.join(self.temp_dir, "good.csv.preprocessed.hash"),
                os.path.join(configuration["input_dir"], "rollback.csv"),
                os.path.join(configuration["input_dir"], "rollback.yml"),
            )

    def test_bad_csv(self, workbench_user):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/parents_precede_children_test",
            "input_csv": "bad.csv",
            "nodes_only": True,
            "secure_ssl_only": False,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        try:
            proc = run_workbench(cmd, cwd=self.workbench_dir, check=False)
            output = proc.stdout.strip()
            assert re.search('"c2p2" must come after', output)
        finally:
            cleanup_paths(
                config_file_path,
                os.path.join(self.temp_dir, "bad.csv.preprocessed"),
                os.path.join(self.temp_dir, "bad.csv.preprocessed.hash"),
                os.path.join(configuration["input_dir"], "rollback.csv"),
                os.path.join(configuration["input_dir"], "rollback.yml"),
            )


class TestCreateAllowMissingFiles(WorkbenchTest):
    """Test workbench --check for allow_missing_files configuration setting."""

    def test_false(self, workbench_user):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/allow_missing_files_test",
            "input_csv": "metadata_check.csv",
            "standalone_media_url": True,
            "log_file_path": "tests/assets/allow_missing_files_test/allow_missing_files_false.log",
            "secure_ssl_only": False,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        log_file_path = os.path.join(
            self.tests_dir,
            "assets",
            "allow_missing_files_test",
            "allow_missing_files_false.log",
        )
        try:
            proc = run_workbench(cmd, cwd=self.workbench_dir, check=False)
            output = proc.stdout.strip()
            assert re.search(
                'identified in CSV "file" column for row with ID "03" not found',
                output,
            )

            with open(log_file_path) as log_file_false:
                log_data_false = log_file_false.read()
            assert re.search('ID "03" not found', log_data_false)
        finally:
            cleanup_paths(
                config_file_path,
                log_file_path,
                os.path.join(self.temp_dir, "metadata_check.csv.preprocessed"),
                os.path.join(self.temp_dir, "metadata_check.csv.preprocessed.hash"),
                os.path.join(configuration["input_dir"], "rollback.csv"),
                os.path.join(configuration["input_dir"], "rollback.yml"),
            )

    def test_true(self, workbench_user):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/allow_missing_files_test",
            "input_csv": "metadata_check.csv",
            "standalone_media_url": True,
            "allow_missing_files": True,
            "log_file_path": "tests/assets/allow_missing_files_test/allow_missing_files_true.log",
            "secure_ssl_only": False,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        log_file_path = os.path.join(
            self.tests_dir,
            "assets",
            "allow_missing_files_test",
            "allow_missing_files_true.log",
        )
        try:
            proc = run_workbench(cmd, cwd=self.workbench_dir, check=False)
            output = proc.stdout.strip()
            assert re.search(
                'Warning: "allow_missing_files" configuration setting is set to "true", and CSV "file" column values',
                output,
            )

            with open(log_file_path) as log_file_true:
                log_data_true = log_file_true.read()

            assert re.search(
                'row with ID "06" not found or not accessible', log_data_true
            )
        finally:
            cleanup_paths(
                config_file_path,
                log_file_path,
                os.path.join(self.temp_dir, "metadata_check.csv.preprocessed"),
                os.path.join(self.temp_dir, "metadata_check.csv.preprocessed.hash"),
                os.path.join(configuration["input_dir"], "rollback.csv"),
                os.path.join(configuration["input_dir"], "rollback.yml"),
            )

    def test_false_with_soft_checks(self, workbench_user):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/allow_missing_files_test",
            "input_csv": "metadata_check.csv",
            "standalone_media_url": True,
            "perform_soft_checks": True,
            "log_file_path": "tests/assets/allow_missing_files_test/allow_missing_files_false_with_soft_checks.log",
            "secure_ssl_only": False,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        log_file_path = os.path.join(
            self.tests_dir,
            "assets",
            "allow_missing_files_test",
            "allow_missing_files_false_with_soft_checks.log",
        )
        try:
            proc = run_workbench(cmd, cwd=self.workbench_dir, check=False)
            output = proc.stdout.strip()
            assert re.search(
                'Warning: "perform_soft_checks" is enabled so you need to review your log for errors despite the "OK" reports above.',
                output,
            )

            with open(log_file_path) as log_file_false_with_soft_checks:
                log_file_false_with_soft_checks_data = (
                    log_file_false_with_soft_checks.read()
                )

            assert re.search(
                'row with ID "03" not found', log_file_false_with_soft_checks_data
            )
            assert re.search(
                'row with ID "06" not found or not accessible',
                log_file_false_with_soft_checks_data,
            )
        finally:
            cleanup_paths(
                config_file_path,
                log_file_path,
                os.path.join(self.temp_dir, "metadata_check.csv.preprocessed"),
                os.path.join(self.temp_dir, "metadata_check.csv.preprocessed.hash"),
                os.path.join(configuration["input_dir"], "rollback.csv"),
                os.path.join(configuration["input_dir"], "rollback.yml"),
            )


class TestCreateAllowMissingFilesWithAdditionalFiles(WorkbenchTest):
    """Test workbench --check for allow_missing_files configuration setting with additional files."""

    def test_false(self, workbench_user):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/allow_missing_files_test",
            "input_csv": "metadata_additional_files_check.csv",
            "standalone_media_url": True,
            "log_file_path": "tests/assets/allow_missing_files_test/additional_files_allow_missing_files_false.log",
            "additional_files": [{"tn": "http://pcdm.org/use#ThumbnailImage"}],
            "secure_ssl_only": False,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        log_file_path = os.path.join(
            self.tests_dir,
            "assets",
            "allow_missing_files_test",
            "additional_files_allow_missing_files_false.log",
        )
        try:
            proc = run_workbench(cmd, cwd=self.workbench_dir, check=False)
            output = proc.stdout.strip()
            assert re.search(
                'Additional file "https://islandora.io/xxxtttuuu.jpg" in CSV column "tn" in row with ID 005 not found',
                output,
            )

            with open(log_file_path) as log_file_false:
                log_data_false = log_file_false.read()
            assert re.search(
                'CSV row with ID 003 contains an empty value in its "tn" column',
                log_data_false,
            )
            assert re.search(
                'Additional file "https://islandora.io/xxxtttuuu.jpg" in CSV column "tn" in row with ID 005 not found or not accessible',
                log_data_false,
            )
        finally:
            cleanup_paths(
                config_file_path,
                log_file_path,
                os.path.join(
                    self.temp_dir,
                    "metadata_additional_files_check.csv.preprocessed",
                ),
                os.path.join(
                    self.temp_dir,
                    "metadata_additional_files_check.csv.preprocessed.hash",
                ),
                os.path.join(configuration["input_dir"], "rollback.csv"),
                os.path.join(configuration["input_dir"], "rollback.yml"),
            )

    def test_true(self, workbench_user):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/allow_missing_files_test",
            "input_csv": "metadata_additional_files_check.csv",
            "standalone_media_url": True,
            "log_file_path": "tests/assets/allow_missing_files_test/additional_files_allow_missing_files_true.log",
            "additional_files": [{"tn": "http://pcdm.org/use#ThumbnailImage"}],
            "allow_missing_files": True,
            "secure_ssl_only": False,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        proc = run_workbench(cmd, cwd=self.workbench_dir)
        output = proc.stdout.strip()
        log_file_path = os.path.join(
            self.tests_dir,
            "assets",
            "allow_missing_files_test",
            "additional_files_allow_missing_files_true.log",
        )
        try:
            assert re.search(
                '"allow_missing_files" configuration setting is set to "true", and "additional_files" CSV columns',
                output,
            )

            with open(log_file_path) as log_file_true:
                log_data_true = log_file_true.read()

            assert re.search(
                'Additional file "additional_files_2_tn.jpg" in CSV column "tn" in row with ID 002 not found',
                log_data_true,
            )
            assert re.search(
                'Additional file "https://islandora.io/xxxtttuuu.jpg" in CSV column "tn" in row with ID 005 not found',
                log_data_true,
            )
        finally:
            cleanup_paths(
                config_file_path,
                log_file_path,
                os.path.join(
                    self.temp_dir,
                    "metadata_additional_files_check.csv.preprocessed",
                ),
                os.path.join(
                    self.temp_dir,
                    "metadata_additional_files_check.csv.preprocessed.hash",
                ),
                os.path.join(configuration["input_dir"], "rollback.csv"),
                os.path.join(configuration["input_dir"], "rollback.yml"),
            )

    def test_false_with_soft_checks(self, workbench_user):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/allow_missing_files_test",
            "input_csv": "metadata_additional_files_check.csv",
            "standalone_media_url": True,
            "log_file_path": "tests/assets/allow_missing_files_test/additional_files_allow_missing_files_false_with_soft_checks.log",
            "additional_files": [{"tn": "http://pcdm.org/use#ThumbnailImage"}],
            "perform_soft_checks": True,
            "secure_ssl_only": False,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        proc = run_workbench(cmd, cwd=self.workbench_dir)
        output = proc.stdout.strip()
        assert re.search(
            'Warning: "perform_soft_checks" is enabled so you need to review your log for errors despite the "OK" reports above.',
            output,
        )

        log_file_path = os.path.join(
            self.tests_dir,
            "assets",
            "allow_missing_files_test",
            "additional_files_allow_missing_files_false_with_soft_checks.log",
        )
        with open(log_file_path) as log_file_false_with_soft_checks:
            log_file_false_with_soft_checks_data = (
                log_file_false_with_soft_checks.read()
            )
        try:
            assert re.search(
                'Additional file "additional_files_2_tn.jpg" in CSV column "tn" in row with ID 002 not found',
                log_file_false_with_soft_checks_data,
            )
            assert re.search(
                ", no problems found", log_file_false_with_soft_checks_data
            )
        finally:
            cleanup_paths(
                config_file_path,
                log_file_path,
                os.path.join(
                    self.temp_dir,
                    "metadata_additional_files_check.csv.preprocessed",
                ),
                os.path.join(
                    self.temp_dir,
                    "metadata_additional_files_check.csv.preprocessed.hash",
                ),
                os.path.join(configuration["input_dir"], "rollback.csv"),
                os.path.join(configuration["input_dir"], "rollback.yml"),
            )


class TestAddMediaAllowMissingFiles(WorkbenchTest):
    """Test workbench --check for allow_missing_files configuration setting with add_media task."""

    @pytest.fixture(scope="function")
    def setup_nodes(self):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/allow_missing_files_test",
            "input_csv": "add_media_create_nodes.csv",
            "standalone_media_url": True,
            "allow_missing_files": True,
            "log_file_path": "tests/assets/allow_missing_files_test/add_media_create_nodes.log",
            "secure_ssl_only": False,
        }
        workbench_user = AdminUser()
        configuration = workbench_user.alter_configuration(configuration)
        create_config_file_path = self.write_config_and_get_path(configuration)
        create_log_file_path = os.path.join(
            self.tests_dir,
            "assets",
            "allow_missing_files_test",
            "add_media_create_nodes.log",
        )
        create_cmd = [
            "--config",
            create_config_file_path,
        ]
        proc = run_workbench(create_cmd, cwd=self.workbench_dir)
        create_output = proc.stdout.strip()
        nids = collect_nids_from_create_output(create_output)

        add_media_csv_template_file_path = os.path.join(
            self.tests_dir,
            "assets",
            "allow_missing_files_test",
            "add_media.csv.template",
        )
        # Insert their node IDs in the input CSV file. First, open the CSV template.
        with open(add_media_csv_template_file_path) as csv_template:
            csv_template_lines = csv_template.readlines()

        # Then add a node ID to the start of each line from the template
        # and write out an add_media input CSV file.
        template_line_index = 0
        with tempfile.NamedTemporaryFile(
            mode="w+", delete=False, suffix="add_media.csv"
        ) as add_media_csv:
            # Use a real temp file to store generated data.
            add_media_csv_file_path = os.path.join(self.temp_dir, add_media_csv.name)
            # The first line in the output CSV is the headers from the template.
            add_media_csv.write(csv_template_lines[template_line_index])
            # The subsequent lines should each start with a node ID from.
            for node_id in nids:
                template_line_index = template_line_index + 1
                add_media_csv.write(
                    f"{node_id}{csv_template_lines[template_line_index]}"
                )

        # This is where the test runs.
        yield {"add_media_csv_file_path": add_media_csv_file_path}

        # After the test runs, we clean up any nodes we created.
        for nid in nids:
            quick_delete_cmd = [
                "--config",
                create_config_file_path,
                "--quick_delete_node",
                configuration["host"] + "/node/" + nid,
            ]
            run_workbench(quick_delete_cmd, cwd=self.workbench_dir)

        cleanup_paths(
            create_config_file_path,
            add_media_csv_file_path,
            os.path.join(
                self.tests_dir,
                "assets",
                "allow_missing_files_test",
                "rollback.csv",
            ),
            os.path.join(
                self.tests_dir,
                "assets",
                "allow_missing_files_test",
                "rollback.yml",
            ),
            os.path.join(self.temp_dir, "add_media_create_nodes.csv.preprocessed"),
            os.path.join(self.temp_dir, "add_media_create_nodes.csv.preprocessed.hash"),
            os.path.join(self.temp_dir, "add_media.csv.preprocessed"),
            os.path.join(self.temp_dir, "add_media.csv.preprocessed.hash"),
            os.path.join(self.temp_dir, "metadata_check.csv.preprocessed"),
            os.path.join(self.temp_dir, "metadata_check.csv.preprocessed.hash"),
            create_log_file_path,
        )

    def test_false(self, setup_nodes, workbench_user):
        configuration = {
            "task": "add_media",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/allow_missing_files_test",
            "input_csv": setup_nodes["add_media_csv_file_path"],
            "standalone_media_url": True,
            "log_file_path": "tests/assets/allow_missing_files_test/add_media_allow_missing_files_false.log",
            "media_use_tid": "http://pcdm.org/use#Transcript",
            "secure_ssl_only": False,
            "media_type": "file",
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        proc = run_workbench(cmd, cwd=self.workbench_dir, check=False)
        output = proc.stdout.strip()
        log_file_path = os.path.join(
            self.tests_dir,
            "assets",
            "allow_missing_files_test",
            "add_media_allow_missing_files_false.log",
        )
        try:
            assert re.search(
                r'File ".*missing_transcript.txt" identified in CSV "file" column for row \(\d+\) with ID .* not found',
                output,
            )

            with open(log_file_path) as log_file_false:
                log_data_false = log_file_false.read()

            assert re.search(
                r'CSV row \(\d+\) with ID .* contains an empty "file" value',
                log_data_false,
            )
            assert re.search(
                r'File ".*missing_transcript.txt" identified in CSV "file" column for row \(\d+\) with ID .* not found',
                log_data_false,
            )
        finally:
            preprocessed_path = os.path.join(
                self.temp_dir, setup_nodes["add_media_csv_file_path"] + ".preprocessed"
            )
            cleanup_paths(
                config_file_path,
                log_file_path,
                preprocessed_path,
                preprocessed_path + ".hash",
            )

    def test_true(self, setup_nodes, workbench_user):
        configuration = {
            "task": "add_media",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/allow_missing_files_test",
            "input_csv": setup_nodes["add_media_csv_file_path"],
            "standalone_media_url": True,
            "log_file_path": "tests/assets/allow_missing_files_test/add_media_allow_missing_files_true.log",
            "media_use_tid": "http://pcdm.org/use#Transcript",
            "allow_missing_files": True,
            "secure_ssl_only": False,
            "media_type": "file",
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        proc = run_workbench(cmd, cwd=self.workbench_dir)
        output = proc.stdout.strip()

        log_file_path = os.path.join(
            self.tests_dir,
            "assets",
            "allow_missing_files_test",
            "add_media_allow_missing_files_true.log",
        )
        try:
            assert re.search(
                'Warning: "allow_missing_files" configuration setting is set to "true", and CSV "file" column values containing missing',
                output,
            )

            with open(log_file_path) as log_file_true:
                log_data_true = log_file_true.read()
            assert re.search(
                r'CSV row \(\d+\) with ID .* contains an empty "file" value',
                log_data_true,
            )
            assert re.search(r"INFO - .*no problems found", log_data_true)
        finally:
            preprocessed_path = os.path.join(
                self.temp_dir, setup_nodes["add_media_csv_file_path"] + ".preprocessed"
            )
            cleanup_paths(
                config_file_path,
                log_file_path,
                preprocessed_path,
                preprocessed_path + ".hash",
            )

    def test_false_with_soft_checks(self, setup_nodes, workbench_user):
        configuration = {
            "task": "add_media",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/allow_missing_files_test",
            "input_csv": setup_nodes["add_media_csv_file_path"],
            "standalone_media_url": True,
            "log_file_path": "tests/assets/allow_missing_files_test/add_media_allow_missing_files_false_with_soft_checks.log",
            "media_use_tid": "http://pcdm.org/use#Transcript",
            "perform_soft_checks": True,
            "secure_ssl_only": False,
            "media_type": "file",
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        proc = run_workbench(cmd, cwd=self.workbench_dir)
        output = proc.stdout.strip()

        log_file_path = os.path.join(
            self.tests_dir,
            "assets",
            "allow_missing_files_test",
            "add_media_allow_missing_files_false_with_soft_checks.log",
        )
        try:
            assert re.search(
                'Warning: "perform_soft_checks" is enabled so you need to review your log for errors despite the "OK" reports above.',
                output,
            )
            assert re.search("Configuration and input data appear to be valid", output)

            with open(log_file_path) as log_file_false_with_soft_checks:
                log_file_false_with_soft_checks_data = (
                    log_file_false_with_soft_checks.read()
                )
            assert re.search(
                r'CSV row \(\d+\) with ID .* contains an empty "file" value',
                log_file_false_with_soft_checks_data,
            )
            assert re.search(
                r'File ".*missing_transcript.txt" identified in CSV "file" column for row \(\d+\) with ID .* not found',
                log_file_false_with_soft_checks_data,
            )
            assert re.search(
                r"INFO - .*no problems found", log_file_false_with_soft_checks_data
            )
        finally:
            preprocessed_path = os.path.join(
                self.temp_dir, setup_nodes["add_media_csv_file_path"] + ".preprocessed"
            )
            cleanup_paths(
                config_file_path,
                log_file_path,
                preprocessed_path,
                preprocessed_path + ".hash",
            )


class TestAddMediaAllowMissingWithAdditionalFiles(WorkbenchTest):
    """Test workbench --check for allow_missing_files configuration setting with add_media task and additional files."""

    @pytest.fixture(scope="function")
    def setup_nodes(self):
        # Create nodes to use in add_media task.
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/allow_missing_files_test",
            "input_csv": "add_media_create_nodes.csv",
            "standalone_media_url": True,
            "allow_missing_files": True,
            "log_file_path": "tests/assets/allow_missing_files_test/add_media_create_nodes.log",
            "secure_ssl_only": False,
        }
        workbench_user = AdminUser()
        configuration = workbench_user.alter_configuration(configuration)
        create_config_file_path = self.write_config_and_get_path(configuration)

        create_log_file_path = os.path.join(
            self.tests_dir,
            "assets",
            "allow_missing_files_test",
            "add_media_create_nodes.log",
        )

        create_cmd = [
            "--config",
            create_config_file_path,
        ]
        create_proc = run_workbench(create_cmd, cwd=self.workbench_dir, check=False)
        create_output = create_proc.stdout.strip()

        nids = collect_nids_from_create_output(create_output)

        add_media_csv_template_file_path = os.path.join(
            self.tests_dir,
            "assets",
            "allow_missing_files_test",
            "add_media_additional_files.csv.template",
        )
        # Insert their node IDs in the `add_media` input CSV file. First, open the CSV template.
        with open(add_media_csv_template_file_path) as csv_template:
            csv_template_lines = csv_template.readlines()

        # Then add a node ID to the start of each line from the template
        # and write out an add_media input CSV file.
        template_line_index = 0
        with tempfile.NamedTemporaryFile(
            mode="w+", delete=False, suffix="_add_media_additional_files.csv"
        ) as add_media_csv:
            # Use a tempfile in a temporary directory to avoid putting files in our current directory.
            add_media_additional_files_csv_path = os.path.join(
                self.temp_dir, add_media_csv.name
            )
            # The first line in the output CSV is the headers from the template.
            add_media_csv.write(csv_template_lines[template_line_index])
            # The subsequent lines should each start with a node ID from.
            for node_id in nids:
                template_line_index = template_line_index + 1
                add_media_csv.write(
                    f"{node_id}{csv_template_lines[template_line_index]}"
                )

        yield {
            "add_media_additional_files_csv_path": add_media_additional_files_csv_path
        }  # This is where the test runs.

        # Delete the nodes created in setUp.
        for nid in nids:
            quick_delete_cmd = [
                "--config",
                create_config_file_path,
                "--quick_delete_node",
                configuration["host"] + "/node/" + nid,
            ]
            run_workbench(quick_delete_cmd, cwd=self.workbench_dir)

        cleanup_paths(
            create_config_file_path,
            add_media_additional_files_csv_path,
            create_log_file_path,
            os.path.join(self.temp_dir, "add_media_create_nodes.csv.preprocessed"),
            os.path.join(self.temp_dir, "add_media_create_nodes.csv.preprocessed.hash"),
            os.path.join(self.temp_dir, "add_media_additional_files.csv.preprocessed"),
            os.path.join(
                self.temp_dir, "add_media_additional_files.csv.preprocessed.hash"
            ),
            os.path.join(
                self.tests_dir,
                "assets",
                "allow_missing_files_test",
                "rollback.csv",
            ),
            os.path.join(
                self.tests_dir,
                "assets",
                "allow_missing_files_test",
                "rollback.yml",
            ),
        )

    def test_false(self, setup_nodes, workbench_user):
        configuration = {
            "task": "add_media",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/allow_missing_files_test",
            "input_csv": setup_nodes["add_media_additional_files_csv_path"],
            "standalone_media_url": True,
            "log_file_path": "tests/assets/allow_missing_files_test/add_media_additional_files_allow_missing_files_false.log",
            "additional_files": [
                {"preservation": "http://pcdm.org/use#PreservationMasterFile"},
                {"transcript": "http://pcdm.org/use#Transcript"},
            ],
            "secure_ssl_only": False,
            "media_type": "file",
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        proc = run_workbench(cmd, cwd=self.workbench_dir, check=False)
        output = proc.stdout.strip()

        log_file_path = os.path.join(
            self.tests_dir,
            "assets",
            "allow_missing_files_test",
            "add_media_additional_files_allow_missing_files_false.log",
        )

        try:
            assert re.search(
                r'Additional file "add_media_transcript_x.txt" in CSV column "transcript" in row \(\d+\) with ID .* not found',
                output,
            )

            with open(log_file_path) as log_file_false:
                log_data_false = log_file_false.read()
            assert re.search(
                r'CSV row \(\d+\) with ID .* contains an empty "file" value',
                log_data_false,
            )
            assert re.search(
                r'CSV row \(\d+\) with ID .* contains an empty value in its "preservation" column',
                log_data_false,
            )
            assert re.search(
                r'Additional file "add_media_transcript_x.txt" in CSV column "transcript" in row \(\d+\) with ID .* not found',
                log_data_false,
            )
        finally:
            preprocessed_path = os.path.join(
                self.temp_dir,
                os.path.basename(setup_nodes["add_media_additional_files_csv_path"])
                + ".preprocessed",
            )
            cleanup_paths(
                config_file_path,
                log_file_path,
                preprocessed_path,
                preprocessed_path + ".hash",
            )

    def test_true(self, setup_nodes, workbench_user):
        configuration = {
            "task": "add_media",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/allow_missing_files_test",
            "input_csv": setup_nodes["add_media_additional_files_csv_path"],
            "standalone_media_url": True,
            "log_file_path": "tests/assets/allow_missing_files_test/add_media_additional_files_allow_missing_files_true.log",
            "additional_files": [
                {"preservation": "http://pcdm.org/use#PreservationMasterFile"},
                {"transcript": "http://pcdm.org/use#Transcript"},
            ],
            "allow_missing_files": True,
            "secure_ssl_only": False,
            "media_type": "file",
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        proc = run_workbench(cmd, cwd=self.workbench_dir)
        output = proc.stdout.strip()

        log_file_path = os.path.join(
            self.tests_dir,
            "assets",
            "allow_missing_files_test",
            "add_media_additional_files_allow_missing_files_true.log",
        )
        try:
            assert re.search(
                'Warning: "allow_missing_files" configuration setting is set to "true", and "additional_files" CSV columns containing missing',
                output,
            )

            with open(log_file_path) as log_file_true:
                log_data_true = log_file_true.read()
            assert re.search(
                r'CSV row \(\d+\) with ID .* contains an empty "file" value',
                log_data_true,
            )
            assert re.search(
                r'CSV row \(\d+\) with ID .* contains an empty value in its "preservation" column',
                log_data_true,
            )
            assert re.search("INFO - .*no problems found", log_data_true)
        finally:
            preprocessed_path = os.path.join(
                self.temp_dir,
                os.path.basename(setup_nodes["add_media_additional_files_csv_path"])
                + ".preprocessed",
            )
            cleanup_paths(
                config_file_path,
                log_file_path,
                preprocessed_path,
                preprocessed_path + ".hash",
            )

    def test_false_with_soft_checks(self, setup_nodes, workbench_user):
        configuration = {
            "task": "add_media",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/allow_missing_files_test",
            "input_csv": setup_nodes["add_media_additional_files_csv_path"],
            "standalone_media_url": True,
            "log_file_path": "tests/assets/allow_missing_files_test/add_media_additional_files_allow_missing_files_false_with_soft_checks.log",
            "additional_files": [
                {"preservation": "http://pcdm.org/use#PreservationMasterFile"},
                {"transcript": "http://pcdm.org/use#Transcript"},
            ],
            "secure_ssl_only": False,
            "perform_soft_checks": True,
            "media_type": "file",
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path, "--check"]
        proc = run_workbench(cmd, cwd=self.workbench_dir)
        output = proc.stdout.strip()

        log_file_path = os.path.join(
            self.tests_dir,
            "assets",
            "allow_missing_files_test",
            "add_media_additional_files_allow_missing_files_false_with_soft_checks.log",
        )
        try:
            assert re.search(
                'Warning: "perform_soft_checks" is enabled so you need to review your log for errors despite the "OK" reports above.',
                output,
            )
            assert re.search("Configuration and input data appear to be valid", output)

            with open(log_file_path) as log_file_false_with_soft_checks:
                log_file_false_with_soft_checks_data = (
                    log_file_false_with_soft_checks.read()
                )
            assert re.search(
                r'CSV row \(\d+\) with ID .* contains an empty "file" value',
                log_file_false_with_soft_checks_data,
            )
            assert re.search(
                r'CSV row \(\d+\) with ID .* contains an empty value in its "preservation" column',
                log_file_false_with_soft_checks_data,
            )
            assert re.search(
                r'Additional file "add_media_transcript_x.txt" in CSV column "transcript" in row \(\d+\) with ID .* not found',
                log_file_false_with_soft_checks_data,
            )
            assert re.search(
                "INFO - .*no problems found", log_file_false_with_soft_checks_data
            )
        finally:
            preprocessed_path = os.path.join(
                self.temp_dir,
                os.path.basename(setup_nodes["add_media_additional_files_csv_path"])
                + ".preprocessed",
            )
            cleanup_paths(
                config_file_path,
                log_file_path,
                preprocessed_path,
                preprocessed_path + ".hash",
            )


@unittest.skipIf(
    "GITHUB_ACTIONS" in os.environ,
    "Passes when tests locally run but not in Github workflows.",
)
class TestCommentedCsvs(WorkbenchTest):
    """Test workbench --check for commented CSV files."""

    def test_commented_csv(self, workbench_user):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/commented_csvs_test",
            "nodes_only": True,
            "secure_ssl_only": False,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path_1 = self.write_config_and_get_path(configuration)
        cmd = ["--config", config_file_path_1, "--check"]
        proc = run_workbench(cmd, cwd=self.workbench_dir)
        output = proc.stdout.strip()

        temp_bundle = None
        config_file_path_2 = ""
        config_file_path_3 = ""
        try:
            assert re.search("all 3 rows in the CSV file", output)
            cleanup_paths(os.path.join(self.temp_dir, "metadata.csv.preprocessed"))

            configuration["input_csv"] = "test_excel_file_commented_row.xlsx"
            config_file_path_2 = self.write_config_and_get_path(configuration)
            cmd = ["--config", config_file_path_2, "--check"]
            proc = run_workbench(cmd, cwd=self.workbench_dir)
            output = proc.stdout.strip()
            assert re.search("all 4 rows in the CSV file", output)

            configuration["input_csv"] = (
                "https://docs.google.com/spreadsheets/d/13Mw7gtBy1A3ZhYEAlBzmkswIdaZvX18xoRBxfbgxqWc/edit#gid=0"
            )
            configuration["google_sheets_gid"] = 2133768507
            config_file_path_3 = self.write_config_and_get_path(configuration)

            temp_bundle = os.environ.get("REQUESTS_CA_BUNDLE", None)
            if temp_bundle is not None:
                os.environ["REQUESTS_CA_BUNDLE"] = ""
            cmd = ["--config", config_file_path_3, "--check"]
            proc = run_workbench(cmd, cwd=self.workbench_dir)
            output = proc.stdout.strip()
            assert re.search("all 5 rows in the CSV file", output)
        finally:
            if temp_bundle is not None:
                os.environ["REQUESTS_CA_BUNDLE"] = temp_bundle
            cleanup_paths(
                config_file_path_1,
                config_file_path_2,
                config_file_path_3,
                os.path.join(self.temp_dir, "excel.csv"),
                os.path.join(self.temp_dir, "excel.csv.preprocessed"),
                os.path.join(self.temp_dir, "excel.csv.preprocessed.hash"),
                os.path.join(self.temp_dir, "google_sheet.csv.preprocessed"),
                os.path.join(self.temp_dir, "google_sheet.csv.preprocessed.hash"),
                os.path.join(
                    self.tests_dir,
                    "assets",
                    "commented_csvs_test",
                    "google_sheet.csv",
                ),
                os.path.join(configuration["input_dir"], "rollback.csv"),
                os.path.join(configuration["input_dir"], "rollback.yml"),
            )


class TestCsvRowFilters(WorkbenchTest):
    """Test workbench --check for csv_row_filters configuration setting."""

    def test_update_check(self, workbench_user):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_csv": "csv_row_filters_test.csv",
            "nodes_only": True,
            "input_dir": "tests/assets/csv_row_filters_test",
            "secure_ssl_only": False,
            "csv_row_filters": [
                "field_model:isnot:Digital document",
                "field_edtf_date:is:2020-01-01",
                "field_edtf_date:is:2000",
            ],
            "temp_dir": self.temp_dir,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)

        preprocessed_csv_file_path = os.path.join(
            self.temp_dir, "csv_row_filters_test.csv.preprocessed"
        )

        cmd = ["--config", config_file_path, "--check"]
        run_workbench(cmd, cwd=self.workbench_dir)

        with open(preprocessed_csv_file_path, "r") as file:
            csv_rows = file.readlines()

        try:
            assert len(csv_rows) == 3
            assert (
                csv_rows[1].strip()
                == ",issue_812_001,Issue 812 item 1,Image,2020-01-01"
            )
            assert (
                csv_rows[2].strip()
                == "noo.jpg,issue_812_003,Issue 812 item 3,Binary,1999-01-01|2000"
            )
        finally:
            cleanup_paths(
                preprocessed_csv_file_path,
                f"{preprocessed_csv_file_path}.hash",
                config_file_path,
                os.path.join(configuration["input_dir"], "rollback.csv"),
                os.path.join(configuration["input_dir"], "rollback.yml"),
            )

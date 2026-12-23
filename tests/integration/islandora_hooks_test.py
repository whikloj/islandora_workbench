"""unittest tests that require a live Drupal at https://islandora.io. In most cases, the host URL,
credentials, etc. are in a configuration file referenced in the test.

This test file contains tests for Workbench's hooks. Files islandora_test.py, islandora_paged_content_test.py,
and islandora_tests_checks.py also contain tests that interact with an Islandora instance.
"""

import sys
import os
import tempfile

import pytest

from islandora_workbench import external_scripts
from islandora_workbench.data_io.csv import csv_process

from tests.workbench_test_class import (
    WorkbenchTest,
    collect_nids_from_create_output,
    cleanup_paths,
    WB_INTEGRATION_TEST_HOST,
    run_workbench,
)


class TestExecuteBootstrapScript(WorkbenchTest):

    @pytest.fixture
    def setup_nodes(self, workbench_user):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "media_type": "document",
            "secure_ssl_only": False,
        }

        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        configuration["config_file_path"] = config_file_path

        script_path = os.path.join(
            self.tests_dir, "assets", "execute_bootstrap_script_test", "script.py"
        )
        yield {
            "config_file_path": config_file_path,
            "script_path": script_path,
            "configuration": configuration,
        }

        cleanup_paths(
            config_file_path,
        )

    def test_execute_python_script(self, setup_nodes):

        config = setup_nodes["configuration"]
        config["show_bootstrap_script_output"] = False
        output, return_code = external_scripts.execute_bootstrap_script(
            config, setup_nodes["script_path"]
        )
        assert output.strip() == "Hello"

    def test_execute_python_script_multi_token_interpreter(self, setup_nodes):
        """A script registered with a multi-token interpreter prefix (e.g. "uv run python
        script.py") must not raise ValueError: too many values to unpack."""

        config = setup_nodes["configuration"]
        config["show_bootstrap_script_output"] = False
        # 3 tokens: interpreter + flag + script.
        command = f"{sys.executable} -u {setup_nodes['script_path']}"
        output, return_code = external_scripts.execute_bootstrap_script(config, command)
        assert output.strip() == "Hello"


class TestExecutePreprocessorScript:

    def test_preprocessor_script_single_field_value(self):
        dir_path = os.path.dirname(os.path.realpath(__file__))
        script_path = os.path.join(
            dir_path, "..", "assets", "preprocess_field_data", "script.py"
        )
        config = {"subdelimiter": "|", "config_file_path": ""}
        output, return_code = csv_process.preprocessor_scripts_field_data(
            config, "hello", script_path
        )
        assert output.strip() == "HELLO"

    def test_preprocessor_script_multi_token_interpreter(self):
        """A preprocessor registered with a multi-token interpreter prefix must run the
        script intact rather than dropping the leading tokens."""
        dir_path = os.path.dirname(os.path.realpath(__file__))
        script_path = os.path.join(
            dir_path, "..", "assets", "preprocess_field_data", "script.py"
        )
        config = {"subdelimiter": "|", "config_file_path": ""}
        command = f"{sys.executable} -u {script_path}"
        output, return_code = csv_process.preprocessor_scripts_field_data(
            config, "hello", command
        )
        assert output.strip() == "HELLO"

    def test_preprocessor_script_multiple_field_value(self):
        dir_path = os.path.dirname(os.path.realpath(__file__))
        script_path = os.path.join(
            dir_path, "..", "assets", "preprocess_field_data", "script.py"
        )
        config = {"subdelimiter": "|", "config_file_path": ""}
        output, return_code = csv_process.preprocessor_scripts_field_data(
            config, "hello|there", script_path
        )
        assert output.strip() == "HELLO|THERE"


class TestExecutePostActionEntityScript(WorkbenchTest):
    """Note: Only tests for creating nodes."""

    def test_post_task_entity_script(self, workbench_user):
        configuration = {
            "task": "create",
            "host": WB_INTEGRATION_TEST_HOST,
            "input_dir": "tests/assets/execute_post_action_entity_script_test",
            "nodes_only": True,
            "node_post_create": [
                "tests/assets/execute_post_action_entity_script_test/script.py"
            ],
            "secure_ssl_only": False,
        }
        configuration = workbench_user.alter_configuration(configuration)
        config_file_path = self.write_config_and_get_path(configuration)
        create_cmd = ["--config", config_file_path]
        proc = run_workbench(create_cmd, cwd=self.workbench_dir)
        create_output = proc.stdout.strip()
        nids = collect_nids_from_create_output(create_output)

        # The post-action script writes the file containing the titles of the nodes just created.
        output_file_path = os.path.join(
            tempfile.gettempdir(), "execute_post_action_entity_script.dat"
        )
        with open(output_file_path, "r") as lines:
            titles = lines.readlines()
        try:
            assert titles[0].strip() == "First title"
            assert titles[1].strip() == "Second title"
        finally:

            for nid in nids:
                quick_delete_cmd = [
                    "--config",
                    config_file_path,
                    "--quick_delete_node",
                    "https://islandora.io/node/" + nid,
                ]
                run_workbench(quick_delete_cmd, cwd=self.workbench_dir)

            cleanup_paths(
                config_file_path,
                output_file_path,
                os.path.join(
                    self.tests_dir,
                    "assets",
                    "execute_post_action_entity_script_test",
                    "rollback.csv",
                ),
                os.path.join(
                    self.tests_dir,
                    "assets",
                    "execute_post_action_entity_script_test",
                    "rollback.yml",
                ),
                os.path.join(self.temp_dir, "metadata.csv.preprocessed"),
            )

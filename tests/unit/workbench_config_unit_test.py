import os
import unittest
from unittest.mock import patch
import argparse

import pytest

from islandora_workbench.config import WorkbenchConfig
from islandora_workbench.exceptions import WorkbenchException


class TestWorkbenchConfig:

    @pytest.fixture(autouse=True)
    def setup(self) -> None:
        parser = argparse.ArgumentParser()
        parser.add_argument(
            "--config", required=True, help="Configuration file to use."
        )
        parser.add_argument(
            "--check",
            help="Check input data and exit without creating/updating/etc.",
            action="store_true",
        )
        parser.add_argument(
            "--get_csv_template",
            help="Generate a CSV template using the specified configuration file.",
            action="store_true",
        )
        parser.add_argument(
            "--quick_delete_node",
            help="Delete the node (and all attached media) identified by the URL).",
        )
        parser.add_argument(
            "--quick_delete_media",
            help="Delete the media (and attached file) identified by the URL).",
        )
        parser.add_argument(
            "--contactsheet", help="Generate a contact sheet.", action="store_true"
        )
        parser.add_argument(
            "--version", action="version", version="Islandora Workbench 0.0.0"
        )
        self.parser = parser
        self.tests_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def test_init_path_check_invalid_file(self, caplog):
        test_file_name = "/file/does/not/exist.yml"

        args = self.parser.parse_args(["--config", test_file_name])

        with (
            pytest.raises(WorkbenchException) as exit_return
        ):

            WorkbenchConfig(args)

            error_message = 'Error: Configuration file "' + test_file_name + '" not found.'
            assert exit_return.value == error_message
            assert len(caplog.records) == 1
            assert caplog.records[0].levelname == "ERROR"
            assert caplog.records[0].message == error_message


    def test_init_path_check_valid_file(self, caplog):
        test_file_name =  f"{self.tests_dir}/assets/execute_bootstrap_script_test/config.yml"

        args = self.parser.parse_args(["--config", test_file_name])

        WorkbenchConfig(args)
        assert len(caplog.records) == 0

    def test_get_config_valid_config_file_01(self, caplog):
        test_file_name = f"{self.tests_dir}/assets/WorkbenchConfig_test/config_01_create_short_valid.yml"

        args = self.parser.parse_args(["--config", test_file_name])

        test_config_obj = WorkbenchConfig(args)

        test_config_dict = test_config_obj.get_config()

        # checking for config variables set in
        # tests/assets/execute_bootstrap_script_test/config.yml
        assert test_config_dict["task"] == "create"
        assert test_config_dict["host"] == "https://islandora.io"
        assert test_config_dict["username"] == "admin"
        assert test_config_dict["password"] == "password"
        # self.assertEqual(test_config_dict['media_type'], 'document')

        assert len(caplog.records) == 0

    def test_get_config_expanduser_paths(self):
        test_file_name = f"{self.tests_dir}/assets/WorkbenchConfig_test/config_03_expanduser_paths.yml"

        args = self.parser.parse_args(["--config", test_file_name])

        test_config_obj = WorkbenchConfig(args)
        config = test_config_obj.get_config()

        for key, tilde_val in [
            ("input_dir", "~/workbench_input"),
            ("log_file_path", "~/workbench.log"),
            ("export_csv_file_path", "~/export.csv"),
            ("rollback_dir", "~/rollback"),
        ]:
            assert not config[key].startswith("~")
            assert (
                os.path.normpath(config[key]) == os.path.normpath(os.path.expanduser(tilde_val))
            )

        # List-based script paths.
        assert (
            os.path.normpath(config["bootstrap"][0]) ==
            os.path.normpath(os.path.expanduser("~/scripts/bootstrap.sh"))
        )
        assert config["bootstrap"][1] == "python " + os.path.expanduser("~/scripts/bootstrap.py")

        assert (
            os.path.normpath(config["shutdown"][0]) ==
            os.path.normpath(os.path.expanduser("~/scripts/shutdown.sh"))
        )
        assert (
            os.path.normpath(config["node_post_create"][0]) ==
            os.path.normpath(os.path.expanduser("~/scripts/post_create.sh"))
        )

        # Preprocessor dicts.
        assert (
            os.path.normpath(config["preprocessors"][0]["field_one"]) ==
            os.path.normpath(os.path.expanduser("~/scripts/preprocess.sh"))
        )
        assert (
            config["preprocessors"][1]["field_two"] ==
            "python " + os.path.expanduser("~/scripts/preprocess.py")
        )


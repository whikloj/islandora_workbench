"""unittest tests for the CSV ID to node ID map. Do not require a live Drupal."""

import os
import tempfile
import shutil
import subprocess
import unittest

import pytest

from islandora_workbench.state.node_id_map import NodeIdMap
from tests.workbench_test_class import generate_minimal_config, TestReporter


class TestDumpCsv(unittest.TestCase):

    def setUp(self):
        current_dir = os.path.dirname(os.path.abspath(__file__))
        self.script_path = os.path.join("scripts", "manage_csv_to_node_id_map.py")
        self.asset_db_path = os.path.join(
            current_dir,
            "../assets",
            "csv_id_to_node_id_map",
            "csv_id_to_node_id_map.db",
        )
        self.dump_db_path = os.path.join(
            tempfile.gettempdir(), "csv_id_to_node_id_map_dump.db"
        )
        shutil.copyfile(self.asset_db_path, self.dump_db_path)

    def test_dump_csv(self):
        self.output_csv_path = os.path.join(
            tempfile.gettempdir(), "testing_csv_id_to_node_id_map_dump.csv"
        )
        self.cmd = [
            self.script_path,
            "--db_path",
            self.dump_db_path,
            "--csv_path",
            self.output_csv_path,
        ]
        script_output = subprocess.check_output(self.cmd).decode().strip()
        self.assertRegex(
            script_output, f"Dumped 60 rows into CSV file {self.output_csv_path}", ""
        )

    def tearDown(self):
        if os.path.exists(self.output_csv_path):
            os.remove(self.output_csv_path)

        if os.path.exists(self.dump_db_path):
            os.remove(self.dump_db_path)


class TestSelectQueriesWithHostFilters:

    @pytest.fixture(autouse=True)
    def set_up(self):
        self.ctx = dict()
        self.ctx["log"] = TestReporter()
        current_dir = os.path.dirname(os.path.abspath(__file__))
        self.asset_db_path = os.path.join(
            current_dir,
            "../assets",
            "csv_id_to_node_id_map",
            "csv_id_to_node_id_map_host_query_tests.db",
        )
        self.base_config = {
            "query_csv_id_to_node_id_map_for_parents": True,
            "csv_id_to_node_id_map_allowed_hosts": [],
            "config_file": "/home/util/islandora_workbench/theses_to_summit.yml",
            "csv_id_to_node_id_map_path": self.asset_db_path,
        }

    def test_empty_host_filter(self):
        self.ctx["config"] = self.base_config
        node_id_map = NodeIdMap(self.ctx)
        try:
            result = node_id_map.get_all_mappings()
            assert len(result) == 60
        finally:
            node_id_map.close()

    def test_default_host(self):
        config = self.base_config
        config.update(
            {
                "csv_id_to_node_id_map_allowed_hosts": ["", "https://foo.info"],
                "host": "https://foo.info",
            }
        )
        self.ctx["config"] = generate_minimal_config(config)
        node_id_map = NodeIdMap(self.ctx)
        try:
            result = node_id_map.get_all_mappings()
            assert len(result) == 49
        finally:
            node_id_map.close()

    def test_single_host(self):
        config = self.base_config
        config.update(
            {
                "csv_id_to_node_id_map_allowed_hosts": ["https://foo.info"],
                "host": "https://foo.info",
            }
        )
        self.ctx["config"] = generate_minimal_config(config)
        node_id_map = NodeIdMap(self.ctx)
        try:
            result = node_id_map.get_all_mappings()
            assert len(result) == 2
        finally:
            node_id_map.close()

    def test_multiple_hosts(self):
        config = self.base_config
        config.update(
            {
                "csv_id_to_node_id_map_allowed_hosts": [
                    "https://foo.info",
                    "https://secondary.info",
                ],
                "host": "https://secondary.info",
            }
        )
        self.ctx["config"] = generate_minimal_config(config)
        node_id_map = NodeIdMap(self.ctx)
        try:
            result = node_id_map.get_all_mappings()
            assert len(result) == 13
        finally:
            node_id_map.close()


class TestSelectNodeIdQueries:

    @pytest.fixture(autouse=True)
    def set_up(self):
        self.ctx = dict()
        self.ctx["log"] = TestReporter()
        current_dir = os.path.dirname(os.path.abspath(__file__))
        self.asset_db_path = os.path.join(
            current_dir,
            "../assets",
            "csv_id_to_node_id_map",
            "csv_id_to_node_id_map_host_query_tests.db",
        )
        self.base_config = {
            "query_csv_id_to_node_id_map_for_parents": True,
            "csv_id_to_node_id_map_allowed_hosts": [],
            "config_file": "/home/util/islandora_workbench/theses_to_summit.yml",
            "csv_id_to_node_id_map_path": self.asset_db_path,
        }

    def test_select_node_id(self):
        config = self.base_config
        config.update(
            {
                "csv_id_to_node_id_map_allowed_hosts": ["", "https://foo.info"],
                "host": "https://foo.info",
            }
        )
        self.ctx["config"] = generate_minimal_config(config)
        node_id_map = NodeIdMap(self.ctx)
        try:
            result = node_id_map.get_node_id("7466")
            assert result == "36172"
            result = node_id_map.get_node_id("7410")
            assert result == "36147"
        finally:
            node_id_map.close()

    def test_get_recovery_mode(self):
        config = self.base_config
        config.update(
            {
                "csv_id_to_node_id_map_allowed_hosts": ["", "https://secondary.info"],
                "host": "https://secondary.info",
            }
        )
        self.ctx["config"] = generate_minimal_config(config)
        node_id_map = NodeIdMap(self.ctx)
        try:
            result = node_id_map.get_node_id_recovery_mode("7452")
            assert result == "36162"
            result = node_id_map.get_node_id_recovery_mode("7473")
            assert result == "36160"
            result = node_id_map.get_node_id_recovery_mode("7117.1", "7117")
            assert result == "36190"
            result = node_id_map.get_node_id_recovery_mode("7425.3", "7425")
            assert result == "36188"
        finally:
            node_id_map.close()


class TestAddAndRetrieveMappings:

    @pytest.fixture
    def set_up(self):
        self.ctx = dict()
        self.ctx["log"] = TestReporter()
        temp_db_file = tempfile.NamedTemporaryFile(delete=False)
        temp_db_file.close()
        self.asset_db_path = temp_db_file.name
        self.base_config = {
            "query_csv_id_to_node_id_map_for_parents": True,
            "csv_id_to_node_id_map_allowed_hosts": ["https://foo.info"],
            "config_file": "some_config.yml",
            "csv_id_to_node_id_map_path": self.asset_db_path,
            "host": "https://foo.info",
        }
        yield {}
        os.unlink(self.asset_db_path)

    @pytest.mark.parametrize("query_for_parents", [True, False])
    def test_add_and_retrieve_mapping(self, set_up, query_for_parents):
        config = self.base_config
        config.update(
            {
                "query_csv_id_to_node_id_map_for_parents": query_for_parents,
                "csv_id_to_node_id_map_allowed_hosts": ["", "https://foo.info"],
                "host": "https://foo.info",
            }
        )
        self.ctx["config"] = generate_minimal_config(config)
        node_id_map = NodeIdMap(self.ctx)
        node_id_map.add_mapping(None, None, "9999", "88888")
        node_id_map.add_mapping("1234", "4321", "12", "34")
        node_id_map.add_mapping("1234", "4321", "56", "78")

        try:
            result = node_id_map.get_node_id("6666")
            assert result is None

            result = node_id_map.get_node_id("88888")
            assert result == "9999"

            result = node_id_map.get_node_id("34")
            assert result == "12"

            result = node_id_map.get_node_id("78")
            assert result == "56"

            result = node_id_map.get_node_id_recovery_mode("12")
            assert result is None
            result = node_id_map.get_node_id_recovery_mode("34")
            assert result == "12"

            result = node_id_map.get_node_id_recovery_mode("56", "9999")
            assert result is None
            result = node_id_map.get_node_id_recovery_mode("78", "9999")
            assert result is None
            result = node_id_map.get_node_id_recovery_mode("78", "4321")
            assert result == "56"
        finally:
            node_id_map.close()

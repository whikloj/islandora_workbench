import tempfile

import pytest

from islandora_workbench.state.node_id_map import NodeIdMap
from tests.workbench_test_class import generate_minimal_config, TestReporter


class TestNodeIdMap:

    @pytest.fixture(autouse=True)
    def set_up(self):
        self.temp_dir = tempfile.gettempdir()
        self.base_config = {
            "temp_dir": self.temp_dir,
            "query_csv_id_to_node_id_map_for_parents": True,
        }

    def test_startup_with_new_path(self, tmp_path):
        config = self.base_config
        config["csv_id_to_node_id_map_path"] = f"{tmp_path}/workbench_unit_tests.db"
        context = dict()
        context["config"] = generate_minimal_config(config)
        test_reporter = TestReporter()
        context["log"] = test_reporter
        node_map = NodeIdMap(context)
        assert node_map.db_path == f"{tmp_path}/workbench_unit_tests.db"
        assert len(test_reporter.messages) == 1
        assert test_reporter.messages[0][0] == "info"
        assert (
            test_reporter.messages[0][1]
            == f"Creating new NodeIdMap database at {tmp_path}/workbench_unit_tests.db."
        )

    def test_startup_with_existing_path(self, tmp_path):
        config = self.base_config
        config["csv_id_to_node_id_map_path"] = f"{tmp_path}/workbench_unit_tests.db"
        # Create the file.
        with open(f"{tmp_path}/workbench_unit_tests.db", "w") as f:
            f.write("")
        context = dict()
        context["config"] = generate_minimal_config(config)
        test_reporter = TestReporter()
        context["log"] = test_reporter
        node_map = NodeIdMap(context)
        assert node_map.db_path == f"{tmp_path}/workbench_unit_tests.db"
        assert len(test_reporter.messages) == 1
        assert test_reporter.messages[0][0] == "info"
        assert (
            test_reporter.messages[0][1]
            == f"Using existing NodeIdMap database at {tmp_path}/workbench_unit_tests.db."
        )

    def test_startup_without_config_key(self):
        context = dict()
        context["config"] = generate_minimal_config(self.base_config)
        context["log"] = TestReporter()

        with pytest.raises(ValueError) as excinfo:
            NodeIdMap(context)

        assert (
            str(excinfo.value)
            == "Missing required configuration option: csv_id_to_node_id_map_path"
        )

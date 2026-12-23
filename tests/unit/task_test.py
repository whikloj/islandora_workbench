from unittest import mock

import pytest

from islandora_workbench.tasks import get_task
from tests.workbench_test_class import generate_minimal_config, TestReporter

"""Test that all tasks are available and can be instantiated. Does not test task functionality."""


class TestTasks:

    @pytest.fixture(autouse=True)
    def setup_context(self):
        """This runs before each test method to set up the context with a TestReporter and a minimal configuration."""
        self.test_reporter = TestReporter()
        self.context = dict()
        self.context["log"] = self.test_reporter
        self.context["config"] = generate_minimal_config()

    def test_missing_task(self):
        self.context["config"]["task"] = "non_existent_task"
        with pytest.raises(KeyError):
            get_task(self.context)
        assert len(self.test_reporter.messages) == 1
        assert self.test_reporter.messages[0][0] == "error"
        assert self.test_reporter.messages[0][1].startswith(
            '"task" in your configuration file (non_existent_task) must be one of'
        )

    def test_add_alt_text_task(self):
        self.context["config"]["task"] = "add_alt_text"
        task = get_task(self.context)
        assert task.name == "add_alt_text"

    @mock.patch(
        "islandora_workbench.drupal.field_definitions.get_field_definitions",
        return_value="fields",
    )
    def test_add_media_task(self, mock_get_field_definitions):
        self.context["config"]["task"] = "add_media"
        self.context["config"]["media_type"] = "image"
        task = get_task(self.context)
        assert task.name == "add_media"

    @mock.patch(
        "islandora_workbench.drupal.fields.get_required_bundle_fields",
        return_value=["field1", "field2"],
    )
    @mock.patch(
        "islandora_workbench.drupal.client.get_entity_fields",
        return_value={"field1": {}, "field2": {}},
    )
    @mock.patch(
        "islandora_workbench.drupal.field_definitions.get_field_definitions",
        return_value={"field1": {}, "field2": {}},
    )
    def test_create_task(
        self,
        mock_get_field_definitions,
        mock_get_entity_fields,
        mock_get_required_bundle_fields,
    ):
        self.context["config"]["task"] = "create"
        task = get_task(self.context)
        assert task.name == "create"

    @mock.patch(
        "islandora_workbench.drupal.fields.get_required_bundle_fields",
        return_value=["field1", "field2"],
    )
    @mock.patch(
        "islandora_workbench.drupal.client.get_entity_fields",
        return_value={"field1": {}, "field2": {}},
    )
    @mock.patch(
        "islandora_workbench.drupal.field_definitions.get_field_definitions",
        return_value={"field1": {}, "field2": {}},
    )
    def test_create_from_files_task(
        self,
        mock_get_field_definitions,
        mock_get_entity_fields,
        mock_get_required_bundle_fields,
    ):
        self.context["config"]["task"] = "create_from_files"
        task = get_task(self.context)
        assert task.name == "create_from_files"

    def test_create_redirects_task(self):
        self.context["config"]["task"] = "create_redirects"
        task = get_task(self.context)
        assert task.name == "create_redirects"

    @mock.patch(
        "islandora_workbench.drupal.fields.get_required_bundle_fields",
        return_value=["field1", "field2"],
    )
    @mock.patch(
        "islandora_workbench.drupal.field_definitions.get_field_definitions",
        return_value={"field1": {}, "field2": {}},
    )
    def test_create_terms(
        self, mock_get_field_definitions, mock_get_required_bundle_fields
    ):
        self.context["config"]["task"] = "create_terms"
        self.context["config"]["vocab_id"] = "test_vocab"
        task = get_task(self.context)
        assert task.name == "create_terms"

    def test_delete_task(self):
        self.context["config"]["task"] = "delete"
        task = get_task(self.context)
        assert task.name == "delete"

    def test_delete_media_task(self):
        self.context["config"]["task"] = "delete_media"
        task = get_task(self.context)
        assert task.name == "delete_media"

    def test_export_csv_task(self):
        self.context["config"]["task"] = "export_csv"
        task = get_task(self.context)
        assert task.name == "export_csv"

    def test_quick_delete_media_task(self):
        self.context["config"]["task"] = "quick_delete_media"
        task = get_task(self.context)
        assert task.name == "quick_delete_media"

    def test_quick_delete_node_task(self):
        self.context["config"]["task"] = "quick_delete_node"
        task = get_task(self.context)
        assert task.name == "quick_delete_node"

    def test_delete_media_by_node_task(self):
        self.context["config"]["task"] = "delete_media_by_node"
        task = get_task(self.context)
        assert task.name == "delete_media_by_node"

    def test_get_csv_template_task(self):
        self.context["config"]["task"] = "get_csv_template"
        task = get_task(self.context)
        assert task.name == "get_csv_template"

    def test_get_data_from_view_task(self):
        self.context["config"]["task"] = "get_data_from_view"
        task = get_task(self.context)
        assert task.name == "get_data_from_view"

    def test_media_report_from_view_task(self):
        self.context["config"]["task"] = "get_media_report_from_view"
        task = get_task(self.context)
        assert task.name == "get_media_report_from_view"

    def test_run_scripts_task(self):
        self.context["config"]["task"] = "run_scripts"
        self.context["config"]["run_scripts_entity_type"] = "node"
        self.context["config"]["run_scripts"] = ["echo 'Hello, World!'"]
        task = get_task(self.context)
        assert task.name == "run_scripts"

    @mock.patch(
        "islandora_workbench.drupal.fields.get_required_bundle_fields",
        return_value=["field1", "field2"],
    )
    @mock.patch(
        "islandora_workbench.drupal.client.get_entity_fields",
        return_value={"field1": {}, "field2": {}},
    )
    @mock.patch(
        "islandora_workbench.drupal.field_definitions.get_field_definitions",
        return_value={"field1": {}, "field2": {}},
    )
    def test_update_task(
        self,
        mock_get_field_definitions,
        mock_get_entity_fields,
        mock_get_required_bundle_fields,
    ):
        self.context["config"]["task"] = "update"
        task = get_task(self.context)
        assert task.name == "update"

    def test_update_alt_text_task(self):
        self.context["config"]["task"] = "update_alt_text"
        task = get_task(self.context)
        assert task.name == "update_alt_text"

    @mock.patch(
        "islandora_workbench.drupal.field_definitions.get_field_definitions",
        return_value={"field1": {}, "field2": {}},
    )
    def test_update_media_task(self, mock_get_field_definitions):
        self.context["config"] = generate_minimal_config(
            {"task": "update_media", "media_type": "image"}
        )
        task = get_task(self.context)
        assert task.name == "update_media"

    @mock.patch(
        "islandora_workbench.drupal.field_definitions.get_field_definitions",
        return_value={"field1": {}, "field2": {}},
    )
    def test_update_media_by_node_task(self, mock_get_field_definitions):
        self.context["config"]["task"] = "update_media_by_node"
        self.context["config"]["media_type"] = "image"
        task = get_task(self.context)
        assert task.name == "update_media_by_node"

    def test_update_terms_task(self):
        self.context["config"]["task"] = "update_terms"
        self.context["config"]["vocab_id"] = "test_vocab"
        task = get_task(self.context)
        assert task.name == "update_terms"

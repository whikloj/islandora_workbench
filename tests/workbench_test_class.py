import subprocess
import sys
from abc import abstractmethod, ABC
import os
from typing import Optional

import pytest
from ruamel.yaml import YAML
import tempfile

from islandora_workbench.config import WorkbenchConfig
from islandora_workbench.drupal.node import get_nid_from_url_without_config
from islandora_workbench.internal import Reporter
from islandora_workbench.utils import value_is_numeric

""" The full hostname and scheme of the Drupal installation for the integration tests. """
WB_INTEGRATION_TEST_HOST = os.getenv("WB_INTEGRATION_TEST_HOST", "https://islandora.io")


def get_workbench_dir(starting_path: str):
    """Get the path to the directory containing the workbench executable.
    Parameters
    ----------
    starting_path : str
        The path to the directory where the test is being run.
    Returns
    -------
    str
        The absolute path to the workbench directory.
    Raises
    ------
    FileNotFoundError:
        If the workbench executable is not found in the expected location.
    """
    counter = 0
    parent_dir = os.path.dirname(starting_path)
    while not os.path.exists(os.path.join(parent_dir, "pyproject.toml")) and counter < 3:
        parent_dir = os.path.dirname(parent_dir)
        counter += 1
    if (
        not os.path.exists(os.path.join(parent_dir, "pyproject.toml"))
        or not os.path.isfile(os.path.join(parent_dir, "pyproject.toml"))
    ):
        raise FileNotFoundError(
            "Workbench executable not found in the expected location. "
        )
    return os.path.abspath(parent_dir)


def collect_nids_from_create_output(output: str) -> list:
    """Get the node IDs of the nodes created during this test so they can be deleted later.
    Parameters
    ----------
    output : str
        The output string from the workbench create command.
    Returns
    -------
    list
        A list of node IDs extracted from the output.
    """
    create_lines = output.splitlines()

    nids = []
    for line in create_lines:
        if "created at" in line:
            nid = line.rsplit("/", 1)[-1]
            nid = nid.strip(".")
            if not value_is_numeric(nid) and "http" in line:
                url = line[line.find("http") :].strip(".")
                nid = get_nid_from_url_without_config(url)
            nids.append(nid)
    return nids


def cleanup_paths(*paths) -> None:
    """Remove files and directories created during tests.
    Parameters
    ----------
    paths : tuple<string, ...>
        One or more file and directory paths to be removed.
    """
    for path in paths:
        if os.path.exists(path):
            if os.path.isfile(path):
                os.remove(path)
            elif os.path.isdir(path):
                os.rmdir(path)

def run_workbench(args: list, cwd=None, check=True) -> subprocess.CompletedProcess:
    """Run the workbench command with the given arguments.
    :param args: list - A list of arguments to pass to the workbench command.
    :param cwd: str - The directory to run the command in.
    :param check: bool - If True, raise an exception if the command exits with a non-zero status.
    :return: subprocess.CompletedProcess - The result of the command execution.
    """
    cmd = [sys.executable, "-m", "islandora_workbench", *args]
    env = {**os.environ, "WORKBENCH_DEBUG": "1"}
    proc = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise AssertionError(
            f"workbench exited {proc.returncode}\n--- stdout ---\n{proc.stdout}\n--- stderr ---\n{proc.stderr}"
        )
    return proc

class TestReporter(Reporter):
    """A subclass of Reporter for testing purposes."""

    def __init__(self):
        super().__init__()
        self.messages = []

    def _process_message(self, message, log_message=None, print_only=False, log_only=False, level="info"):
        """Override the method to store messages in a list"""
        self.messages.append((level.strip().lower(), message))


def generate_minimal_config(overrides: Optional[dict] = None) -> dict:
    """Generate a minimal configuration dictionary for workbench tests.
    :param overrides: dict - A dictionary of configuration overrides..
    :return: dict - A dictionary containing the minimal configuration.
    """
    if overrides is None or "temp_dir" not in overrides:
        if overrides is None:
            overrides = {}
        overrides["temp_dir"] = tempfile.gettempdir()

    minimal = {
            "host": "https://example.com",
            "config_file": "config.yml",
            "config_file_path": os.path.join(os.getcwd(), "config.yml"),
            "input_dir": "input_data",
            "input_csv": "metadata.csv",
            "media_use_tid": "http://pcdm.org/use#OriginalFile",
            "drupal_filesystem": "fedora://",
            "id_field": "id",
            "content_type": "islandora_object",
            "delimiter": ",",
            "subdelimiter": "|",
            "log_file_path": "workbench.log",
            "log_file_mode": "a",
            "allow_missing_files": False,
            "perform_soft_checks": False,
            "update_mode": "replace",
            "max_node_title_length": 255,
            "max_image_alt_text_length": 255,
            "paged_content_from_directories": False,
            "paged_content_from_directories_parents_exist": False,
            "delete_media_with_nodes": True,
            "allow_adding_terms": False,
            "columns_with_term_names": [],
            "protected_vocabularies": [],
            "nodes_only": False,
            "log_response_time": False,
            "adaptive_pause_threshold": 2,
            "log_response_time_sample": False,
            "log_request_url": False,
            "log_json": False,
            "log_response_body": False,
            "log_response_status_code": False,
            "log_headers": False,
            "log_term_creation": True,
            "log_file_name_and_line_number": False,
            "progress_bar": False,
            "show_percentage_of_csv_input_processed": False,
            "prompt_user_before_delete_task": False,
            "run_scripts_threads": 1,
            "run_scripts_log_script_output": True,
            "user_agent": "Islandora Workbench",
            "allow_redirects": True,
            "secure_ssl_only": True,
            "google_sheets_csv_filename": "google_sheet.csv",
            "google_sheets_gid": "0",
            "excel_worksheet": "Sheet1",
            "excel_csv_filename": "excel.csv",
            "ignore_csv_columns": list(),
            "use_node_title_for_media": False,
            "use_nid_in_media_title": False,
            "use_node_title_for_media_title": False,
            "field_for_remote_filename": False,
            "remote_file_cookie_name": "",
            "remote_file_cookie_value": "",
            "keep_filename_parent_directory": True,
            "field_for_media_title": False,
            "delete_tmp_upload": False,
            "input_data_zip_archives": [],
            "delete_zip_archive_after_extraction": True,
            "list_missing_drupal_fields": False,
            "secondary_tasks": None,
            "sqlite_db_filename": "workbench_temp_data.db",
            "csv_id_to_node_id_map_path": None,
            "csv_id_to_node_id_map_dir": tempfile.gettempdir(),
            "csv_id_to_node_id_map_filename": "csv_id_to_node_id_map.db",
            "fixity_algorithm": None,
            "validate_fixity_during_check": False,
            "output_csv_include_input_csv": False,
            "export_file_url_instead_of_download": False,
            "timestamp_rollback": False,
            "rollback_dir": None,
            "rollback_file_include_node_info": False,
            "enable_http_cache": True,
            "http_cache_storage": "memory",
            "http_cache_storage_expire_after": 1200,
            "http_max_retries": 3,
            "http_retry_on_status_codes": [500, 502, 503, 504],
            "http_backoff_factor": 1,
            "http_retry_allowed_methods": [
                "HEAD",
                "GET",
                "POST",
                "PUT",
                "PATCH",
                "DELETE",
            ],
            "validate_terms_exist": True,
            "validate_parent_node_exists": True,
            "media_types": WorkbenchConfig.get_media_types(),
            "preprocessors": {},
            "check": False,
            "get_csv_template": "",
            "paged_content_sequence_separator": "-",
            "paged_content_page_weight_multiplier": "1",
            "media_type_file_fields": WorkbenchConfig.get_media_fields(),
            "media_track_file_fields": WorkbenchConfig.get_media_track_file_fields(),
            "media_fields": WorkbenchConfig.get_media_fields(),
            "delete_media_by_node_media_use_tids": [],
            "update_media_by_node_media_use_tids": [],
            "export_csv_term_mode": "tid",
            "export_csv_file_path": None,
            "export_csv_field_list": [],
            "export_file_directory": None,
            "export_file_media_use_term_id": "http://pcdm.org/use#OriginalFile",
            "standalone_media_url": False,
            "require_entity_reference_views": True,
            "csv_start_row": 0,
            "csv_stop_row": None,
            "path_to_workbench_script": os.path.join(os.getcwd(), "../workbench"),
            "oembed_providers": WorkbenchConfig.get_oembed_media_types(),
            "contact_sheet_output_dir": "contact_sheet_output",
            "contact_sheet_css_path": os.path.join(
                "../assets", "contact_sheet", "contact-sheet.css"
            ),
            "page_title_template": "$parent_title, page $weight",
            "csv_headers": "names",
            "clean_csv_values_skip": [],
            "text_format_id": "basic_html",
            "ignore_existing_parent_ids": True,
            "query_csv_id_to_node_id_map_for_parents": False,
            "ignore_duplicate_parent_ids": True,
            "redirect_status_code": 301,
            "csv_value_templates": [],
            "csv_value_templates_for_paged_content": [],
            "csv_value_templates_rand_length": 5,
            "allow_csv_value_templates_if_field_empty": [],
            "remind_user_to_run_check": False,
            "completion_message": None,
            "media_type_by_media_use": False,
            "paged_content_ignore_files": ["Thumbs.db"],
            "include_password_in_rollback_config_file": False,
            "remove_password_from_config_file": False,
            "recovery_mode_starting_from_node_id": False,
            "exit_on_recovery_mode_parent_lookup_failure": True,
            "viewer_override_fieldname": "field_viewer_override",
            "check_for_workbench_updates": True,
            "use_workbench_permissions": False,
            "show_shutdown_script_output": False,
            "show_bootstrap_script_output": False,
            "reorder_rows": False,
        }

    if overrides:
        minimal.update(overrides)
    return minimal


class TestUser(ABC):
    """Class representing a test user for workbench tests."""

    @abstractmethod
    def alter_configuration(self, config: dict) -> dict:
        """Alter the configuration to use test user credentials.
        Parameters
        ----------
        config : dict
            The configuration dictionary to be altered.
        Returns
        -------
        dict
            The altered configuration dictionary with test user credentials.
        """


class AdminUser(TestUser):
    """Class representing an admin user for workbench tests."""

    def __str__(self):
        return "AdminUser"

    def alter_configuration(self, config: dict) -> dict:
        config["username"] = "admin"
        config["password"] = "admin"
        return config


class NormalUser(TestUser):
    """Class representing a test user for workbench tests."""

    def __str__(self):
        return "NormalUser"

    def alter_configuration(self, config: dict) -> dict:
        config["username"] = "test-user"
        config["password"] = "testPassword"
        config["use_workbench_permissions"] = True
        return config


class WorkbenchTest(ABC):
    """Base class for workbench tests."""

    pytestmark = pytest.mark.parametrize(
        "workbench_user", [(AdminUser()), (NormalUser())]
    )

    # Class variable to hold the directory of the workbench executable
    workbench_dir = None

    # Class variable to hold the directory of this test class file.
    tests_dir = None

    # Class variable to hold the temporary directory path
    temp_dir = None

    @classmethod
    def write_config_and_get_path(cls, config: dict) -> str:
        """Write the configuration to a temporary file and return the path.
        Parameters
        ----------
        config : dict
            The configuration dictionary to be written to a file.
        Returns
        -------
        str
            The path to the configuration file.
        """
        with tempfile.NamedTemporaryFile(
            mode="w", delete=False, dir=cls.temp_dir, suffix=".yml"
        ) as config_file:
            YAML().dump(config, config_file)
        return os.path.join(cls.temp_dir, config_file.name)

    @classmethod
    def setup_class(cls):
        cls.workbench_dir = get_workbench_dir(os.path.abspath(__file__))
        cls.tests_dir = os.path.dirname(os.path.abspath(__file__))
        cls.temp_dir = tempfile.gettempdir()

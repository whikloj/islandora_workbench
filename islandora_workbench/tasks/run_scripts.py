import concurrent
import os
from typing import Union

from islandora_workbench.drupal.client import ping_media
from islandora_workbench.drupal.fields import ping_term
from islandora_workbench.drupal.node import ping_node
from islandora_workbench.exceptions import WorkbenchValidationException
from islandora_workbench.external_scripts import execute_script_to_run
from islandora_workbench.tasks import Task


class RunScriptsTask(Task):

    name = "run_scripts"
    required_config_keys = (
        "host",
        "username",
        "password",
        "input_csv",
        "run_scripts_entity_type",
        "run_scripts",
    )
    required_fields = ()

    ping_method = None

    def __init__(self, ctx: dict):
        super().__init__(ctx)
        if "run_scripts_entity_type" not in self.ctx["config"]:
            raise WorkbenchValidationException(
                "Missing required config key: run_scripts_entity_type"
            )
        if self.ctx["config"]["run_scripts_entity_type"] == "node":
            self.required_fields = ("node_id",)
            self.id_field = "node_id"
            self.ping_method = ping_node
        elif self.ctx["config"]["run_scripts_entity_type"] == "media":
            self.required_fields = ("media_id",)
            self.id_field = "media_id"
            self.ping_method = ping_media
        elif self.ctx["config"]["run_scripts_entity_type"] == "term":
            self.required_fields = ("term_id",)
            self.id_field = "term_id"
            self.ping_method = ping_term
        else:
            raise WorkbenchValidationException(
                f"Invalid run_scripts_entity_type: {self.ctx['config']['run_scripts_entity_type']}"
            )

    def general_checks(self):
        if len(self.ctx["config"]["run_scripts"]) == 0:
            raise WorkbenchValidationException(
                "No scripts specified in run_scripts config key"
            )

        for script_to_run in self.ctx["config"]["run_scripts"]:
            if " " in script_to_run:
                interpeter, script_to_run = script_to_run.split(" ", 1)
            if not os.path.exists(script_to_run.strip()):
                self.ctx["log"].error(f"Script {script_to_run} not found.")
                raise WorkbenchValidationException(f"Script {script_to_run} not found.")
            if not os.access(script_to_run, os.X_OK):
                self.ctx["log"].error(f"Script {script_to_run} is not executable.")
                raise WorkbenchValidationException(
                    f"Script {script_to_run} is not executable."
                )

        self.ctx["log"].info("OK, registered scripts to run found and executable.")
        self.testing_flags["all_entities_found"] = True

    def row_checks(self, row: Union[dict, str], row_number: int):
        if not self.ping_method(self.ctx, row[self.id_field], warn=False):
            self.ctx["log"].warning(
                f'{self.ctx["config"]["run_scripts_entity_type"][0].upper()}{self.ctx["config"]["run_scripts_entity_type"][1:].lower()} ID {row[self.id_field]} not found.'
            )
            self.testing_flags["all_entities_found"] = False

    def finish_checks(self):
        if not self.testing_flags["all_entities_found"]:
            self.ctx["log"].warning(
                "Some entities listed in input CSV not found; please see your Workbench log for more detail."
            )
        else:
            self.ctx["log"].info("All entities listed in input CSV found.")

    def general_process(self):
        max_workers = int(self.ctx["config"].get("run_scripts_threads", 1))
        self.ctx["log"].info(f"run_scripts is using {max_workers} thread(s).")

        entity_ids = []

        # Running this in prepare_run as it uses multiple threads and we want to avoid doing that in check_row which is called for each row.
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            for command in self.ctx["config"]["run_scripts"]:
                executor_return = {
                    executor.submit(
                        execute_script_to_run,
                        self.ctx["config"],
                        command,
                        self.ctx["config"]["run_scripts_entity_type"],
                        row[self.id_field],
                    ): row[self.id_field]
                    for row in self.ctx["csv"]
                }
                for script_result_from_executor in concurrent.futures.as_completed(
                    executor_return
                ):
                    script_result = script_result_from_executor.result()
                    if script_result is None:
                        message = f'Script "{command}" execution failed. See the Workbench log for more information.'
                        self.ctx["log"].error(message)
                    else:
                        if script_result[1] == 0:
                            self.ctx["log"].info(
                                f' Script "{command}" executed with output: {script_result[0]}',
                                print_only=(
                                    not self.ctx["config"][
                                        "run_scripts_log_script_output"
                                    ]
                                ),
                            )
                        else:
                            message = f'Script "{command}" execution failed with return code {script_result[1]}.'
                            self.ctx["log"].error(
                                message,
                                print_only=(
                                    not self.ctx["config"][
                                        "run_scripts_log_script_output"
                                    ]
                                ),
                            )

    def row_process(self, row: Union[dict, str], row_number: int):
        # Actual processing of CSV rows is done in prepare_run, so we don't need to do anything here.
        pass

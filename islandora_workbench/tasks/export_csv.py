import os
from typing import Union

from islandora_workbench.exceptions import WorkbenchValidationException
from islandora_workbench.export import CSVExporter
from islandora_workbench.tasks import Task


class ExportCsvTask(Task):

    name = "export_csv"
    required_config_keys = ("task", "host", "username", "password")
    required_fields = ("node_id",)

    def general_checks(self):
        if self.ctx["config"]["export_csv_term_mode"] == "name":
            message = 'The "export_csv_term_mode" configuration option is set to "name", which will slow down the export.'
            self.ctx["log"].warning(message)

        if self.ctx["config"]["export_csv_term_mode"] not in ["tid", "name"]:
            message = 'Configuration option "export_csv_term_mode_options" must be either "tid" or "name".'
            self.ctx["log"].error(message)
            raise WorkbenchValidationException(message)

        if self.ctx["config"][
            "export_file_directory"
        ] is not None and not os.path.exists(
            self.ctx["config"]["export_csv_file_path"]
        ):
            try:
                os.mkdir(self.ctx["config"]["export_file_directory"])
                os.rmdir(self.ctx["config"]["export_file_directory"])
            except Exception as e:
                message = (
                    'Path in configuration option "export_file_directory" ("'
                    + self.ctx["config"]["export_file_directory"]
                    + '") is not writable.'
                )
                self.ctx["log"].error(message, log_message=message + " " + str(e))
                raise WorkbenchValidationException(message)

        if self.ctx["config"]["export_file_media_use_term_id"] is False:
            message = f'Unknown value for configuration setting "export_file_media_use_term_id": {self.ctx["config"]["export_file_media_use_term_id"]}.'
            self.ctx["log"].error(message)
            raise WorkbenchValidationException(message)

    def row_checks(self, row: Union[dict, str], row_number: int):
        pass

    def general_process(self):
        if (
            self.ctx["config"]["export_file_directory"] is not None
            and os.path.isdir(self.ctx["config"]["export_file_directory"]) is False
        ):
            try:
                os.mkdir(self.ctx["config"]["export_file_directory"])
            except Exception as e:
                message = (
                    'Path in configuration option "export_file_directory" ("'
                    + self.ctx["config"]["export_file_directory"]
                    + '") cannot be created.'
                )
                self.ctx["log"].error(message + " " + str(e), log_only=True)
                raise WorkbenchValidationException(
                    "Error: " + message + " See log for more detail."
                )

        if self.ctx["config"]["export_csv_term_mode"] == "name":
            message = 'The "export_csv_term_mode" configuration option is set to "name", which will slow down the export.'
            self.ctx["log"].warning(message)

        exporter = CSVExporter(self.ctx)
        csv_file_path = exporter.export()

        if self.ctx["config"]["progress_bar"] is True:
            self.ctx["progress_bar"].updateAmount(self.ctx["csv"].num_rows)
        self.ctx["log"].info(f"CSV export saved at {csv_file_path}")

    def row_process(self, row: Union[dict, str], row_number: int):
        # This task exports the CSV using the CSVExporter class, so we don't need to process each row individually.
        pass

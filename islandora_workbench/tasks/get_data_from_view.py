import os
from typing import Union

from islandora_workbench.drupal.client import ping_view_endpoint
from islandora_workbench.exceptions import WorkbenchValidationException
from islandora_workbench.tasks import Task
from islandora_workbench.export import ViewExporter


class GetDataFromViewTask(Task):

    name = "get_data_from_view"
    required_fields = ()
    is_use_csv = False
    required_config_keys = ("task", "host", "username", "password", "view_path")

    def general_checks(self):
        view_parameters = (
            "&".join(self.ctx["config"]["view_parameters"])
            if "view_parameters" in self.config_keys
            else ""
        )

        view_url = f'{self.ctx["config"]["host"]}/{self.ctx["config"]["view_path"].lstrip(" / ")}?page=0&{view_parameters}'

        response = ping_view_endpoint(self.ctx, view_url)
        view_url_for_message = f'{self.ctx["config"]["host"]}/{self.ctx["config"]["view_path"].lstrip("/")}'
        if response != 200:
            message = f"Cannot access View at {view_url_for_message}."
            self.ctx["log"].error(message)
            raise WorkbenchValidationException(message)
        else:
            message = f'View REST export at "{view_url_for_message}" is accessible.'
            self.ctx["log"].info(message)

        if self.ctx["config"]["export_file_directory"] is not None:
            if not os.path.exists(self.ctx["config"]["export_file_directory"]):
                try:
                    os.mkdir(self.ctx["config"]["export_file_directory"])
                except Exception as e:
                    message = (
                        'Path in configuration option "export_file_directory" ("'
                        + self.ctx["config"]["export_file_directory"]
                        + '") is not writable.'
                    )
                    self.ctx["log"].error(message + " " + str(e))
                    raise WorkbenchValidationException(message)

        if not isinstance(self.ctx["config"]["export_file_media_use_term_id"], str):
            message = f'Unknown value for configuration setting "export_file_media_use_term_id": {self.ctx["config"]["export_file_media_use_term_id"]}.'
            self.ctx["log"].error(message)
            raise WorkbenchValidationException(message)

        # Check to make sure the output path for the CSV file is writable.
        if self.ctx["config"]["export_csv_file_path"] is not None:
            csv_file_path = self.ctx["config"]["export_csv_file_path"]
        else:
            csv_file_path = os.path.join(
                self.ctx["config"]["input_dir"],
                os.path.splitext(os.path.basename(self.ctx["config"]["config_file"]))[0]
                + ".csv_file_with_data_from_view",
            )

        with open(csv_file_path, "a") as csv_file_path_file:
            if not csv_file_path_file.writable():
                message = f'Path to CSV file "{csv_file_path}" is not writable.'
                self.ctx["log"].error(message, log_only=True)
                raise WorkbenchValidationException(message)
            else:
                message = f"CSV output file location at {csv_file_path} is writable."
                self.ctx["log"].info(message, log_only=True)

        if os.path.exists(csv_file_path):
            os.unlink(csv_file_path)

        # If nothing has failed by now, exit with a positive, upbeat message.
        if self.ctx["config"]["perform_soft_checks"] is True:
            always_review_log_message = '"perform_soft_checks" is enabled so you need to review your log for errors despite the "OK" reports above.'
        else:
            always_review_log_message = (
                " However, you should review your Workbench log after running --check."
            )
        config_and_data_appear_to_be_valid_message = f"Configuration and input data appear to be valid.\n{always_review_log_message}"
        self.ctx["log"].info(config_and_data_appear_to_be_valid_message)

    def row_checks(self, row: Union[dict, str], row_number: int):
        # Not using a CSV, so not checking each row.
        pass

    def general_process(self):
        message = f'"Get data from View" task started using config file {self.ctx["config"]["config_file"]}.'
        self.ctx["log"].info(message)

        exporter = ViewExporter(self.ctx)
        csv_file_path = exporter.export()

        message = f"CSV file is available at {csv_file_path}."
        self.ctx["log"].info(message)

    def row_process(self, row: Union[dict, str], row_number: int):
        # Just downloading all the data from a view, so not processing each row.
        pass

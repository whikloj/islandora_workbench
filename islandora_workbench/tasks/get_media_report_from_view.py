import os
from csv import DictWriter
from typing import Generator

from islandora_workbench.drupal.client import ping_view_endpoint, get_term_name
from islandora_workbench.drupal.utils import issue_request
from islandora_workbench.drupal.node import get_node_media_summary
from islandora_workbench.exceptions import WorkbenchException
from islandora_workbench.tasks.get_data_from_view import GetDataFromViewTask


class GetMediaReportFromViewTask(GetDataFromViewTask):
    """Get a media report from a Drupal view."""

    name = "get_media_report_from_view"
    required_config_keys = ("task", "host", "username", "password", "view_path")
    required_fields = ()

    def general_process(self):
        view_parameters = (
            "&".join(self.ctx["config"]["view_parameters"])
            if "view_parameters" in self.config_keys
            else ""
        )
        view_url = f'{self.ctx["config"]["host"]}/{self.ctx["config"]["view_path"].lstrip("/")}?page=0&{view_parameters}'
        view_path_status_code = ping_view_endpoint(self.ctx, view_url)
        if view_path_status_code != 200:
            message = f"Cannot access View at {view_url}."
            self.ctx["log"].error(
                message,
                log_message=message
                + " HTTP status code is "
                + str(view_path_status_code)
                + ".",
            )
            raise WorkbenchException(message)

        if self.ctx["config"]["export_csv_file_path"] is not None:
            csv_file_path = self.ctx["config"]["export_csv_file_path"]
        else:
            csv_file_path = os.path.join(
                self.ctx["config"]["input_dir"],
                os.path.basename(self.ctx["config"]["args"].config).split(".")[0]
                + ".csv_file_with_media_report_from_view",
            )

        if os.path.exists(csv_file_path):
            os.remove(csv_file_path)

        report_field_names = [
            "Node ID",
            "Title",
            "Content type",
            "Islandora model",
            "Media",
        ]

        with open(csv_file_path, "a+", encoding="utf-8") as csv_file:
            writer = DictWriter(
                csv_file, fieldnames=report_field_names, lineterminator="\n"
            )
            writer.writeheader()

            page = 0
            while True:
                seen_pids = []
                try:
                    for row in self._prepare_row_from_view(
                        page, view_parameters, seen_pids
                    ):
                        writer.writerow(row)
                        seen_pids.append(row["Node ID"])
                    page += 1
                except StopIteration:
                    break

        message = "CSV file is available at " + csv_file_path + "."
        self.ctx["log"].info(message)

    def _prepare_row_from_view(
        self, page_number: int, view_parameters: str, seen: list
    ) -> Generator[dict, None, None]:
        url = f'{self.ctx["config"]["host"]}/{self.ctx["config"]["view_path"].lstrip("/")}?page={page_number}&{view_parameters}'
        # Seed the first page of node IDs.
        response = issue_request(self.ctx, "GET", url)
        if response.status_code != 200:
            message = f"Request to View at {url} returned a non-200 status ({response.status_code})."
            self.ctx["log"].error(message)
            raise WorkbenchException(message)

        seen_nids = []
        nodes = response.json()

        for node in nodes:
            if node["nid"][0]["value"] not in seen_nids:
                seen_nids.append(node["nid"][0]["value"])
                row = dict()
                row["Node ID"] = node["nid"][0]["value"]
                row["Title"] = node["title"][0]["value"]
                row["Content type"] = node["type"][0]["target_id"]
                row["Islandora model"] = get_term_name(
                    self.ctx, node["field_model"][0]["target_id"]
                )
                row["Media"] = get_node_media_summary(self.ctx, node["nid"][0]["value"])

                message = f"Exporting media report for node {node['nid'][0]['value']} \"{node['title'][0]['value']}\"."
                self.ctx["log"].info(message)

                yield row

        if seen_nids == seen:
            # We've already seen these nodes, so we can stop iterating.
            raise StopIteration

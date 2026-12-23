from typing import Union

from islandora_workbench.drupal.client import patch_image_alt_text
from islandora_workbench.drupal.utils import get_media_list
from islandora_workbench.drupal.node import get_nid_from_url_alias, ping_node
from islandora_workbench.exceptions import WorkbenchValidationException
from islandora_workbench.tasks import Task
from islandora_workbench.utils import value_is_numeric


class AddAltTextTask(Task):

    name = "add_alt_text"
    required_fields = ("node_id", "image_alt_text")
    required_config_keys = ("task", "host", "username", "password")

    def __init__(self, ctx: dict):
        super().__init__(ctx)
        self.id_field = "node_id"

    def general_checks(self):
        # Only default checks and checks for required config and fields for add_alt_text task.
        pass

    def row_checks(self, row: Union[str, dict], row_number: int):
        node_id = row["node_id"]
        # Only default checks for column count and required fields for add_alt_text task.
        parent_node_exists = ping_node(self.ctx, node_id, warn=False)
        if parent_node_exists is False:
            self.ctx["log"].error(f"Row {row_number}: Node {node_id} does not exist.")
            raise WorkbenchValidationException(
                f"Row {row_number}: Node {node_id} does not exist."
            )

        if len(row["image_alt_text"]) > self.ctx["config"]["max_image_alt_text_length"]:
            image_alt_text = row["image_alt_text"]
            max_alt_text_length = self.ctx["config"]["max_image_alt_text_length"]

            message = f"Alt text in input CSV row with node ID {node_id} is longer than the maximum configured alt text length ({max_alt_text_length})"
            message += f" (length is {len(image_alt_text)} characters). This row will be skipped."
            self.ctx["log"].warning(message)
            return

    def general_process(self):
        # No preparation needed.
        pass

    def row_process(self, row: Union[str, dict], row_number: int):
        """The per-row work; each task overrides this."""
        node_id = row["node_id"]
        image_alt_text = row["image_alt_text"]

        if len(row["image_alt_text"]) > int(
            self.ctx["config"]["max_image_alt_text_length"]
        ):
            message = f"Alt text in input CSV row with node ID {node_id} is longer than the maximum configured alt text length ({self.ctx['config']['max_image_alt_text_length']})"
            message += f" (length is {len(image_alt_text)} characters). This row will be skipped."
            self.ctx["log"].warning(message)
            return
        elif len(row["image_alt_text"]) == 0:
            message = f"Alt text in input CSV row with node ID {node_id} is empty. This row will be skipped."
            self.ctx["log"].warning(message)
            return

        if not value_is_numeric(node_id):
            node_id = get_nid_from_url_alias(self.ctx, node_id)

        node_ping_result = ping_node(self.ctx, node_id, "GET", True)
        if not node_ping_result:
            self.ctx["log"].warning(
                f"Row {row_number}: Node {node_id} not found or not accessible, skipping adding alt text to image media.",
                log_only=self.ctx["config"]["progress_bar"],
            )
            return

        media_list = get_media_list(self.ctx, node_id)

        if media_list is None:
            self.ctx["log"].warning(
                f"Row {row_number}: Node {node_id} has no media, skipping adding alt text to image media.",
                log_only=self.ctx["config"]["progress_bar"],
            )
            return

        # Apply the alt text value to all "image" media for this node.
        successful_additions = list()
        failed_additions = list()
        for media in media_list:
            if media["bundle"][0]["target_id"] == "image":
                media_id = media["mid"][0]["value"]
                result = patch_image_alt_text(self.ctx, media_id, row)

                if result == 200:
                    successful_additions.append(media_id)
                else:
                    failed_additions.append(media_id)
                    self.ctx["log"].error(
                        f'Alt text "{image_alt_text}" for media ID {media_id} (node ID {node_id}) not added; HTTP PATCH request returned status code {result} or could not access the media.'
                    )

        if len(successful_additions) == len(media_list):
            self.ctx["log"].info(
                f"Row {row_number}: Alt text '{image_alt_text}' for node ID {node_id} (image media IDs {', '.join(str(id) for id in successful_additions)}) successfully added.",
                log_only=self.ctx["config"]["progress_bar"],
            )
        else:
            self.ctx["log"].error(
                f'Alt text "{image_alt_text}" for node ID {node_id} (image media IDs {",".join(failed_additions)}) not added.',
                log_only=self.ctx["config"]["progress_bar"],
            )

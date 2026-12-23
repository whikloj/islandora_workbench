from typing import Union

import requests

from islandora_workbench.drupal.client import get_mid_from_media_url_alias
from islandora_workbench.drupal.media import remove_media_and_file
from islandora_workbench.drupal.utils import issue_request
from islandora_workbench.exceptions import WorkbenchException
from islandora_workbench.tasks import Task


class QuickDeleteMediaTask(Task):

    name = "quick_delete_media"
    is_use_csv = False

    def general_checks(self):
        pass

    def row_checks(self, row: Union[dict, str], row_number: int):
        pass

    def general_process(self):
        pass

    def row_process(self, row: Union[dict, str], row_number: int):
        self.ctx["log"].info("--quick_delete_media task started for " + row["media_id"])

        if self.ctx["config"]["standalone_media_url"] is False and not row[
            "media_id"
        ].endswith("/edit"):
            message = f"You need to add '/edit' to the end of your media URL (e.g. {row['media_id']}/edit)."
            self.ctx["log"].error(message)
            raise WorkbenchException(message)

        if self.ctx["config"]["standalone_media_url"] is True and row[
            "media_id"
        ].endswith("/edit"):
            message = f"You need to remove '/edit' to the end of your media URL."
            self.ctx["log"].error(message)
            raise WorkbenchException(message)

        ping_response = issue_request(
            self.ctx, "GET", row["media_id"] + "?_format=json"
        )
        if ping_response.status_code == 404:
            message = f"Cannot find {row['media_id']}. Please verify the media URL and try again."
            self.ctx["log"].error(
                message + f"HTTP response code was {ping_response.status_code}."
            )
            raise WorkbenchException(message)

        try:
            entity = ping_response.json()
            if "mid" not in entity:
                message = f"{row['media_id']} does not appear to be a media."
                self.ctx["log"].error(message)
                raise WorkbenchException(message)
        except requests.exceptions.JSONDecodeError:
            message = f"Could not decode JSON response from {row['media_id']}."
            self.ctx["log"].error(message)
            raise WorkbenchException(message)

        media_id = get_mid_from_media_url_alias(self.ctx, row["media_id"])
        media_delete_status_code = remove_media_and_file(self.ctx, media_id)
        if media_delete_status_code == 204:
            message = f"Media {row['media_id']} and associated file deleted."
            self.ctx["log"].info(message)
        else:
            message = f"Media {row['media_id']} and associated file not deleted. See Workbench log for more detail."
            self.ctx["log"].error(
                message,
                log_message=message
                + f"HTTP response code was {media_delete_status_code}.",
            )

        raise WorkbenchException(message)

    def rows(self):
        # Yield a single row with the media_id from the config for quick deletion.
        yield {"media_id": self.ctx["config"]["quick_delete_media_id"]}

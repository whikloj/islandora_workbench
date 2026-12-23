from typing import Union

import requests

from islandora_workbench.drupal.media import remove_media_and_file
from islandora_workbench.drupal.node import get_nid_from_url_alias
from islandora_workbench.drupal.utils import issue_request
from islandora_workbench.exceptions import WorkbenchException
from islandora_workbench.tasks import Task
from islandora_workbench.utils import value_is_numeric


class QuickDeleteNodeTask(Task):

    name = "quick_delete_node"
    is_use_csv = False

    def general_checks(self):
        pass

    def row_checks(self, row: Union[dict, str], row_number: int):
        pass

    def general_process(self):
        pass

    def row_process(self, row: Union[dict, str], row_number: int):
        self.ctx["log"].info("--quick_delete_node task started for " + row["node_id"])

        if value_is_numeric(row["node_id"]):
            response = issue_request(self.ctx, "GET", row["node_id"] + "?_format=json")
            if response.status_code != 200:
                message = f"Sorry, {row['node_id']} can't be accessed. Please confirm the node exists and is accessible to the user defined in your Workbench configuration."
                self.ctx["log"].error(
                    message,
                    log_message=message
                    + f" (HTTP response code was {response.status_code}.)",
                )
                raise WorkbenchException(message)
        else:
            node_id = get_nid_from_url_alias(self.ctx, row["node_id"])
            if node_id is False:
                message = f"Sorry, {row['node_id']} can't be accessed. Please confirm the node exists and is accessible to the user defined in your Workbench configuration."
                self.ctx["log"].error(message)
                raise WorkbenchException(message)
            else:
                row["node_id"] = node_id
                response = issue_request(
                    self.ctx,
                    "GET",
                    f'{self.ctx["config"]["host"]}/node/{row["node_id"]}'
                    + "?_format=json",
                )
                if response.status_code != 200:
                    message = f"Sorry, {row['node_id']} can't be accessed. Please confirm the node exists and is accessible to the user defined in your Workbench configuration."
                    self.ctx["log"].error(
                        message,
                        log_message=message
                        + f" (HTTP response code was {response.status_code}.)",
                    )
                    raise WorkbenchException(message)
        try:
            entity = response.json()
            if "type" in entity:
                if entity["type"][0]["target_type"] == "node_type":
                    media_messages = (
                        []
                    )  # Stores tuples of (message, success) for media deletion results.
                    # Delete the node's media first.
                    if self.ctx["config"]["delete_media_with_nodes"] is True:
                        media_endpoint = (
                            self.ctx["config"]["host"]
                            + "/node/"
                            + str(row["node_id"])
                            + "/media?_format=json"
                        )
                        media_response = issue_request(self.ctx, "GET", media_endpoint)
                        media_response_body = media_response.json()
                        for media in media_response_body:
                            if "mid" in media:
                                media_id = media["mid"][0]["value"]
                                media_delete_status_code = remove_media_and_file(
                                    self.ctx, media_id
                                )
                                if media_delete_status_code == 204:
                                    media_messages.append(
                                        (
                                            f'+ Media {self.ctx["config"]["host"]}/media/{media_id} deleted.',
                                            True,
                                        )
                                    )
                                else:
                                    media_messages.append(
                                        (
                                            f'+ Media {self.ctx["config"]["host"]}/media/{media_id} could not be deleted. HTTP response code was {media_delete_status_code}.',
                                            False,
                                        )
                                    )

                    # Then the node.
                    node_endpoint = (
                        self.ctx["config"]["host"]
                        + "/node/"
                        + str(row["node_id"])
                        + "?_format=json"
                    )
                    node_response = issue_request(self.ctx, "DELETE", node_endpoint)
                    if node_response.status_code == 204:
                        if self.ctx["config"]["progress_bar"] is False:
                            print("Node " + str(row["node_id"]) + " deleted.")
                        self.ctx["log"].info(
                            f"Node {row['node_id']} deleted.",
                            log_only=self.ctx["config"]["progress_bar"],
                        )
                    if self.ctx["config"]["delete_media_with_nodes"]:
                        for media_message in media_messages:
                            if media_message[1] is True:
                                self.ctx["log"].info(
                                    media_message[0],
                                    log_only=self.ctx["config"]["progress_bar"],
                                )
                            else:
                                self.ctx["log"].error(
                                    media_message[0],
                                    log_only=self.ctx["config"]["progress_bar"],
                                )
                    return

            message = f"{row['node_id']} does not appear to be a node."
            self.ctx["log"].error(message)
            raise WorkbenchException(message)
        except requests.exceptions.JSONDecodeError:
            message = f"Could not decode JSON response from {row['node_id']}."
            self.ctx["log"].error(message)
            raise WorkbenchException(message)

    def rows(self):
        # Yield a single row with the node_id from the config for quick deletion.
        yield {"node_id": self.ctx["config"]["quick_delete_node_id"]}

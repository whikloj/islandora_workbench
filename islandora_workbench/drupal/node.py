import copy
import json
import os
import re
from typing import Union

import requests

from islandora_workbench.drupal.utils import get_term_id_from_uri, issue_request
from islandora_workbench.utils import (
    value_is_numeric,
    integration_supports_field_bundle,
)


def create_node(ctx: dict, node_data: dict) -> tuple[dict, dict]:
    """Creates a node in Drupal using the provided node data.
    :param ctx: dict - The configuration settings and logging context.
    :param node_data: dict - The node data to be sent in the request body.
    :return: tuple(dict, dict) - A tuple of the created node's data or empty dict and a dict of response, keys include status_code and location.
    """
    node_headers = {"Content-Type": "application/json"}
    node_endpoint = "/node?_format=json"
    node_response = issue_request(
        ctx, "POST", node_endpoint, node_headers, node_data, None
    )
    response_dict = {
        "status_code": node_response.status_code,
        "location": node_response.headers.get("Location", None),
    }
    if node_response.status_code == 201:
        return node_response.json(), response_dict

    ctx["log"].error(
        "Problem creating node in Drupal. See log for details.",
        log_message=f"Problem in islandora_workbench.drupal.client::create_node: HTTP response code was {node_response.status_code}, response body was {node_response.content}",
    )
    ctx["log"].error(
        f'JSON request body used in previous POST to "{node_endpoint}" was {node_data}.',
        log_only=True,
    )
    return {}, response_dict


def update_node(ctx: dict, node_id: Union[int, str], node_data: dict) -> dict:
    """Updates a node in Drupal using the provided node data.
    :param ctx: dict - The configuration settings and logging context.
    :param node_id: int|str - The ID of the node to update.
    :param node_data: dict - The node data to be sent in the request body.
    :return: dict - A dict of response, keys include status_code, response_body and location.
    """
    node_headers = {"Content-Type": "application/json"}
    node_endpoint = f"{ctx['config']['host']}/node/{node_id}?_format=json"
    node_response = issue_request(
        ctx, "PATCH", node_endpoint, node_headers, node_data, None
    )
    response_dict = {
        "status_code": node_response.status_code,
        "location": node_response.headers.get("Location", None),
        "response_body": node_response.text,
    }
    if node_response.status_code == 200:
        return response_dict

    ctx["log"].error(
        "Problem updating node in Drupal. See log for details.",
        log_message=f"Problem in islandora_workbench.drupal.client::update_node: HTTP response code was {node_response.status_code}, response body was {node_response.content}",
    )
    ctx["log"].error(
        f'JSON request body used in previous PATCH to "{node_endpoint}" was {node_data}.',
        log_only=True,
    )
    return response_dict


def delete_node(ctx: dict, node_id: Union[int, str]) -> dict:
    """Deletes a node in Drupal.
    :param ctx: dict - The configuration settings and logging context.
    :param node_id: int|str - The ID of the node to delete.
    :return: dict - A dict of response, keys include status_code and response_body.
    """
    node_endpoint = ctx["config"]["host"] + "/node/" + str(node_id) + "?_format=json"
    node_response = issue_request(ctx, "DELETE", node_endpoint)
    return {
        "status_code": node_response.status_code,
        "response_body": node_response.text,
    }


def get_node_field_values(ctx: dict, nid: Union[int, str]) -> dict:
    """Get a node's field data so we can use it during PATCH updates, which replace a field's values.
    :param ctx: dict - The configuration settings and logging context.
    :param nid: int|str - The ID of the node to retrieve field values for
    :return: dict - A dict of response, keys include success, status_code and response_body.
    """
    if value_is_numeric(nid) is False:
        nid = get_nid_from_url_alias(ctx, nid)
    node_url = ctx["config"]["host"] + "/node/" + str(nid) + "?_format=json"
    response = issue_request(ctx, "GET", node_url)
    result = {
        "success": response.status_code == 200,
        "status_code": response.status_code,
        "response_body": response.json(),
    }
    return result


def get_media_from_node(ctx: dict, nid: str) -> dict:
    """Get the media list for a node.
    :param ctx: dict - The configuration settings and logging context.
    :param nid: str - Node ID of the node being linked to by the media.
    :return: dict - The media list json for the node.
    """
    url = f"/node/{nid}/media?_format=json"
    try:
        response = issue_request(ctx, "GET", url)
        return response.json()
    except Exception as e:
        message = f"Getting media list for \"{ctx['config']['host']}{url}\" returned an error."
        ctx["log"].error(
            message,
            log_message=f"{message} Detail: {e}",
        )
        return {}


def get_node_media_summary(ctx: dict, nid: str) -> str:
    """Generates a formatted summary of what media a node has.

    Params
    ----------
        ctx : dict
            The configuration settings and logging context.
        nid : string
            Node ID of the node being linked to by the media.
    Return
    ------
        str
            The summary.
    """
    media_list = get_media_from_node(ctx, nid)
    media_use_terms = [
        m["target_id"]
        for media in media_list
        if "field_media_use" in media
        for m in media["field_media_use"]
    ]
    media_use_terms.sort()
    return "; ".join(media_use_terms).strip()


def get_nid_from_url_alias(
    ctx: dict, url_alias_to_query: Union[str, int]
) -> Union[int, bool]:
    """Gets a node ID from a URL alias. This function also works on canonical
    URLs, e.g. https://localhost:8000/node/1648 and URL aliases without a hostname,
    e.g., /i_am_an_alias.

    Parameters
    ----------
    ctx : dict
        The configuration settings and logging context.
    url_alias_to_query : string
        The full URL alias (or canonical URL), including https://, etc.
    Returns
    -------
    int|boolean
        The node ID, or False if the URL cannot be found.
    """
    config = ctx["config"]
    if not url_alias_to_query:
        return False

    if url_alias_to_query.startswith("http"):
        # Drupal sometimes returns "http://" instead of "https://" in the "location"
        # response header. Check for that and replace it if necessary.
        if url_alias_to_query.startswith("http://") and config["host"].startswith(
            "https://"
        ):
            url_alias_to_query = re.sub(
                r"^http://", "https://", url_alias_to_query, flags=re.IGNORECASE
            )
        alias_query_url = f"{url_alias_to_query}?_format=json"
    else:
        alias_query_url = (
            f'{config["host"]}/{url_alias_to_query.lstrip("/")}?_format=json'
        )

    alias_query_response = issue_request(ctx, "GET", alias_query_url)
    if alias_query_response.status_code != 200:
        return False
    else:
        alias_query_node = alias_query_response.json()
        return alias_query_node["nid"][0]["value"]


def get_nid_from_url_without_config(url: str) -> Union[int, bool]:
    """Gets a node ID from a raw Drupal URL, with no accompanying config data. Useful
       within integration tests where the config is not directly accessible.

    Parameters
    ----------
    url : string
        The full URL alias (or canonical URL), including http://, etc.
    Returns
    -------
    int|boolean
        The node ID, or False if the URL cannot be found.
    """
    url = url + "?_format=json"
    response = requests.get(url, verify=False)
    if response.status_code != 200:
        return False
    else:
        media = json.loads(response.text)
        return media["nid"][0]["value"]


def get_node_title_from_nid(ctx: dict, node_id: str) -> Union[str, bool]:
    """Get node title from Drupal.

    Parameters
    ----------
    ctx : dict
        The configuration settings and logging context.
    node_id : string
        The node ID for the node title being fetched.
    Returns
    -------
    str|boolean
        The node title, or False if the URL does not return HTTP status 200.
    """
    config = ctx["config"]
    node_url = config["host"] + "/node/" + node_id + "?_format=json"
    node_response = issue_request(ctx, "GET", node_url)
    if node_response.status_code == 200:
        node_dict = json.loads(node_response.text)
        return node_dict["title"][0]["value"]
    else:
        return False


def set_model_from_extension(file_name: str, ctx: dict) -> Union[None, str, dict]:
    """Using configuration options, determine which Islandora Model value
    to assign to nodes created from files. Options are either a single model
    or a set of mappings from file extension to Islandora Model term ID.

    Parameters
    ----------
    file_name : str
        Filename that will be checked to determine Islandora Model value(s).
    ctx : dict
        The configuration settings and logging context.


    Returns
    -------
    None|str|dict
        None is returned if 'task' is not set to 'create_from_files'.

        str is returned if 'model' config value is set, a single model term ID is str returned.

        dict is returned if 'models' config value is set, a dict with a mapping of URIs or Islandora Model term ID(s)
        to file extension(s) is returned.
        TODO: There is a possibility in "models" we miss the two return statements. There should be a default.
    """
    if ctx["config"]["task"] != "create_from_files":
        return None

    if "model" in ctx["config"]:
        return ctx["config"]["model"]

    extension_with_dot = os.path.splitext(file_name)[1]
    extension = extension_with_dot[1:]
    normalized_extension = extension.lower()
    for model_tids in ctx["config"]["models"]:
        for tid, extensions in model_tids.items():
            if str(tid).startswith("http"):
                tid = get_term_id_from_uri(ctx, tid)
            if normalized_extension in extensions:
                return tid
            # If the file's extension is not listed in the config,
            # We use the term ID that contains an empty extension.
            if "" in extensions:
                return tid


def ping_node(
    ctx: dict,
    nid_to_ping: Union[str, int],
    method: str = "HEAD",
    return_json: bool = False,
    warn: bool = True,
) -> Union[bool, str]:
    """Ping the node to see if it exists.

    Note that HEAD requests do not return a response body.

    Parameters
    ----------
    ctx : dict
        The configuration settings and logging context.
    nid_to_ping : string|int
        Node ID/URL/alias of the node to be pinged.
    method: string, optional
        Either 'HEAD' or 'GET'.
    return_json: boolean, optional
        If True, return the entire response body to the caller.
    warn: boolean, optional
       If True, write a log entry.

    Returns
    ------
     boolean|str
        True if method is HEAD and node was found, the response JSON response
        body if method was GET. False if request returns a non-allowed status code.
    """
    config = ctx["config"]
    incoming_nid_to_ping = copy.copy(nid_to_ping)
    if nid_to_ping is False:
        if warn is True:
            ctx["log"].warning(
                "Can't perform node ping because the provided node ID was 'False'.",
                log_only=True,
            )
        return False

    if value_is_numeric(nid_to_ping) is False:
        nid_to_ping = get_nid_from_url_alias(ctx, nid_to_ping)
    url_to_ping = config["host"] + "/node/" + str(nid_to_ping) + "?_format=json"
    response = issue_request(ctx, method.upper(), url_to_ping)
    allowed_status_codes = [200, 301, 302]
    if response.status_code in allowed_status_codes:
        if return_json is True:
            return response.text
        else:
            return True
    else:
        if warn is True:
            ctx["log"].warning(
                f"({method.upper()}) ping on node {url_to_ping} (using node ID {incoming_nid_to_ping}) returned a {response.status_code} status code.",
                log_only=True,
            )
        return False


def ping_content_type(ctx: dict) -> int:
    """Ping the content_type set in the configuration to see if it exists.
    Parameters
    ----------
    ctx : dict
        The context dictionary containing configuration settings and logging context.
    Returns
    -------
    int
        The HTTP response code.
    """
    config = ctx["config"]
    url = (
        f"{config['host']}/islandora_workbench_integration/node_actions/entity_field_bundle/node/{config['content_type']}"
        if integration_supports_field_bundle(ctx)
        else (
            f"{config['host']}/islandora_workbench_integration/node_actions/entity_display/node/{config['content_type']}"
            if config["use_workbench_permissions"]
            else f"{config['host']}/entity/entity_form_display/node.{config['content_type']}.default?_format=json"
        )
    )

    return issue_request(ctx, "GET", url).status_code

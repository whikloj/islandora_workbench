import copy
import json

import re
import sys
import urllib.parse
from typing import Union, Optional, Literal

import requests
from cachetools import cached, LFUCache
from cachetools.keys import hashkey
from requests.models import parse_url

from islandora_workbench.drupal.utils import get_term_id_from_uri, issue_request
from islandora_workbench.exceptions import WorkbenchException
from islandora_workbench.utils import (
    integration_supports_field_bundle,
    clean_image_alt_text,
    value_is_numeric,
    convert_semver_to_number,
)

"""This file contains functions for sending or receiving data to/from Drupal and interpreting the responses."""


def ping_islandora(ctx: dict, print_message: bool = True) -> bool:
    """Connect to Islandora in prep for subsequent HTTP requests.

    Parameters
    ----------
    ctx : dict
        The context object.
    print_message : boolean, optional
        If set to True, after ping successfully performed, a status message is printed for the user.
    Returns
    -------
    None
    """

    # First, test a known request that requires Administrator-level permissions.
    url = ctx["config"]["host"] + "/islandora_workbench_integration/version"
    try:
        host_response = issue_request(ctx, "GET", url)
    except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as error:
        message = (
            "Workbench " + "timed out trying to reach "
            if isinstance(error, requests.exceptions.Timeout)
            else "cannot connect to "
            + ctx["config"]["host"]
            + '. Please verify the "host" setting in your configuration '
            + "and check your network connection."
        )
        ctx["log"].error(message)
        ctx["log"].error(error)
        raise WorkbenchException(error)

    not_authorized = [401, 403]
    if host_response.status_code in not_authorized:
        message = (
            "Workbench can connect to "
            + ctx["config"]["host"]
            + ' but the user "'
            + ctx["config"]["username"]
            + '" does not have sufficient permissions to continue, or the credentials are invalid.'
        )
        ctx["log"].error(message)
        raise WorkbenchException(message)

    if print_message:
        if ctx["config"]["secure_ssl_only"] is True:
            message = (
                "OK, connection to Drupal at " + ctx["config"]["host"] + " verified."
            )
        else:
            message = (
                "OK, connection to Drupal at "
                + ctx["config"]["host"]
                + " verified. Ignoring SSL certificates."
            )

        ctx["log"].info(message)


def verify_node_exists_by_key(ctx: dict, csv_row: dict) -> Union[str, bool]:
    """Query a View using a value from CSV (the "key") to see if the node exists.

    Parameters
    ----------
    ctx : dict
        The context dictionary containing the configuration and other relevant data.
    csv_row :
        A copy of the CSV row that represents the node we are interested in.

    Returns
    ------
     str|False
        The node ID if the node exists, False if the node doesn't exist, there are more than 1 node exists,
        or if there was a non-200 HTTP response.
    """
    endpoint_mapping = ctx["config"]["node_exists_verification_view_endpoint"]
    if len(csv_row[endpoint_mapping[0]]) == 0:
        row_id = csv_row[ctx["config"]["id_field"]]
        ctx["log"].warning(
            f'Can\'t verify node exists for item in row "{row_id}" since it has no value in its "{endpoint_mapping[0]}" CSV column.',
            log_only=True,
        )
        return False

    csv_value = copy.copy(csv_row[endpoint_mapping[0]])
    if ctx["config"]["subdelimiter"] in csv_value:
        csv_value_for_url = csv_value.replace(ctx["config"]["subdelimiter"], "%20")
    else:
        csv_value_for_url = csv_value

    view_url = f'{ctx["config"]["host"]}/{endpoint_mapping[1].lstrip("/")}?{endpoint_mapping[0]}={csv_value_for_url}'
    headers = {"Content-Type": "application/json"}
    response = issue_request(ctx, "GET", view_url, headers)
    if response.status_code == 200:
        body = response.json()
        if len(body) == 1:
            return body[0]["nid"]
        elif len(body) > 1:
            ctx["log"].warning(
                f'Query to View "{view_url}" found more than one node ({body}). CSV "{endpoint_mapping[0]}" value was {csv_row[endpoint_mapping[0]]}. Workbench skipped this CSV row.',
                log_only=True,
            )
        else:
            return False
    else:
        ctx["log"].warning(
            f"Query to View {view_url} encountered a problem: HTTP status code was {response.status_code}",
            log_only=True,
        )
        return False


def get_entity_fields(ctx: dict, entity_type: str, bundle_type: str) -> dict:
    """Get all the fields configured on a bundle.

    Parameters
    ----------
    ctx : dict
        The context dictionary containing the configuration and other relevant data.

    entity_type : string
        Values could be 'node', 'media', 'taxonomy_term', or 'paragraph'.
    bundle_type : string

    Returns
    -------
    dict
        If use_workbench_permissions is True and workbench version is >= 1.3.0, returns a dictionary with field names as keys, second level has keys 'config' and 'storage_config' with the Drupal data.
        Otherwise returns a dict with field names as keys and field names as values, e.g. {'field_name1': 'field_name1', 'field_name2': 'field_name2'}.

    """
    fields_endpoint = (
        f"{ctx['config']['host']}/islandora_workbench_integration/node_actions/entity_field_bundle/{entity_type}/{bundle_type}"
        if integration_supports_field_bundle(ctx)
        else (
            f"{ctx['config']['host']}/islandora_workbench_integration/node_actions/entity_display/{entity_type}/{bundle_type}"
            if ctx["config"]["use_workbench_permissions"]
            else f"{ctx['config']['host']}/entity/entity_form_display/{entity_type}.{bundle_type}.default?_format=json"
        )
    )
    response = issue_request(ctx, "GET", fields_endpoint)
    if response.status_code == 404:
        if ctx["config"]["use_workbench_permissions"] is True:
            # Could be because the Workbench Integration Module is not compatible with "use_workbench_permissions"
            # or because the specified content type doesn't exist.
            message = f"Workbench cannot determine if content type '{ctx['config']['content_type']}' exists on {ctx['config']['host']}."
        else:
            message = f"Content type '{ctx['config']['content_type']}' does not exist on {ctx['config']['host']}."
        ctx["log"].error(message, log_only=True)
        raise WorkbenchException(message)
    bundle_type_response = issue_request(ctx, "GET", fields_endpoint)
    # If a vocabulary has no custom fields (like the default "Tags" vocab), this query will
    # return a 404 response. So, we need to use an alternative way to check if the vocabulary
    # really doesn't exist.
    if bundle_type_response.status_code == 404 and entity_type == "taxonomy_term":
        fallback_fields_endpoint = (
            "/entity/taxonomy_vocabulary/" + bundle_type + "?_format=json"
        )
        fallback_bundle_type_response = issue_request(
            ctx, "GET", fallback_fields_endpoint
        )
        # If this request confirms the vocabulary exists, its OK to make some assumptions
        # about what fields it has.
        if fallback_bundle_type_response.status_code == 200:
            return {}

    fields = {}
    if bundle_type_response.status_code == 200:
        node_config_raw = bundle_type_response.json()
        if integration_supports_field_bundle(ctx):
            fields = node_config_raw
        else:
            fieldname_prefix = "field.field." + entity_type + "." + bundle_type + "."
            fields = {
                field_dependency.replace(
                    fieldname_prefix, ""
                ): field_dependency.replace(fieldname_prefix, "")
                for field_dependency in node_config_raw["dependencies"]["config"]
                if field_dependency.startswith(fieldname_prefix)
            }
    else:
        message = "Workbench cannot retrieve field definitions from Drupal."
        message_detail = ""
        if (
            ctx["config"]["task"] == "create_terms"
            or ctx["config"]["task"] == "update_terms"
        ):
            message_detail = f" Check that the vocabulary name identified in your vocab_id config setting is spelled correctly."
        elif (
            ctx["config"]["task"] == "create"
            or ctx["config"]["task"] == "create_from_files"
        ):
            message_detail = f" Check that the content type named in your content_type config setting is spelled correctly."
        ctx["log"].error(
            f"{message} See the log for more information.",
            log_message=f"{message}{message_detail} HTTP response code was {bundle_type_response.status_code}.",
        )
        raise WorkbenchException(message + " See the log for more information.")

    return fields


@cached(
    cache=LFUCache(128),
    key=lambda ctx, fieldname, entity_type, bundle_type: hashkey(
        fieldname, entity_type, bundle_type
    ),
)
def get_entity_field_config(
    ctx: dict, fieldname: str, entity_type: str, bundle_type: str
) -> str:
    """Get a specific field's configuration.

    Example query for taxonomy terms: /entity/field_config/taxonomy_term.islandora_media_use.field_external_uri?_format=json
    Parameters
    ----------
    :param ctx : dict
        The context dictionary containing the configuration settings and other context information.
    :param fieldname : string
        The machine name of the field whose configuration is being fetched.
    :param entity_type : string
        The Drupal entity type (i.e. 'node', 'media', or 'taxonomy_term').
    :param bundle_type : string
        The node content type, the vocabulary name, or the media type
    ----------
    :return: str
        The field configuration as a JSON string.
    """
    field_config_endpoint = (
        f"{ctx['config']['host']}/islandora_workbench_integration/node_actions/field_config/{entity_type}/{bundle_type}/{fieldname}"
        if ctx["config"]["use_workbench_permissions"]
        else f"{ctx['config']['host']}/entity/field_config/{entity_type}.{bundle_type}.{fieldname}?_format=json"
    )
    field_config_response = issue_request(ctx, "GET", field_config_endpoint)
    if field_config_response.status_code == 200:
        return field_config_response.text
    else:
        message = "Workbench cannot retrieve field definitions from Drupal. Please confirm that the Field, Field Storage, and Entity Form Display REST resources are enabled."
        ctx["log"].error(message, log_only=True)
        raise WorkbenchException(message)


@cached(
    cache=LFUCache(128),
    key=lambda ctx, fieldname, entity_type: hashkey(fieldname, entity_type),
)
def get_entity_field_storage(ctx: dict, fieldname: str, entity_type: str) -> str:
    """Get a specific field's storage configuration.

    Example query for taxonomy terms: /entity/field_storage_config/taxonomy_term.field_external_uri?_format=json
    Parameters
    ----------
    :param ctx : dict
        The context dictionary containing the configuration settings and other context information.
    :param fieldname : string
        The machine name of the field whose configuration is being fetched.
    :param entity_type : string
        The Drupal entity type (i.e. 'node', 'media', or 'taxonomy_term').
    ----------
    :return: str
        The field configuration as a JSON string.
    """
    field_storage_endpoint = (
        f"{ctx['config']['host']}/islandora_workbench_integration/node_actions/field_storage_config/{entity_type}/{fieldname}"
        if ctx["config"]["use_workbench_permissions"]
        else f"{ctx['config']['host']}/entity/field_storage_config/{entity_type}.{fieldname}?_format=json"
    )
    field_storage_response = issue_request(ctx, "GET", field_storage_endpoint)
    if field_storage_response.status_code == 200:
        return field_storage_response.text
    else:
        message = "Workbench cannot retrieve field definitions from Drupal. Please confirm that the Field, Field Storage, and Entity Form Display REST resources are enabled."
        ctx["log"].error(message, log_only=True)
        raise WorkbenchException(message)


@cached(
    cache=LFUCache(maxsize=20),
    key=lambda config, entity_type, bundle: f"{entity_type}:{bundle}",
)
def is_revisions_enabled(ctx: dict, entity_type: str, bundle: str):
    """Return True if the entity/bundle type has revisions enabled, False otherwise.

    Parameters:
        :param ctx: dict - The context dictionary containing the configuration and other relevant information.
        :param entity_type: str - The entity type (e.g., 'node', 'media').
        :param bundle: str - The entity's type (e.g., 'islandora_object', 'image').

    Returns:
        True if the type has revisions enabled, False otherwise.
    """
    if entity_type not in ["node", "media"]:
        ctx["log"].error(
            f"Invalid entity type {entity_type} passed to is_revisions_enabled function.",
            log_only=True,
        )
        return False
    entity_type_str = "node_type" if entity_type == "node" else "media_type"
    media_type_endpoint = (
        f"{ctx['config']['host']}/entity/{entity_type_str}/{bundle}?_format=json"
    )
    response = issue_request(ctx, "GET", media_type_endpoint)
    try:
        if response.status_code == 200:
            return response.json()["new_revision"]
        else:
            return False
    except requests.JSONDecodeError as e:
        ctx["log"].error(
            f"Error decoding JSON response from {media_type_endpoint}: {e}",
            log_only=True,
        )
        return False


def ping_url_alias(ctx: dict, url_alias: str) -> int:
    """Ping the URL alias to see if it exists. Return the status code.

    Parameters
    ----------
    ctx : dict
        The context dictionary containing the configuration and other relevant information.
    url_alias : str
        The string with the URL alias being pinged.
    Returns
    -------
    int
        HTTP status code.
    """
    url = ctx["config"]["host"] + url_alias + "?_format=json"
    response = issue_request(ctx, "GET", url)
    return response.status_code


def ping_view_endpoint(ctx: dict, view_url: str) -> int:
    """Verifies that the View REST endpoint is accessible.

    Parameters
    ----------
    ctx : dict
        The context dictionary containing the configuration and other relevant information.
    view_url
        The View's REST export path.
    Returns
    -------
    int
        The HTTP response code.

    Note: This checks specifically for 401 (the confirmed failure code) rather
    than any non-200 result, as a deliberately conservative first step — if another
    failure mode surfaces later (e.g. a different status code from a different Drupal
    configuration), this condition may need broadening to catch it too.
    """
    status_code = issue_request(ctx, "HEAD", view_url).status_code
    if status_code == 401:
        status_code = issue_request(ctx, "GET", view_url).status_code
    return status_code


def ping_entity_reference_view_endpoint(
    ctx: dict, fieldname: str, handler_settings: dict
) -> bool:
    """Verifies that the REST endpoint of the View is accessible. The path to this endpoint
    is defined in the configuration file's 'entity_reference_view_endpoints' option.

    Necessary for entity reference fields configured as "Views: Filter by an entity reference View".
    Unlike Views endpoints for taxonomy entity reference fields configured using the "default"
    entity reference method, the Islandora Workbench Integration module does not provide a generic
    Views REST endpoint that can be used to validate values in this type of field.

    Parameters
    ----------
    ctx : dict
        The context dictionary containing the configuration and other relevant information.
    fieldname : string
        The name of the Drupal field.
    handler_settings : dict (NOT USED)
        The handler_settings values from the field's configuration.
        # handler_settings': {'view': {'view_name': 'mj_entity_reference_test', 'display_name': 'entity_reference_1', 'arguments': []}}
    Returns
    -------
    bool
        True if the REST endpoint is accessible, False if not.
    """
    if "entity_reference_view_endpoints" not in ctx["config"]:
        ctx["log"].warning(
            "The 'entity_reference_view_endpoints' option in your configuration file does not contain any field-Views endpoint mappings.",
            log_only=True,
        )
        return False
    else:
        endpoint_mappings = ctx["config"]["entity_reference_view_endpoints"]
        if fieldname not in endpoint_mappings:
            ctx["log"].warning(
                f'The field "{fieldname}" is not in your "entity_reference_view_endpoints" configuration option.',
                log_only=True,
            )
            return False

        # E.g., "http://localhost:8000/issue_452_test?name=xxx&_format=json"
        url = f'{ctx["config"]["host"]}{endpoint_mappings[fieldname]}?name=xxx&_format=json'
        response = issue_request(ctx, "GET", url)
        if response.status_code == 200:
            return True
        else:
            ctx["log"].warning(
                f"View REST export ping (GET) on {url} returned a {response.status_code} status code",
                log_only=True,
            )
            return False


def ping_media_bundle(ctx: dict, bundle_name: str) -> int:
    """Ping the Media bundle/type to see if it exists. Return the status code,
    a 200 if it exists or a 404 if it doesn't exist or the Media Type REST resource
    is not enabled on the target Drupal.

    Parameters
    ----------
    ctx : dict
        The context dictionary containing the configuration and other relevant information.
    bundle_name : str
        Media bundle/type to be pinged.
    Returns
    -------
    int
        The HTTP response code.
    """
    config = ctx["config"]
    url = (
        config["host"]
        + f"/islandora_workbench_integration/media_actions/entity_type/{bundle_name}"
        if integration_supports_field_bundle(ctx)
        else config["host"] + "/entity/media_type/" + bundle_name + "?_format=json"
    )
    response = issue_request(ctx, "GET", url)
    return response.status_code


def ping_media(
    ctx: dict,
    mid: Union[int, str],
    method: str = "HEAD",
    return_json: bool = False,
    warn: bool = True,
) -> Union[bool, dict]:
    """Ping the media to see if it exists.

    Note that HEAD requests do not return a response body.

    Parameters
    ----------
    ctx : dict
        The context dictionary containing the configuration and other relevant information.
    mid :
        Media ID of the media to be pinged. Could be a numeric media ID or a full URL to the media.
    method: string, optional
        Either 'HEAD' or 'GET'.
    return_json: boolean, optional
    warn: boolean, optional

    Returns
    ------
     boolean|dict
        True if method is HEAD and node was found, the response JSON response
        body if method was GET. False if request returns a non-allowed status code.
    """
    config = ctx["config"]
    if value_is_numeric(mid) is False:
        mid = get_mid_from_media_url_alias(ctx, mid)

    if config["standalone_media_url"] is True:
        url = config["host"] + "/media/" + str(mid) + "?_format=json"
    else:
        url = config["host"] + "/media/" + str(mid) + "/edit?_format=json"

    response = issue_request(ctx, method.upper(), url)
    allowed_status_codes = [200, 301, 302]
    if response.status_code in allowed_status_codes:
        if return_json:
            return response.json()
        else:
            return True
    else:
        if warn:
            ctx["log"].warning(
                f"Media ping ({method.upper()}) on {url} returned a {response.status_code} status code.",
            )
        return False


@cached(
    cache=LFUCache(maxsize=20),
    key=lambda ctx, term_id: hashkey(ctx["config"]["host"], term_id),
)
def get_term_name(ctx: dict, term_id: Union[int, str]) -> Union[str, bool]:
    """Get the term's name and return it. If the term doesn't exist, return False.
    Parameters
    :param ctx: dict - The context dictionary containing the configuration and other relevant information.
    :param term_id: int|string - The term ID.
    :return: str|bool - The term name, or False if the term doesn't exist.
    """
    url = f'{ctx["config"]["host"]}/taxonomy/term/{str(term_id).strip()}?_format=json'
    response = issue_request(ctx, "GET", url)
    if response.status_code == 200:
        term_data = response.json()
        return term_data["name"][0]["value"]
    else:
        ctx["log"].warning(
            f'Query for term ID "{term_id}" returned a {response.status_code} status code.'
        )
        return False


@cached(
    cache=LFUCache(maxsize=20),
    key=lambda ctx, term_id: hashkey(ctx["config"]["host"], term_id),
)
def get_term_uri(ctx: dict, term_id: Union[int, str]) -> Union[str, None, bool]:
    """Get the term's URI and return it. If the term or URI doesn't exist, return False.
    If the term has no URI, return None.
    Parameters
    :param ctx: dict - The context dictionary containing the configuration and other relevant information.
    :param term_id: int|string - The term ID.
    :return: str|bool|None - The term URI, or None if there isn't one or False if the term doesn't exist.
    """
    url = f'{ctx["config"]["host"]}/taxonomy/term/{str(term_id).strip()}?_format=json'
    response = issue_request(ctx, "GET", url)
    if response.status_code == 200:
        term_data = response.json()
        if "field_external_uri" in term_data:
            uri = term_data["field_external_uri"][0]["uri"]
            return uri
        elif "field_authority_link" in term_data:
            uri = term_data["field_authority_link"][0]["uri"]
            return uri
        else:
            ctx["log"].warning(
                f'Query for term ID "{term_id}" does not have either a field_authority_link or field_exteral_uri field.'
            )
            return None
    else:
        ctx["log"].warning(
            f'Query for term ID "{term_id}" returned a {response.status_code} status code.'
        )
        return False


@cached(
    cache=LFUCache(maxsize=20),
    key=lambda ctx, term_id: hashkey(ctx["config"]["host"], term_id),
)
def get_term_vocab(ctx: dict, term_id: Union[int, str]) -> Union[str, bool]:
    """Get the term's parent vocabulary ID and return it. If the term doesn't
    exist, return False.
    Parameters
    :param ctx: dict - The context dictionary containing the configuration and other relevant information.
    :param term_id: int|string - The term ID.
    :return: str|bool - The vocabulary ID, or False if the term doesn't exist.
    """
    url = f'{ctx["config"]["host"]}/taxonomy/term/{str(term_id).strip()}?_format=json'
    response = issue_request(ctx, "GET", url)
    if response.status_code == 200:
        term_data = response.json()
        return term_data["vid"][0]["target_id"]
    else:
        ctx["log"].warning(
            f'Query for term ID "{term_id}" returned a {response.status_code} status code'
        )
        return False


@cached(
    cache=LFUCache(maxsize=20),
    key=lambda ctx, vocab_id, term_name_to_find: hashkey(
        ctx["config"]["host"],
        vocab_id,
        term_name_to_find,
        ctx["config"].get("check", False),
    ),
)
def find_term_in_vocab(
    ctx: dict, vocab_id: str, term_name_to_find: str
) -> Union[int, bool]:
    """Query the Term from term name View using the vocab_id to see if term_name_to_find is
    is found in that vocabulary. If so, returns the term ID; if not returns False. If
    more than one term found, returns the term ID of the first one. Also populates global
    lists of terms (checked_terms and newly_created_terms) to reduce queries to Drupal.
    Parameters
    ----------
    ctx : dict
        The configuration settings defined by workbench_config.get_config().
    vocab_id: string
        The vocabulary ID to use in the query to find the term.
    term_name_to_find: string
        The term name from CSV.
    Returns
    -------
    int|boolean
        The term ID, existing or newly created. Returns False if term name
        is not found (or config['validate_terms_exist'] is False).
    """
    if ctx["config"].get("check", False) is True:
        # todo: move this check outside to the calling function.
        if ctx["config"]["validate_terms_exist"] is False:
            return False

        # Attempt to detect term names (including typed relation taxonomy terms) that are namespaced. Some term names may
        # contain a colon (which is used in the incoming CSV to seprate the vocab ID from the term name). If there is
        # a ':', maybe it's part of the term name and it's not namespaced. To find out, split term_name_to_find
        # and compare the first segment with the vocab_id.
        if ":" in term_name_to_find:
            original_term_name_to_find = copy.copy(term_name_to_find)
            [tentative_vocab_id, tentative_term_name] = term_name_to_find.split(
                ":", maxsplit=1
            )
            if tentative_vocab_id.strip() == vocab_id.strip():
                term_name_to_find = tentative_term_name
            else:
                term_name_to_find = original_term_name_to_find

        """
        # Namespaced terms (inc. typed relation terms): if a vocabulary namespace is present, we need to split it out
        # from the term name. This only applies in --check since namespaced terms are parsed in prepare_term_id().
        # Assumptions: the term namespace always directly precedes the term name, and the term name may
        # contain a colon. See https://github.com/mjordan/islandora_workbench/issues/361 for related logic.
        namespaced = re.search(':', term_name_to_find)
        if namespaced:
            namespaced_term_parts = term_name_to_find.split(':')
            # Assumption is that the term name is the last part, and the namespace is the second-last.
            term_name_to_find = namespaced_term_parts[-1]
            vocab_id = namespaced_term_parts[-2]
        """

        # Skipping this and caching the entire function instead.
        # term_name_for_check_matching = term_name_to_find.lower().strip()
        # for checked_term in checked_terms:
        #    if (
        #        checked_term["vocab_id"] == vocab_id
        #        and checked_term["name_for_matching"] == term_name_for_check_matching
        #    ):
        #        if value_is_numeric(checked_term["tid"]):
        #            return checked_term["tid"]
        #        else:
        #            return False

    # Skipping this and caching the entire function instead.
    # for newly_created_term in newly_created_terms:
    #    if (
    #        newly_created_term["vocab_id"] == vocab_id
    #        and newly_created_term["name_for_matching"]
    #        == term_name_to_find.lower().strip()
    #    ):
    #        return newly_created_term["tid"]

    url = (
        ctx["config"]["host"]
        + "/term_from_term_name?vocab="
        + vocab_id.strip()
        + "&name="
        + urllib.parse.quote_plus(term_name_to_find.strip())
        + "&_format=json"
    )
    response = issue_request(ctx, "GET", url)
    if response.status_code == 200:
        term_data = response.json()
        # Term name is not found.
        if len(term_data) == 0:
            return False
        elif len(term_data) > 1:
            ctx["log"].warning(
                "Warning: See log for important message about duplicate terms within the same vocabulary.",
                log_message=f'Query for term "{term_name_to_find}" found {len(term_data)} terms with that name in the {vocab_id} vocabulary. Workbench is choosing the first term ID ({term_data[0]["tid"][0]["value"]}).',
            )
            return term_data[0]["tid"][0]["value"]
        # Term name is found.
        else:
            return term_data[0]["tid"][0]["value"]
    else:
        ctx["log"].warning(
            f'Query for term "{term_name_to_find}" in vocabulary "{vocab_id}" returned a {response.status_code} status code',
        )
        return False


def get_all_representations_of_term(
    ctx: dict,
    vocab_id: Optional[str] = None,
    name: Optional[str] = None,
    term_id: Optional[int] = None,
    uri: Optional[str] = None,
) -> Union[dict, bool]:
    """Parameters
    ----------
    ctx : dict
        The context dictionary containing the configuration and other relevant information.
    vocab_id: string, optional
        The vocabulary ID to use in the query to find the term. Required if 'name' is the other arguments.
    name: string, optional
        The term name.
    term_id: int, optional
        The term ID. Does not require any other named arguments, since term IDs are unique.
    uri: string, optional
        The term URI. Does not require any other named arguments, since term IDs (in theory) are unique.
    Returns
    -------
    dict/False
        A dictionary containing keys 'term_id', 'name', and 'uri'. False if there is insufficient
        information to get all representations of the term.
    """
    if term_id is not None and value_is_numeric(term_id):
        name = get_term_name(ctx, term_id)
        uri = get_term_uri(ctx, term_id)
    elif name is not None:
        if vocab_id is None:
            return False
        term_id = find_term_in_vocab(ctx, vocab_id, name)
        uri = get_term_uri(ctx, term_id)
    elif uri is not None:
        term_id = get_term_id_from_uri(ctx, uri)
        name = get_term_name(ctx, term_id)

    return {"term_id": term_id, "name": name, "uri": uri}


def send_to_term_endpoint(ctx: dict, term: dict):
    """Sends a term to the Drupal taxonomy/term endpoint.
    Parameters
    :param ctx: dict - The context dictionary containing the configuration and other relevant information.
    :param term: dict - The term to create.
    :return: int|False - The term ID if the term was created, False otherwise.
    """
    term_endpoint = ctx["config"]["host"] + "/taxonomy/term?_format=json"
    headers = {"Content-Type": "application/json"}
    response = issue_request(ctx, "POST", term_endpoint, headers, term, None)
    if response.status_code == 201:
        term_response_body = response.json()
        tid = term_response_body["tid"][0]["value"]
        if (
            ctx["config"]["task"] == "create" or ctx["config"]["task"] == "update"
        ) and ctx["config"]["log_term_creation"] is True:
            ctx["log"].info(
                f'Term {tid} ("{term["name"][0]["value"]}") added to vocabulary "{term["vid"][0]["target_id"]}".'
            )
        if ctx["config"]["task"] == "create_terms":
            ctx["log"].info(
                f'Term {tid} ("{term["name"][0]["value"]}") added to vocabulary "{term["vid"][0]["target_id"]}".'
            )
        return tid
    else:
        ctx["log"].warning(
            f"Term '{term['name'][0]['value']}' not created, see log for more details.",
            log_message=f"Term '{term['name'][0]['value']}' not created, HTTP response code was {response.status_code}, response body was {response.text}.",
        )
        ctx["log"].error(
            f'JSON request body used in previous POST to "{term_endpoint}" was {term}.',
            log_only=True,
        )

        return False


# todo: no current use of this function.
def get_term_uuid(ctx: dict, term_id: Union[int, str]) -> str:
    """Given a term ID, get the term's UUID.
    Parameters
    :param ctx: dict - The context dictionary containing the configuration and other relevant information.
    :param term_id: int|string - The term ID.
    :return: str - The term UUID.
    """
    term_url = (
        ctx["config"]["host"] + "/taxonomy/term/" + str(term_id) + "?_format=json"
    )
    response = issue_request(ctx, "GET", term_url)
    term = response.json()
    uuid = term["uuid"][0]["value"]

    return uuid


def create_url_alias(ctx: dict, node_id: Union[int, str], url_alias: str) -> None:
    """Creates a URL alias for the given node ID.
    Parameters
    :param ctx: dict - The context dictionary containing the configuration and other relevant information.
    :param node_id: int|string - The node ID.
    :param url_alias: string - The desired URL alias.
    """
    json_params = {
        "path": [{"value": "/node/" + str(node_id)}],
        "alias": [{"value": url_alias}],
    }

    headers = {"Content-Type": "application/json"}
    response = issue_request(
        ctx,
        "POST",
        ctx["config"]["host"] + "/entity/path_alias?_format=json",
        headers,
        json_params,
        None,
    )
    if response.status_code != 201:
        ctx["log"].error(
            f"URL alias '{url_alias}' not created for node {ctx['config']['host']}/node/{node_id}, HTTP response code was {response.status_code} (it might already exist)."
        )


def get_mid_from_media_url_alias(ctx: dict, url_alias: str) -> Union[int, bool]:
    """Gets a media ID from a media URL alias. This function also works
    with canonical URLs, e.g. http://localhost:8000/media/1234.

    Parameters
    ----------
    ctx : dict
        The context dictionary containing the configuration and other relevant information.
    url_alias : string
        The full URL alias (or canonical URL), including http://, etc.
    Returns
    -------
    int|boolean
        The media ID, or False if the URL cannot be found.
    """
    config = ctx["config"]
    # Drupal sometimes returns "http://" instead of "https://" in the "location"
    # response header. Check for that and replace it if necessary.
    parsed = parse_url(url_alias)
    if parsed.scheme == "http" and config["host"].startswith("https://"):
        url_alias = re.sub(r"^http://", "https://", url_alias, flags=re.IGNORECASE)
        url_alias = f"{url_alias}{parsed.path}"

    url = url_alias + "?_format=json"
    response = issue_request(ctx, "GET", url)
    if response.status_code != 200:
        return False
    else:
        media = response.json()
        return media["mid"][0]["value"]


def get_tid_from_term_url_alias(ctx: dict, url_alias: str) -> Union[int, bool]:
    """Gets a term ID from a term URL alias. This function also works
    with canonical URLs, e.g. http://localhost:8000/taxonomy/term/1234.

    Parameters
    ----------
    ctx : dict
        The context dictionary containing the configuration and other relevant information.
    url_alias : string
        The full URL alias (or canonical URL), including http://, etc.
    Returns
    -------
    int|boolean
        The term ID, or False if the URL cannot be found.
    """
    # Drupal sometimes returns "http://" instead of "https://" in the "location"
    # response header. Check for that and replace it if necessary.
    if url_alias.startswith("http://") and ctx["config"]["host"].startswith("https://"):
        url_alias = re.sub(r"^http://", "https://", url_alias, flags=re.IGNORECASE)

    url = url_alias + "?_format=json"
    response = issue_request(ctx, "GET", url)
    if response.status_code != 200:
        return False
    else:
        term = response.json()
        return term["tid"][0]["value"]


def ping_uid(ctx: dict, uid: Union[int, str]) -> bool:
    """Ping the user to see if it exists.

    Parameters
    ----------
    ctx : dict
        The context dictionary containing the configuration and other relevant information.
    uid : int|str
        User ID of the user to be pinged. Could be a numeric user ID or a full URL to the user.

    Returns
    -------
    boolean
        True if the user exists, False if not.
    """
    url = f'{ctx["config"]["host"]}/user/{uid}?_format=json'
    response = issue_request(ctx, "GET", url)
    if response.status_code == 200:
        return True
    else:
        return False


def get_drupal_core_version(ctx: dict) -> Union[str, Literal[False]]:
    """Get Drupal's version number.

    Parameters
    ----------
    ctx : dict
        The context dictionary containing the configuration settings.
    Returns
    -------
    string|False
        The Drupal core version number string (i.e., may contain -dev, etc.).
    """
    url = ctx["config"]["host"] + "/islandora_workbench_integration/core_version"
    response = issue_request(ctx, "GET", url)
    if response.status_code == 200:
        version_body = response.json()
        return version_body["core_version"]
    else:
        ctx["log"].warning(
            f"Attempt to get Drupal core version number returned a {response.status_code} status code"
        )
        return False


def patch_image_alt_text(
    ctx: dict, media_id: Union[int, str], csv_row: dict
) -> Union[int, bool]:
    """Patch the alt text value for an image media. Use the parent node's title
    unless the CSV record contains an image_alt_text field with something in it.
    Parameters
    :param ctx: dict - The configuration settings and logging context.
    :param media_id: int|str - The media ID to patch.
    :param csv_row: dict - The CSV row of the parent node.
    :return: int|bool - The HTTP status code from the PATCH request, or False on failure.
    """
    if not ("title" in csv_row.keys() or "image_alt_text" in csv_row.keys()):
        ctx["log"].warning(
            f'CSV row "{csv_row}" does not contain either a "title" or "image_alt_text" field, so no alt text will be added to image media.'
        )
        return False

    if ctx["config"]["standalone_media_url"] is True:
        media_endpoint = f"{ctx['config']['host']}/media/{media_id}?_format=json"
    else:
        media_endpoint = f"{ctx['config']['host']}/media/{media_id}/edit?_format=json"

    get_media_headers = {"Content-Type": "application/json"}
    get_media_response = issue_request(ctx, "GET", media_endpoint, get_media_headers)
    if get_media_response.status_code == 200:
        get_media_response_body = json.loads(get_media_response.text)
        field_media_image_target_id = get_media_response_body["field_media_image"][0][
            "target_id"
        ]
    else:
        ctx["log"].error(
            f"Media {media_endpoint} returned an HTTP status code of {get_media_response.status_code}."
        )
        return False

    alt_text = ""
    if "title" in csv_row.keys() and len(csv_row["title"].strip()) > 0:
        alt_text = clean_image_alt_text(csv_row["title"])
    if (
        "image_alt_text" in csv_row.keys()
        and len(csv_row["image_alt_text"].strip()) > 0
    ):
        alt_text = clean_image_alt_text(csv_row["image_alt_text"])
    # "image_alt_text" can be in "create", "add_alt_text", or "update_alt_text" input CSV.

    media_json = {
        "bundle": [{"target_id": "image"}],
        "field_media_image": [
            {"target_id": field_media_image_target_id, "alt": alt_text}
        ],
    }

    patch_media_headers = {"Content-Type": "application/json"}
    patch_media_response = issue_request(
        ctx, "PATCH", media_endpoint, patch_media_headers, media_json
    )

    if patch_media_response.status_code != 200:
        ctx["log"].error(f"Alt text for image media {media_endpoint} not updated.")

    return patch_media_response.status_code


def get_term_field_values(ctx: dict, term_id: str):
    """Get a term's field data so we can use it during PATCH updates,
    which replace a field's values.
    Parameters
    :param ctx: dict - The context dictionary containing the configuration and other relevant information.
    :param term_id: string - The term ID whose field data is being requested.
    """
    url = f'{ctx["config"]["host"]}/taxonomy/term/{term_id}?_format=json'
    response = issue_request(ctx, "GET", url)
    term_fields = response.json()
    return term_fields


def check_drupal_core_version(ctx: dict) -> None:
    """Used during --check to verify if the minimum required Drupal version for workbench is being used.

    Parameters
    ----------
    ctx : dict
        The context dictionary containing the configuration settings.
    Returns
    -------
    None
    """
    drupal_core_version = get_drupal_core_version(ctx)
    if drupal_core_version is False:
        message = "Workbench cannot determine Drupal's version number."
        ctx["log"].error(message)
        raise WorkbenchException(f"Error: {message}")

    core_version_number = convert_semver_to_number(drupal_core_version)
    if core_version_number < tuple([8, 6]):
        message = f"Media creation in your version of Drupal ({drupal_core_version}) is less reliable than in Drupal 8.6 or higher."
        ctx["log"].warning(message)


def service_file_present(ctx: dict, input_str: str) -> bool:
    """Checks whether the input string contains the ServiceFile use term,
    or its ID or URI.
    Parameters
    :param ctx: dict - The context dictionary containing the configuration and other relevant information.
    :param input_str: string - The input string to check.
    :return: bool - True if the ServiceFile use term is present, False if not.
    """
    service_uri = "http://pcdm.org/use#ServiceFile"
    candidates = input_str.split("|")
    for candidate in candidates:
        candidate = candidate.strip()
        if candidate == service_uri:
            return True
        if candidate.isnumeric():
            if get_term_uri(ctx, candidate) == service_uri:
                return True
        name_data = get_all_representations_of_term(
            ctx, vocab_id="islandora_media_use", name=candidate
        )
        if name_data["uri"] and name_data["uri"] == service_uri:
            return True
    return False

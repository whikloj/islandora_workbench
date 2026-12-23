import copy
import json
import logging
import os
import re
import shutil
import time
from pathlib import Path
from typing import OrderedDict, Any, Union, Optional
from urllib.parse import urlparse

import requests
import requests_cache
from requests.adapters import HTTPAdapter
from urllib3 import Retry

from islandora_workbench.drupal import FILE_FIELDS
from islandora_workbench.exceptions import WorkbenchException
from islandora_workbench.utils import (
    get_remote_file_extension,
    get_deduped_file_path,
    value_is_numeric,
    get_additional_files_config,
)


def validate_language_code(langcode: str) -> bool:
    """Validates that 'langcode' is one of Drupal's supported language codes.
    :param langcode: str - The language code to validate.
    :return: bool - True if 'langcode' is valid, False if not.
    """
    # Drupal's language codes.
    codes = [
        "af",
        "am",
        "ar",
        "ast",
        "az",
        "be",
        "bg",
        "bn",
        "bo",
        "bs",
        "ca",
        "cs",
        "cy",
        "da",
        "de",
        "dz",
        "el",
        "en",
        "en-x-simple",
        "eo",
        "es",
        "et",
        "eu",
        "fa",
        "fi",
        "fil",
        "fo",
        "fr",
        "fy",
        "ga",
        "gd",
        "gl",
        "gsw-berne",
        "gu",
        "he",
        "hi",
        "hr",
        "ht",
        "hu",
        "hy",
        "id",
        "is",
        "it",
        "ja",
        "jv",
        "ka",
        "kk",
        "km",
        "kn",
        "ko",
        "ku",
        "ky",
        "lo",
        "lt",
        "lv",
        "mg",
        "mk",
        "ml",
        "mn",
        "mr",
        "ms",
        "my",
        "ne",
        "nl",
        "nb",
        "nn",
        "oc",
        "pa",
        "pl",
        "pt-pt",
        "pt-br",
        "ro",
        "ru",
        "sco",
        "se",
        "si",
        "sk",
        "sl",
        "sq",
        "sr",
        "sv",
        "sw",
        "ta",
        "ta-lk",
        "te",
        "th",
        "tr",
        "tyv",
        "ug",
        "uk",
        "ur",
        "vi",
        "xx-lolspeak",
        "zh-hans",
        "zh-hant",
    ]
    if langcode in codes:
        return True
    else:
        return False


def download_remote_file(
    ctx: dict, url: str, file_fieldname: str, node_csv_row: dict, node_id: str
):
    """Download a remote file to a local temporary directory.
    :param ctx: dict - The context dictionary containing configuration, logging and other relevant information.
    :param url: str - The URL of the remote file to download.
    :param file_fieldname: str - The name of the CSV column containing the filename.
    :param node_csv_row: dict - The CSV row for the current item.
    :param node_id: str - The node ID of the node being processed.
    :return: str|bool - The path to the downloaded file, or False on failure
    """
    headers = {"User-Agent": ctx["config"]["user_agent"]}

    sections = urlparse(url)
    try:
        cookies = {
            ctx["config"]["remote_file_cookie_name"]: ctx["config"][
                "remote_file_cookie_value"
            ]
        }
        if ctx["config"]["secure_ssl_only"] is False:
            requests.packages.urllib3.disable_warnings()
        # Do not cache the responses for downloaded files in requests_cache
        with requests_cache.disabled():
            response = requests.get(
                url,
                allow_redirects=True,
                stream=True,
                verify=ctx["config"]["secure_ssl_only"],
                headers=headers,
                cookies=cookies,
            )
    except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as error:
        message = (
            "Workbench "
            + (
                "timed out trying to reach "
                if isinstance(error, requests.exceptions.Timeout)
                else "cannot connect to "
            )
            + sections.netloc
            + " while connecting to "
            + url
            + ". Please verify that URL and check your network connection."
        )
        ctx["log"].error(message)
        ctx["log"].error(error, log_only=True)
        return False

    downloaded_file_path = get_preprocessed_file_path(
        ctx, file_fieldname, node_csv_row, node_id
    )
    with open(downloaded_file_path, "wb+") as output_file:
        for chunk in response.iter_content(chunk_size=8192):
            if chunk:
                output_file.write(chunk)

    return downloaded_file_path


def get_preprocessed_file_path(
    ctx: dict,
    file_fieldname: str,
    node_csv_row: dict,
    node_id: str = None,
    make_dir: bool = True,
) -> str:
    """For remote/downloaded files (other than from providers defined in config['oembed_providers]),
    generates the path to the local temporary copy and returns that path. For local files or oEmbed URLs,
    just returns the value of node_csv_row['file'].
    Parameters
        ----------
        ctx : dict
            The context dictionary containing configuration, logging and other relevant information.
        file_fieldname: string
            The name of the CSV column containing the filename.
        node_csv_row : dict
            The CSV row for the current item.
        node_id: string
            The node ID of the node being processed.
        make_dir: bool
            Whether or not to create a directory for the node's files.
        Returns
        -------
        string
            The path (absolute or relative) to the file.
    """
    file_path_from_csv = node_csv_row[file_fieldname].strip()
    id_field = ctx["config"]["id_field"]
    if not id_field:
        if ctx["config"]["task"] == "add_media":
            id_field = "node_id"
        elif ctx["config"]["task"] in ["update_media", "update_media_by_node"]:
            id_field = "media_id"

    # Test whether file_path_from_csv is from one of the oEmbed providers
    # and if so, return it here.
    for oembed_provider in ctx["config"]["oembed_providers"]:
        for provider_url, mtype in oembed_provider.items():
            if file_path_from_csv.startswith(provider_url):
                return file_path_from_csv

    # It's a remote file.
    if file_path_from_csv.startswith("http"):
        if id_field not in node_csv_row:
            message = f'Cannot determine subdirectory for file "{file_path_from_csv}" because CSV column "{id_field}" is missing.'
            ctx["log"].error(message)
            raise WorkbenchException(message)
        subdir = os.path.join(
            ctx["config"]["temp_dir"],
            re.sub("[^A-Za-z0-9]+", "_", str(node_csv_row[id_field])),
        )
        if make_dir:
            Path(subdir).mkdir(parents=True, exist_ok=True)

        if "check" in ctx["config"].keys() and ctx["config"]["check"] is True:
            try:
                os.rmdir(subdir)
            except OSError as e:
                # This can happen if subdirectories from previous runs of Workbench exist.
                shutil.rmtree(subdir)
                ctx["log"].warning(
                    f'Subdirectory "{subdir}" could not be deleted: {e}.'
                )

        remote_extension_with_dot = get_remote_file_extension(
            ctx["config"], file_path_from_csv
        )
        remote_filename_parts = os.path.splitext(file_path_from_csv)

        if (
            "use_node_title_for_remote_filename" in ctx["config"]
            and ctx["config"]["use_node_title_for_remote_filename"] is True
        ):
            filename = re.sub("[^A-Za-z0-9]+", "_", node_csv_row["title"])
            filename = filename.strip("_")
            downloaded_file_path = os.path.join(
                subdir, filename + remote_extension_with_dot
            )
        elif (
            "use_nid_in_remote_filename" in ctx["config"]
            and ctx["config"]["use_nid_in_remote_filename"] is True
        ):
            filename = f"{node_id}{remote_extension_with_dot}"
            downloaded_file_path = os.path.join(subdir, filename)
        elif (
            "field_for_remote_filename" in ctx["config"]
            and ctx["config"]["field_for_remote_filename"] is not False
            and ctx["config"]["field_for_remote_filename"] in node_csv_row
            and len(node_csv_row[ctx["config"]["field_for_remote_filename"]]) > 0
        ):
            field_for_remote_filename_string = node_csv_row[
                ctx["config"]["field_for_remote_filename"]
            ][:255]
            sanitized_filename = re.sub(
                "[^0-9a-zA-Z]+", "_", field_for_remote_filename_string
            )
            downloaded_file_path = os.path.join(
                subdir, sanitized_filename.strip("_") + remote_extension_with_dot
            )
        else:
            # For files from Islandora Legacy ending in /view, we use the CSV ID as the filename.
            if len(remote_filename_parts[1]) == 0:
                filename = (
                    node_csv_row[ctx["config"]["id_field"]] + remote_extension_with_dot
                )
            else:
                # For other files, we use the last part of the path preceding the file extension.
                url_path_parts = remote_filename_parts[0].split("/")
                filename = url_path_parts[-1] + remote_extension_with_dot
            downloaded_file_path = os.path.join(subdir, filename)

        # Check to see if a file with this path already exists; if so, insert an
        # incremented digit into the file path before the extension.
        if os.path.exists(downloaded_file_path):
            downloaded_file_path = get_deduped_file_path(downloaded_file_path)

        return downloaded_file_path
    # It's a local file.
    else:
        file_path_from_csv = os.path.expanduser(file_path_from_csv)
        if os.path.isabs(file_path_from_csv):
            file_path = file_path_from_csv
        else:
            file_path = os.path.join(ctx["config"]["input_dir"], file_path_from_csv)
        return str(file_path)


def get_term_id_from_uri(ctx: dict, uri: str) -> Union[int, bool]:
    """For a given URI, query the Term from URI View created by the Islandora
    Workbench Integration module. Because we don't know which field each
    taxonomy uses to store URIs (it's either field_external_uri or field_authority_link),
    we need to check both options in the "Term from URI" View.
    Parameters
    :param ctx: dict - The configuration settings and other relevant information for this run.
    :param uri: string - The term URI.
    :return: int|bool - The term ID, or False if the term doesn't exist.
    """
    # Some vocabularies use this View.
    terms_with_uri = []
    term_from_uri_url = (
        ctx["config"]["host"]
        + "/term_from_uri?_format=json&uri="
        + uri.replace("#", "%23")
    )
    term_from_uri_response = issue_request(ctx, "GET", term_from_uri_url)
    if term_from_uri_response.status_code == 200:
        term_from_uri_response_body = term_from_uri_response.json()
        if len(term_from_uri_response_body) == 1:
            tid = term_from_uri_response_body[0]["tid"][0]["value"]
            return tid
        elif len(term_from_uri_response_body) > 1:
            for term in term_from_uri_response_body:
                terms_with_uri.append(
                    {term["tid"][0]["value"]: term["vid"][0]["target_id"]}
                )
                tid = term_from_uri_response_body[0]["tid"][0]["value"]
            print("Warning: See log for important message about use of term URIs.")
            logging.warning(
                'Term URI "%s" is used for more than one term (with these term ID/vocabulary ID combinations: '
                + str(terms_with_uri)
                + "). Workbench is choosing the first term ID (%s)).",
                uri,
                tid,
            )
            return tid

    # And some vocabuluaries use this View.
    term_from_authority_link_url = (
        ctx["config"]["host"]
        + "/term_from_authority_link?_format=json&authority_link="
        + uri.replace("#", "%23")
    )
    term_from_authority_link_response = issue_request(
        ctx, "GET", term_from_authority_link_url
    )
    if term_from_authority_link_response.status_code == 200:
        term_from_authority_link_response_body = (
            term_from_authority_link_response.json()
        )
        if len(term_from_authority_link_response_body) == 1:
            tid = term_from_authority_link_response_body[0]["tid"][0]["value"]
            return tid
        elif len(term_from_authority_link_response_body) > 1:
            for term in term_from_authority_link_response_body:
                terms_with_uri.append(
                    {term["tid"][0]["value"]: term["vid"][0]["target_id"]}
                )
                tid = term_from_authority_link_response_body[0]["tid"][0]["value"]
            ctx["log"].warning(
                "Warning: See log for important message about use of term URIs.",
                log_message=f'Term URI "{uri}" is used for more than one term (with these term ID/vocabulary ID combinations: '
                + str(terms_with_uri)
                + f"). Workbench is choosing the first term ID ({tid})).",
            )
            return tid
        else:
            # URI does not match any term.
            return False

    # Non-200 response code.
    return False


def issue_request(
    ctx: dict,
    method: str,
    path: str,
    headers: dict = None,
    json_data: dict = None,
    data: str = None,
    query: dict = None,
    allow_redirects: Optional[bool] = None,
) -> requests.Response:
    """Issue the HTTP request to Drupal. Note: calls to non-Drupal URLs
    do not use this function.

    Parameters
    ----------
    ctx : dict
        The context dictionary containing configuration, logging and other relevant information.
    method : str
        The HTTP method to be issued for the request, e.g. POST or GET.
    path : str
        Path to the API endpoint that will be used for request.
    headers : dict, optional
        HTTP header information to be sent with request encoded as a dict.
    json_data : dict, optional
        Data to be sent with request body as JSON format, but encoded as a dict.
    data : str, optional
        Data to be sent in request body.
    query : dict, optional
        Request parameters sent as a dict.
    allow_redirects : bool, optional
        Whether to allow redirects.

    Returns
    -------
    requests.Response
    """
    with requests.Session() as session:
        retries = Retry(
            total=ctx["config"]["http_max_retries"],
            backoff_factor=ctx["config"]["http_backoff_factor"],
            status_forcelist=ctx["config"]["http_retry_on_status_codes"],
            allowed_methods=ctx["config"]["http_retry_allowed_methods"],
        )
        session.mount("http://", HTTPAdapter(max_retries=retries))
        session.mount("https://", HTTPAdapter(max_retries=retries))
        try:
            if ctx["config"]["secure_ssl_only"] is False:
                requests.packages.urllib3.disable_warnings()

            if not ctx["config"]["password"]:
                message = (
                    'Password for Drupal user not found. Please add the "password" option to your configuration '
                    + "file or provide the Drupal user's password in your ISLANDORA_WORKBENCH_PASSWORD environment variable."
                )
                ctx["log"].error(message)
                raise WorkbenchException(message)

            if ctx["config"]["check"] is False:
                if (
                    "pause" in ctx["config"]
                    # and method in ["POST", "PUT", "PATCH", "DELETE"]
                    and value_is_numeric(ctx["config"]["pause"])
                ):
                    time.sleep(int(ctx["config"]["pause"]))

            if headers is None:
                headers = dict()

            if query is None:
                query = dict()
            headers.update({"User-Agent": ctx["config"]["user_agent"]})

            # The trailing / is stripped in config, but we do it here too, just in case.
            ctx["config"]["host"] = ctx["config"]["host"].rstrip("/")
            if ctx["config"]["host"] in path:
                url = path
            else:
                # Since we remove the trailing / from the hostname, we need to ensure
                # that there is a / separating the host from the path.
                if not path.startswith("/"):
                    path = "/" + path
                url = ctx["config"]["host"] + path

            if ctx["config"]["log_request_url"] is True:
                ctx["log"].info(method + " " + url)

            if ctx["config"]["log_headers"] is True:
                ctx["log"].info(headers)
            if json_data is not None and ctx["config"]["log_json"] is True:
                try:
                    json_to_log = json.dumps(json_data)
                    ctx["log"].info(json_to_log, log_only=True)
                except Exception as e:
                    ctx["log"].warning(e)
                    ctx["log"].warning(
                        f"Can't convert data to JSON, logging it instead. More info may be available in the previous log message. Data is: {json_data}"
                    )
            response = session.request(
                method,
                url,
                allow_redirects=(
                    allow_redirects
                    if allow_redirects is not None
                    else ctx["config"]["allow_redirects"]
                ),
                verify=ctx["config"]["secure_ssl_only"],
                auth=(ctx["config"]["username"], ctx["config"]["password"]),
                headers=headers,
                json=json_data,
                data=data,
                params=query,
                stream=True if method in ["PUT", "POST", "PATCH"] else False,
            )

            if ctx["config"]["log_response_status_code"] is True:
                ctx["log"].info(response.status_code)

            if ctx["config"]["log_response_body"] is True:
                ctx["log"].info(response.text)

            response_time = response.elapsed.total_seconds()
            average_response_time = ctx[
                "response_time_tracker"
            ].calculate_response_time_trend(response_time)

            log_response_time_value = copy.copy(ctx["config"]["log_response_time"])
            if "adaptive_pause" in ctx["config"] and value_is_numeric(
                ctx["config"]["adaptive_pause"]
            ):
                # Pause defined in config['adaptive_pause'] is included in the response time,
                # so we subtract it to get the "unpaused" response time.
                if average_response_time is not None and (
                    response_time - int(ctx["config"]["adaptive_pause"])
                ) > (
                    average_response_time
                    * int(ctx["config"]["adaptive_pause_threshold"])
                ):
                    message = (
                        "HTTP requests paused for "
                        + str(ctx["config"]["adaptive_pause"])
                        + " seconds because request in next log entry "
                        + "exceeded adaptive threshold of "
                        + str(ctx["config"]["adaptive_pause_threshold"])
                        + "."
                    )
                    time.sleep(int(ctx["config"]["adaptive_pause"]))
                    ctx["log"].info(message)
                    # Enable response time logging if we surpass the adaptive pause threashold.
                    ctx["config"]["log_response_time"] = True

            if ctx["config"]["log_response_time"] is True:
                parsed_query_string = urlparse(url).query
                if len(parsed_query_string):
                    url_for_logging = urlparse(url).path + "?" + parsed_query_string
                else:
                    url_for_logging = urlparse(url).path
                if "adaptive_pause" in ctx["config"] and value_is_numeric(
                    ctx["config"]["adaptive_pause"]
                ):
                    response_time = response_time - int(ctx["config"]["adaptive_pause"])
                response_time_trend_entry = {
                    "method": method,
                    "response": response.status_code,
                    "url": url_for_logging,
                    "response_time": response_time,
                    "average_response_time": average_response_time,
                }
                ctx["log"].info(response_time_trend_entry)
                # Set this config option back to what it was before we updated in above.
                ctx["config"]["log_response_time"] = log_response_time_value
            return response
        except (
            requests.exceptions.Timeout,
            requests.exceptions.ConnectionError,
            requests.exceptions.RequestException,
        ) as error:
            verb = (
                "timed out"
                if isinstance(error, requests.exceptions.Timeout)
                else (
                    f'could not connect to {ctx["config"]["host"]}'
                    if isinstance(error, requests.exceptions.ConnectionError)
                    else "encountered an exception"
                )
            )
            message = f'Workbench {verb} while requesting "{url}".'
            ctx["log"].error(message)
            ctx["log"].error(error)
            raise WorkbenchException(message)


def set_media_type(ctx: dict, filepath: str, file_fieldname: str, csv_row: dict) -> str:
    """Using either the 'media_type' or 'media_types_override' configuration
    setting, determine which media bundle type to use.

    Parameters
    ----------
    ctx : dict
        The context dictionary containing configuration, logging and other relevant information.
    filepath: string
        The value of the CSV 'file' column.
    file_fieldname: string
         The name of the CSV column containing the filename (usually 'file'). None if the file
         isn't in a CSV field (e.g., when config['paged_content_from_directories'] or
         config['paged_content_from_directories_parents_exist'] is True).
    csv_row : dict
         The CSV row for the current item.
    Returns
    -------
    string
        A string naming the configured media type, e.g. 'image'.
    """
    if "media_type" in ctx["config"]:
        return ctx["config"]["media_type"]

    if (
        ctx["config"]["media_type_by_media_use"]
        and len(ctx["config"]["media_type_by_media_use"]) > 0
        and "additional_files" in ctx["config"]
        and len(ctx["config"]["additional_files"]) > 0
        and file_fieldname in ctx["config"]["additional_files"]
    ):
        additional_files = get_additional_files_config(ctx["config"])
        media_url = additional_files.get(file_fieldname, None)
        if (
            media_url is not None
            and media_url != ""
            and media_url in ctx["config"]["media_type_by_media_use"]
        ):
            return ctx["config"]["media_type_by_media_use"][media_url]

    # Determine if the incoming filepath matches a registered eEmbed media type.
    oembed_media_type = get_oembed_url_media_type(ctx["config"], filepath)
    if oembed_media_type is not None:
        return oembed_media_type

    if file_fieldname is not None and filepath.strip().startswith("http"):
        preprocessed_file_path = get_preprocessed_file_path(
            ctx, file_fieldname, csv_row
        )
        filename = preprocessed_file_path.split("/")[-1]
        extension = filename.split(".")[-1]
        extension_with_dot = "." + extension
    else:
        extension_with_dot = os.path.splitext(filepath)[-1]

    extension = extension_with_dot[1:]
    normalized_extension = extension.lower()
    media_type = "file"
    for types in ctx["config"]["media_types"]:
        for typ, extensions in types.items():
            if normalized_extension in extensions:
                media_type = typ
    if "media_types_override" in ctx["config"]:
        for override in ctx["config"]["media_types_override"]:
            for typ, extensions in override.items():
                if normalized_extension in extensions:
                    media_type = typ

    # If extension isn't in one of the lists, default to 'file' bundle.
    return media_type


def get_media_list(
    ctx: dict, node_id: str, media_list: list = None
) -> Union[None, list]:
    """Retrieve media list for a node if not provided.
    Parameters
    :param ctx: dict - The configuration settings and other relevant information for this run.
    :param node_id: str - The node ID to get media for.
    :param media_list: list|None - An optional pre-fetched media list.
    :return: list|None - The media list, or None on failure.
    """
    if media_list is not None:
        return media_list
    media_list_url = f"{ctx['config']['host']}/node/{node_id}/media?_format=json"
    response = issue_request(ctx, "GET", media_list_url)
    if response.status_code != 200:
        logging.error(
            f"Media list request failed for node {node_id}: {response.status_code}"
        )
        return None
    try:
        return response.json()
    except requests.exceptions.JSONDecodeError as e:
        logging.error(f"Media query for node {node_id} failed: {e}")
        return None


def resolve_media_use_term_id(
    ctx: dict, media_use_term_id: Union[str, None], node_id: str
) -> Union[None, str]:
    """Resolve media use term ID from URI or configuration.
    Parameters
    :param ctx: dict - The context dictionary containing configuration, logging and other relevant information.
    :param media_use_term_id: str|None - The media use term ID or URI.
    :param node_id: str - The node ID for logging purposes.
    :return: str|None - The resolved term ID, or None on failure.
    """
    if media_use_term_id is None:
        media_use_term_id = ctx["config"].get("export_file_media_use_term_id")
        if media_use_term_id is None:
            ctx["log"].error(
                f"No media use term ID provided or configured for node {node_id}."
            )
            return None
    if isinstance(media_use_term_id, str) and media_use_term_id.startswith("http"):
        term_id = get_term_id_from_uri(ctx, media_use_term_id)
        if term_id is False:
            ctx["log"].error(
                f"Failed to convert URI {media_use_term_id} to term ID for node {node_id}."
            )
            return None
        return term_id
    return media_use_term_id


def find_file_url_in_media(
    media_list: list, media_use_term_id: str, node_id: str
) -> Union[None, str]:
    """Find the file URL in media entries matching the use term.
    Parameters
    :param media_list: list - The list of media entries.
    :param media_use_term_id: str - The media use term ID to match.
    :param node_id: str - The node ID for logging purposes.
    :return: str|None - The file URL, or None if not found.
    """
    for media in media_list:
        for file_field in FILE_FIELDS:
            if file_field in media:
                media_use_terms = media.get("field_media_use", [])
                media_use_ids = [term.get("target_id") for term in media_use_terms]
                if media_use_term_id in media_use_ids:
                    file_info = media[file_field]
                    if len(file_info) > 0:
                        file_url = file_info[0].get("url")
                        if file_url:
                            return file_url
    logging.warning(
        f"No valid media found for node {node_id} with use term {media_use_term_id}"
    )
    return None


def get_oembed_url_media_type(config: dict, filepath: str) -> Union[str, None]:
    """Since oEmbed remote media (e.g. remove video) don't have extensions, which we
    use to detect the media type of local files, we use remote URL patterns to
    detect if the value of the 'file' columns is an oEmbed media.

    Parameters
    ----------
    config : dict
       The configuration settings defined by workbench_config.get_config().
    filepath: string
       The value of the CSV 'file' column.
    Returns
    -------
    mtype : str|None
       A string naming the detected media type, e.g. 'remote_video', or None
       if the filepath does not start with a configured provider URL.
    """
    for oembed_provider in config["oembed_providers"]:
        for mtype, provider_urls in oembed_provider.items():
            for provider_url in provider_urls:
                if filepath.startswith(provider_url):
                    return mtype

    return None


def get_oembed_media_types(config: dict) -> list:
    """Get a list of the registered oEmbed media types from config.

    Parameters
    ----------
    config : dict
           The configuration settings defined by workbench_config.get_config().

    Returns
    -------
    media_types : list
        A list with the configured allowed oEmbed media type(s), e.g. ['remote_video'].
    """

    media_types = list()
    for omt in config["oembed_providers"]:
        keys = list(omt.keys())
        media_types.append(keys[0])
    return media_types

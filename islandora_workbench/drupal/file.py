import copy
import json
import os
import re
import shutil
import urllib.parse
from typing import Union, Optional

import requests
from unidecode import unidecode

from islandora_workbench.exceptions import WorkbenchException
from islandora_workbench.drupal.utils import (
    download_remote_file,
    issue_request,
    set_media_type,
    get_media_list,
    resolve_media_use_term_id,
    find_file_url_in_media,
)
from islandora_workbench.utils import (
    ping_remote_file,
    check_file_exists,
    get_deduped_file_path,
    string_is_ascii,
    get_file_hash_from_local,
)


def delete_file(config: dict, file_to_delete: Union[str, int]) -> bool:
    """Delete a file from Drupal using the provided configuration and file identifier.
    :param config: Configuration dictionary containing Drupal host and settings.
    :param file_to_delete: Identifier of the file to delete (string or integer).
    """
    if config["standalone_media_url"] is True:
        file_endpoint = f'{config["host"]}/entity/file/{file_to_delete}?_format=json'
    else:
        file_endpoint = (
            f'{config["host"]}/entity/file/{file_to_delete}/edit?_format=json'
        )

    file_response = issue_request(config, "DELETE", file_endpoint)
    return file_response.status_code == 204


def get_file_hash_from_drupal(
    ctx: dict, file_uuid: str, algorithm: str
) -> Union[bool, str]:
    """Query the Integration module's hash controller at '/islandora_workbench_integration/file_hash'
    to get the hash of the file identified by file_uuid.
    Parameters
        ----------
        ctx : dict
            The context dictionary containing configuration settings and logging context.
        file_uuid : string
            The file's UUID.
        algorithm : string
            One of 'md5', 'sha1', or 'sha256'
        Returns
        -------
        string|bool
            The requested hash or False on failure.
    """
    url = (
        ctx["config"]["host"]
        + "/islandora_workbench_integration/file_hash?file_uuid="
        + file_uuid
        + "&algorithm="
        + algorithm
    )
    response = issue_request(ctx, "GET", url)
    if response.status_code == 200:
        try:
            response_body = response.json()
            return response_body[0]["checksum"]
        except requests.exceptions.JSONDecodeError as e:
            ctx["log"].warning(f"Unable to decode JSON response: {e}")
    else:
        ctx["log"].warning(
            f"Request to get {algorithm} hash for file {file_uuid} returned a {response.status_code} status code",
            log_only=True,
        )
    return False


def create_file(
    ctx: dict,
    filename: str,
    file_fieldname: str,
    node_csv_row: dict,
    node_id: str,
) -> Union[int, bool, None]:
    """Creates a file in Drupal, which is then referenced by the accompanying media.
    Parameters
    ----------
     ctx : dict
         The context dictionary containing configuration, logging and other relevant information.
     filename : string
         The full path to the file (either from the 'file' CSV column or downloaded from somewhere).
     file_fieldname: string
         The name of the CSV column containing the filename. None if the file isn't
         in a CSV field (e.g., when config['paged_content_from_directories'] is True or
         config["paged_content_from_directories_parents_exist"] is True).
     node_csv_row: dict
         E.g., dict([('file', 'IMG_5083.JPG'), ('id', '05'), ('title', 'Alcatraz Island').
     node_id: string
         The nid of the parent media's parent node.
     Returns
     -------
     int|bool|None
         The file ID (int) of the successfully created file; False if there is insufficient
         information to create the file or file creation failed, or None if config['nodes_only'].
    """
    if ctx["config"]["nodes_only"] is True:
        return None

    if ctx["config"]["task"] == "add_media" or ctx["config"]["task"] == "create":
        if (
            file_fieldname is not None
            and len(node_csv_row[file_fieldname].strip()) == 0
        ):
            return None

    is_remote = False
    filename = filename.strip()

    if filename.startswith("http"):
        remote_file_http_response_code = ping_remote_file(ctx, filename)
        if remote_file_http_response_code != 200:
            return False

        file_path = download_remote_file(
            ctx, filename, file_fieldname, node_csv_row, node_id
        )
        if file_path is False:
            return False
        filename = file_path.split("/")[-1]
        is_remote = True
    elif os.path.isabs(filename):
        # Validate that the file exists
        if not check_file_exists(ctx, filename):
            ctx["log"].error(
                f'File not created for CSV row "{node_csv_row[ctx["config"]["id_field"]]}": file "{filename}" does not exist.',
            )
            return False
        file_path = filename
    else:
        if not check_file_exists(ctx, filename):
            ctx["log"].error(
                f'File not created for CSV row "{node_csv_row[ctx["config"]["id_field"]]}": file "{filename}" does not exist.',
            )
            return False
        file_path = os.path.join(ctx["config"]["input_dir"], filename)

    media_type = set_media_type(ctx, file_path, file_fieldname, node_csv_row)

    if media_type in ctx["config"]["media_type_file_fields"]:
        media_file_field = ctx["config"]["media_type_file_fields"][media_type]
    else:
        ctx["log"].error(
            f'File not created for CSV row "{node_csv_row[ctx["config"]["id_field"]]}": media type "{media_type}" not recognized.',
        )
        return False

    # Requests/urllib3 requires filenames used in Content-Disposition headers to be encoded as latin-1.
    # Since it is impossible to reliably convert to latin-1 without knowing the source encoding of the filename
    # (which may or may not have originated on the machine running Workbench, so sys.stdout.encoding isn't reliable),
    # the best we can do for now is to use unidecode to replace non-ASCII characters in filenames with their ASCII
    # equivalents (at least the unidecode() equivalents). Also, while Requests requires filenames to be encoded
    # in latin-1, Drupal passes filenames through its validateUtf8() function. So ASCII is a low common denominator
    # of both requirements.
    # TODO: Requests supports RFC 5587 which allows for ISO-8859-1 (latin-1) and UTF-8 filenames in Content-Disposition headers.
    #   see: https://www.rfc-editor.org/rfc/rfc5987#section-3.2.2
    original_filename = copy.copy(filename)
    ascii_only = string_is_ascii(filename)
    if ascii_only is False:
        filename = unidecode(filename)
        ctx["log"].warning(
            f"Filename '{original_filename}' contains non-ASCII characters, normalized to '{filename}'.",
            log_only=True,
        )

    file_endpoint_path = (
        "/file/upload/media/" + media_type + "/" + media_file_field + "?_format=json"
    )
    if ctx["config"]["keep_filename_parent_directory"] is True:
        remote_filename = filename
    else:
        remote_filename = os.path.basename(filename)
    file_headers = {
        "Content-Type": "application/octet-stream",
        "Content-Disposition": 'file; filename="'
        + remote_filename
        + "\"; filename*=utf-8''"
        + urllib.parse.quote_plus(original_filename),
    }

    binary_data = open(file_path, "rb")

    try:
        file_response = issue_request(
            ctx, "POST", file_endpoint_path, file_headers, "", binary_data
        )
        if file_response.status_code == 201:
            file_json = json.loads(file_response.text)
            file_id = file_json["fid"][0]["value"]
            # For now, we can only validate checksums for files named in the 'file' CSV column.
            # See https://github.com/mjordan/islandora_workbench/issues/307.
            if (
                ctx["config"]["fixity_algorithm"] is not None
                and file_fieldname == "file"
            ):
                file_uuid = file_json["uuid"][0]["value"]
                hash_from_drupal = get_file_hash_from_drupal(
                    ctx, file_uuid, ctx["config"]["fixity_algorithm"]
                )
                hash_from_local = get_file_hash_from_local(
                    file_path, ctx["config"]["fixity_algorithm"]
                )
                if hash_from_drupal == hash_from_local:
                    ctx["log"].info(
                        f'Local and Drupal {ctx["config"]["fixity_algorithm"]} checksums for file "{file_path}" ({hash_from_local}) match.',
                        log_only=True,
                    )
                else:
                    ctx["log"].warning(
                        f"local and Drupal checksums for '{file_path}' do not match. See the log for more detail.",
                        log_message=f'Local and Drupal {ctx["config"]["fixity_algorithm"]} checksums for file "{file_path}" (named in CSV row "{node_csv_row[ctx["config"]["id_field"]]}") do not match (local: {hash_from_local}, Drupal: {hash_from_drupal}).',
                    )
                if "checksum" in node_csv_row:
                    if hash_from_local == node_csv_row["checksum"].strip():
                        ctx["log"].info(
                            f'Local {ctx["config"]["fixity_algorithm"]} checksum and value in the CSV "checksum" field for file "{file_path}" ({hash_from_local}) match.',
                            log_only=True,
                        )
                    else:
                        ctx["log"].warning(
                            f"local checksum and value in CSV for '{file_path}' do not match. See the log for more detail.",
                            log_message=f'Local {ctx["config"]["fixity_algorithm"]} checksum and value in the CSV "checksum" field for file "{file_path}" (named in CSV row "{node_csv_row[ctx["config"]["id_field"]]}") do not match (local: {hash_from_local}, CSV: {node_csv_row["checksum"]}).',
                        )
            if is_remote and ctx["config"]["delete_tmp_upload"] is True:
                containing_folder = os.path.join(
                    ctx["config"]["temp_dir"],
                    re.sub(
                        "[^A-Za-z0-9]+", "_", node_csv_row[ctx["config"]["id_field"]]
                    ),
                )
                try:
                    # E.g., on Windows, "[WinError 32] The process cannot access the file because it is being used by another process"
                    shutil.rmtree(containing_folder)
                except PermissionError as e:
                    ctx["log"].error(e, log_only=True)

            return file_id
        else:
            ctx["log"].error(
                f'File not created for "{file_path}", POST request to "{file_endpoint_path}" returned an HTTP status code of "{file_response.status_code}" and a response body of {file_response.content}.',
                log_only=True,
            )
            return False
    except requests.exceptions.RequestException as e:
        ctx["log"].error(e, log_only=True)
        return False


def download_file_from_drupal(
    ctx: dict,
    node_id: str,
    media_use_term_id: Optional[str] = None,
    media_list: Optional[list] = None,
) -> Union[bool, str]:
    """Download a media file from Drupal.
    Parameters
    :param ctx: dict - The context dictionary containing the configuration settings.
    :param node_id: str - The node ID to download the media file for.
    :param media_use_term_id: str|None - The media use term ID or URI
    :param media_list: list|None - An optional pre-fetched media list.
    :return: str|bool - The path to the downloaded file, or False on failure
    """
    if ctx["config"].get("export_file_directory") is None:
        ctx["log"].error("export_file_directory is not configured", log_only=True)
        return False

    if not os.path.exists(ctx["config"]["export_file_directory"]):
        try:
            os.mkdir(ctx["config"]["export_file_directory"])
        except Exception as e:
            message = f'Path "export_file_directory" ("{ctx["config"]["export_file_directory"]}") is not writable: {str(e)}'
            ctx["log"].error(message, log_only=True)
            raise WorkbenchException("Error: " + message + " See log for more detail.")
    else:
        ctx["log"].info(
            f'Path "export_file_directory" ("{ctx["config"]["export_file_directory"]}") already exists.',
            log_only=True,
        )

    media_list = get_media_list(ctx, node_id, media_list)
    if media_list is None:
        return False

    resolved_term_id = resolve_media_use_term_id(ctx, media_use_term_id, node_id)
    if resolved_term_id is None:
        return False

    file_url = find_file_url_in_media(media_list, resolved_term_id, node_id)
    if not file_url:
        return False

    url_filename = os.path.basename(urllib.parse.urlparse(file_url).path)
    downloaded_file_path = os.path.join(
        ctx["config"]["export_file_directory"], url_filename
    )
    if os.path.exists(downloaded_file_path):
        downloaded_file_path = get_deduped_file_path(downloaded_file_path)

    try:
        with open(downloaded_file_path, "wb+") as f:
            file_download_response = issue_request(
                ctx,
                "GET",
                file_url,
                headers={"User-Agent": ctx["config"]["user_agent"]},
                allow_redirects=True,
            )
            if file_download_response.status_code == 200:
                # TODO: Stream the download to avoid loading the entire file into memory.
                f.write(file_download_response.content)
                filename_for_logging = os.path.basename(downloaded_file_path)
                ctx["log"].info(
                    f'File "{filename_for_logging}" downloaded for node {node_id}.',
                    log_only=True,
                )
                return (
                    downloaded_file_path
                    if os.path.isabs(ctx["config"]["export_file_directory"])
                    else filename_for_logging
                )
            else:
                ctx["log"].error(
                    f"File download failed for node {node_id}: {file_url} (HTTP {file_download_response.status_code})",
                    log_only=True,
                )
                return False
    except Exception as e:
        ctx["log"].error(
            f"File download failed for node {node_id}: {str(e)}", log_only=True
        )
        return False

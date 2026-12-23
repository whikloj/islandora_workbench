"""This file contains very low level utility functions. They are not specific to part of the codebase and should not
depend on any other part of the codebase. They are used by many parts of the codebase and should be kept as generic as possible.
"""

import collections
import copy
import hashlib
import heapq
import logging
import mimetypes
import os
import re
import string
import subprocess
import sys
import urllib.parse
import zipfile
from typing import Union, Optional, Any

import requests
import requests_cache

from islandora_workbench.exceptions import WorkbenchException


def file_is_utf8(file_path: str) -> bool:
    """Check if a file is encoded as UTF-8, or backward-compatible encodings such as ASCII. BOM is ignored.
    Parameters
        ----------
        file_path : str
            The absolute or relative path to the file.
        Returns
        -------
        boolean
            True if file is encoded as UTF-8. False if not.
    :raise FileNotFoundError
        If the file is not found.
    """
    with open(file_path, "rb") as f:
        try:
            f.read().decode("utf-8-sig")
            return True
        except UnicodeDecodeError:
            return False


def execute_subprocess_script(config: dict, path_to_script: str, *args) -> tuple:
    """Generalized function to execute a subprocess script with the given configuration and parameters.
    :param config: dict - The configuration settings defined by WorkbenchConfig.get_config().
    :param path_to_script: str - The absolute path to the script to execute.
    :param args: tuple - Additional arguments to pass to the script.
    :return: tuple - The output of the script (stdout) and the script's return code.
    """
    subdelimiter = config["subdelimiter"]
    *interpreter, script = path_to_script.split(" ")
    cmd = subprocess.Popen(
        [*interpreter, script, subdelimiter, *list(args)],
        stdout=subprocess.PIPE,
    )
    result, stderrdata = cmd.communicate()
    result = result.decode().strip()

    return result, cmd.returncode


def integration_supports_field_bundle(ctx: dict) -> bool:
    """True if use_workbench_permissions is on and the Drupal-side Integration
    module is new enough to provide the entity_field_bundle and media_actions endpoints.
    :param ctx: dict - The context dictionary containing the configuration settings.
    :return: bool - True if the Integration module supports field bundle, False otherwise.
    """
    version = ctx["INTEGRATION_MODULE_VERSION"]
    if not ctx["config"]["use_workbench_permissions"] or not version:
        return False
    return convert_semver_to_number(version) >= convert_semver_to_number("1.3.0")


def get_sequence_indicator_from_filename(config: dict, file_name: str) -> str:
    """Extracts the last segment of a page filename like some-ID-003.jpg.
    Parameters
        ----------
        config : dict
            The configuration settings defined by workbench_config.get_config().
        file_name : str
            The filename to extract the sequence indicator from.
        Returns
        -------
        str
    """
    filename_without_extension = os.path.splitext(file_name)[0]
    filename_segments = filename_without_extension.split(
        config["paged_content_sequence_separator"]
    )
    weight = filename_segments[-1]
    weight = weight.lstrip("0")
    return str(weight)


def get_mimetype_from_extension(
    config: dict, file_path: str, lazy: bool = False
) -> Union[str, None]:
    """For a given file path, return the corresponding MIME type.
    Parameters
        ----------
        config : dict
            The configuration settings defined by workbench_config.get_config().
            The 'extensions_to_mimetypes' setting allows assignment of MIME types
            in config.
        file_path: string
            The path to the local file to get the MIME type for.
        lazy: bool
            If True, and no entry for a given extension exists in the map, return
            "application/octet-stream" as a default if non MIME type can be determined.
            If False, let Python's mimetypes library guess.
        Returns
        -------
        string|None
            The MIME type, or None if the MIME type can be determined.
    """
    if os.path.isabs(file_path) is True:
        filepath = file_path
    else:
        filepath = os.path.join(config["input_dir"], file_path)

    if os.path.exists(filepath):
        root, ext = os.path.splitext(filepath)
        ext = ext.lstrip(".").lower()
    else:
        logging.error(
            f"Attempt to get MIME type for file {filepath} failed because file does not exist."
        )
        return None

    # A MIME type used in Islandora but not recognized by Python's mimetypes library.
    mime_map = {
        "hocr": "text/vnd.hocr+html",
        "xml": "application/xml",
    }

    # Modify the map as per config.
    if (
        "extensions_to_mimetypes" in config
        and len(config["extensions_to_mimetypes"]) > 0
    ):
        for extension, mtype in config["extensions_to_mimetypes"].items():
            extension = extension.lstrip(".").lower()
            mime_map[extension] = mtype

    if ext in mime_map:
        return mime_map[ext]
    else:
        if lazy is False:
            return mimetypes.guess_type(filepath)[0]
        else:
            return "application/octet-stream"


def deduplicate_field_values(values: list) -> list:
    """Removes duplicate entries from 'values' while retaining
    the order of the unique members.
    Parameters
        ----------
        values : list
            List containing value(s) to dedupe. Members could be strings
            from CSV or dictionaries.
        Returns
        -------
        list
            A list of unique field values.
    """
    deduped_list = []
    for member in values:
        if member not in deduped_list:
            deduped_list.append(member)

    return deduped_list


def get_config_file_identifier(config: dict) -> str:
    """Gets a unique identifier of the current config file. Used in names of temp files, etc.
    Parameters
        ----------
        config : dict
            The configuration settings defined by workbench_config.get_config().
        Returns
        -------
        string
            A string based on the config file's path, with directory slashes and backslashes
            replaced with underscores.
    """
    split_path = os.path.splitdrive(
        os.path.splitext(config["current_config_file_path"])[0]
    )
    config_file_id = re.sub(r"[/\\]", "_", split_path[1].strip("/\\"))

    return config_file_id


def get_file_hash_from_local(file_path: str, algorithm: str) -> Union[bool, str]:
    """Get the file's hash/checksum.
    Parameters
        ----------
        file_path : string
            The file's absolute path.
        algorithm : string
            One of 'md5', 'sha1', or 'sha256'
        Returns
        -------
        string|bool
            The requested hash, False if the file doesn't exist.
    """
    if algorithm == "md5":
        hash_object = hashlib.md5()
    elif algorithm == "sha1":
        hash_object = hashlib.sha1()
    elif algorithm == "sha256":
        hash_object = hashlib.sha256()
    else:
        raise ValueError(f"Unsupported hash algorithm: {algorithm}")

    try:
        with open(file_path, "rb") as file:
            while True:
                chunk = file.read(hash_object.block_size)
                if not chunk:
                    break
                hash_object.update(chunk)

        return hash_object.hexdigest()
    except Exception as e:
        logging.error(f"Could not get hash for file {file_path}: {e}")
        return False


def check_for_required_config_keys(
    config: list, required_keys: tuple[str, ...], throw_exception: bool = False
):
    """Check that the config file has all required keys.
    Parameters:
        config: (list) The configuration settings defined by workbench_config.get_config().
        required_keys: (tuple) A list of required keys that must be present in the config.
    Returns:
        None
    :raise KeyError: If any required keys are missing and throw_exception is True.
    """
    missing_keys = [k for k in required_keys if k not in config]
    if len(missing_keys) > 0:
        if throw_exception:
            raise KeyError(f"Missing required config keys: {', '.join(missing_keys)}")
        else:
            message = f"Please check your config file for required values: {', '.join(required_keys)}."
            logging.error(message)
            sys.exit("Error: " + message)


def prompt_user(ctx: dict):
    """Supply user prompts from the config file and exit if the user answer anything but Y or y.
    Parameters
    :param ctx: dict - The configuration settings and logging context.
    """
    for user_prompt in ctx["config"]["user_prompts"]:
        response = input(user_prompt)
        if response.lower() != "y":
            ctx["log"].info(
                f'Exiting because user responded "{response}" to prompt "{user_prompt}".'
            )
            sys.exit("Exiting at user prompts.")


def get_extension_from_mimetype(config: dict, mimetype: str) -> Union[bool, str]:
    """For a given MIME type, return the corresponding file extension. mimetypes.add_type()
    is not working, e.g. mimetypes.add_type('image/jpeg', '.jpg'). Maybe related to
     https://bugs.python.org/issue4963? In the meantime, provide our own MIMETYPE to extension
     mapping for common types, then let mimetypes guess at others.
    Parameters
        ----------
        config : dict
            The configuration settings defined by workbench_config.get_config().
        mimetype: string
            The MIME type to get the corresponding extension for.
        Returns
        -------
        string|bool
            The extension, with a leading '.', or None if no extension can be determined.
    """
    map = {
        "image/jpeg": ".jpg",
        "image/jpg": ".jpg",
        "image/jp2": ".jp2",
        "image/png": ".png",
        "image/tif": ".tif",
        "image/tiff": ".tif",
        "audio/mpeg": ".mp3",
        "text/plain": ".txt",
        "application/xml": ".xml",
        "application/octet-stream": ".bin",
    }
    if "mimetype_extensions" in config and len(config["mimetype_extensions"]) > 0:
        for mtype, ext in config["mimetype_extensions"].items():
            map[mtype] = ext

    if mimetype in map:
        return map[mimetype]
    else:
        return mimetypes.guess_extension(mimetype)


def clean_image_alt_text(input_string: str) -> str:
    """Strip out HTML markup to guard against CSRF in alt text."""
    cleaned_string = re.sub("<[^<]+?>", "", input_string)
    return cleaned_string


def get_deduped_file_path(path: str) -> str:
    """Given a file path, return a version of it that contains a version of
    the same name with an incremented integer inserted before the extension.
    Parameters
        ----------
        path : string
            The file path we want to dedupe.
        Returns
        -------
        string
            The deduped version of 'path', i.e., the original path with an
            underscore and an incremented digit inserted before the extension.
    """
    [base_path, extension] = os.path.splitext(path)

    numbers = re.findall(r"_\d+$", base_path)
    if len(numbers) == 0:
        incremented_path = base_path + "_1" + extension
    else:
        number = int(numbers[0].lstrip("_")) + 1
        base_path_parts = base_path.split("_")
        del base_path_parts[-1]
        incremented_path = "_".join(base_path_parts) + "_" + str(number) + extension

    return incremented_path


def convert_semver_to_number(version_string: str) -> tuple:
    """Convert a Semantic Version number (e.g. Drupal's) string to a tuple. We only need the
    major and minor numbers (e.g. 9.2).

    Parameters
    ----------
    version_string: string
        The version string as retrieved from Drupal.
    Returns
    -------
    tuple
        A tuple containing the major and minor Drupal core version numbers as integers.
    """
    parts = version_string.split(".")
    parts = parts[:2]
    int_parts = [int(part) for part in parts]
    version_tuple = tuple(int_parts)
    return version_tuple


def truncate_csv_value(field_name: str, record_id: str, field_config: dict, value: str):
    """Drupal will not accept text field values that have a length that
    exceeds the configured maximum length for that field. 'value'
    here is a field subvalue.
    """
    if isinstance(value, str) and "max_length" in field_config:
        max_length = field_config["max_length"]
        if max_length is not None and len(value) > int(max_length):
            original_value = value
            value = value[:max_length]
            logging.warning(
                'CSV field value "%s" in field "%s" (record ID %s) truncated at %s characters as required by the field\'s configuration.',
                original_value,
                field_name,
                record_id,
                max_length,
            )
    return value


def string_is_ascii(input_string: str) -> bool:
    """Check if a string contains only ASCII characters.
    Parameters
        ----------
        input_string : str
            The string to test.
        Returns
        -------
        boolean
            True if all characters are within the ASCII character set,
            False otherwise.
    """
    return all(ord(c) < 128 for c in input_string)


def split_media_track_string(config: dict, media_track_string: str) -> list:
    """Fields of type 'media_track' are represented in the CSV file using a structured string,
    specifically 'label:kind:srclang:path_to_vtt_file', e.g. "en:subtitles:en:path/to/the/vtt/file.vtt".
    This function takes one of those strings (optionally with a multivalue subdelimiter) and returns
    a list of dictionaries with 'label', 'kind', 'srclang', 'file_path' keys required by the
    'media_track' field type.
    :param config: dict - The configuration settings defined by WorkbenchConfig.get_config().
    :param media_track_string: str - The media track string from the CSV.
    :return: list - A list of dictionaries representing the media tracks with keys label, kind, srclang, and file_path.
    """
    media_track_string = media_track_string.strip()

    return_list = []
    if len(media_track_string) == 0:
        return return_list

    temp_list = media_track_string.split(config["subdelimiter"])
    for item in temp_list:
        track_parts_list = item.split(":", 3)
        item_dict = {
            "label": track_parts_list[0],
            "kind": track_parts_list[1],
            "srclang": track_parts_list[2],
            "file_path": track_parts_list[3],
        }
        return_list.append(item_dict)

    return return_list


def split_geolocation_string(config: dict, geolocation_string: str) -> list:
    """Fields of type 'geolocation' are represented in the CSV file using a
    structured string, specifically lat,lng, e.g. "49.16667, -123.93333"
    or "+49.16667, -123.93333". This function takes one of those strings
    (optionally with a multivalue subdelimiter) and returns a list of
    dictionaries with 'lat' and 'lng' keys required by the 'geolocation'
    field type.
    :param config: dict - The configuration settings defined by WorkbenchConfig.get_config().
    :param geolocation_string: str - The geolocation string from the CSV.
    :return: list - A list of dictionaries representing the geolocations with keys lat and lng.
    """
    geolocation_string = geolocation_string.strip()

    return_list = []
    if len(geolocation_string) == 0:
        return return_list

    temp_list = geolocation_string.split(config["subdelimiter"])
    for item in temp_list:
        item_list = item.split(",")
        # Remove any leading \ which might be in value if it comes from a spreadsheet.
        item_dict = {
            "lat": item_list[0].lstrip("\\").strip(),
            "lng": item_list[1].lstrip("\\").strip(),
        }
        return_list.append(item_dict)

    return return_list


def split_typed_relation_string(
    config: dict, typed_relation_string: str, target_type: str
) -> list:
    """Fields of type 'typed_relation' are represented in the CSV file
    using a structured string, specifically namespace:property:id,
    e.g., 'relators:pht:5'. 'id' is either a term ID or a node ID. This
    function takes one of those strings (optionally with a multivalue
    subdelimiter) and returns a list of dictionaries in the form they
    take in existing node values. ID values can also be term names (strings)
    and term URIs (also strings, but in the form 'http....').

    Also, these values can (but don't need to) have an optional namespace
    in the term ID segment, which is the vocabulary ID string. These
    typed relation strings look like 'relators:pht:person:Jordan, Mark'.
    However, since we split the typed relation strings only on the first
    two :, the entire third segment is considered, for the purposes of
    splitting the value, to be the term.
    :param config: dict - The configuration settings defined by WorkbenchConfig.get_config().
    :param typed_relation_string: str - The typed relation string from the CSV.
    :param target_type: str - The target type, currently only "taxonomy_term"
    :return: list - A list of dictionaries representing the typed relations with keys target_id, rel_type, and target_type.
    """
    typed_relation_string = typed_relation_string.strip()

    return_list = []
    if len(typed_relation_string) == 0:
        return return_list

    temp_list = typed_relation_string.split(config["subdelimiter"])
    for item in temp_list:
        item_list = item.split(":", 2)
        if value_is_numeric(item_list[2]):
            target_id = int(item_list[2])
        else:
            target_id = item_list[2]
        item_dict = {
            "target_id": target_id,
            "rel_type": item_list[0] + ":" + item_list[1],
            "target_type": target_type,
        }
        return_list.append(item_dict)

    return return_list


def compare_strings(known: str, unknown: str) -> bool:
    """Normalizes the unknown string and the known one, and compares
    them. If they match, returns True, if not, False. We could
    use FuzzyWuzzy or something but this is probably sufficient.
    Parameters
    :param known: string - The known string.
    :param unknown: string - The unknown string.
    :return: bool - True if they match, False if not.
    """
    # Strips leading and trailing whitespace.
    known = known.strip()
    unknown = unknown.strip()
    # Converts to lower case.
    known = known.lower()
    unknown = unknown.lower()
    # Remove all punctuation.
    for p in string.punctuation:
        known = known.replace(p, " ")
        unknown = unknown.replace(p, " ")
    # Replaces whitespace with a single space.
    known = " ".join(known.split())
    unknown = " ".join(unknown.split())

    if unknown == known:
        return True
    else:
        return False


def split_authority_link_string(config: dict, authority_link_string: str) -> list:
    """Fields of type 'authority_link' are represented in the CSV file using a structured string,
    specifically source%%uri%%title, e.g. "viaf%%http://viaf.org/viaf/153525475%%Rush (Musical group)".
    This function takes one of those strings (optionally with a multivalue subdelimiter)
    and returns a list of dictionaries with 'source', 'uri' and 'title' keys required by the
    'authority_link' field type.
    :param config: dict - The configuration settings defined by WorkbenchConfig.get_config().
    :param authority_link_string: str - The authority link string from the CSV.
    :return: list - A list of dictionaries representing the authority links with keys source, uri and title.
    """
    authority_link_string = authority_link_string.strip()

    return_list = []
    if len(authority_link_string) == 0:
        return return_list

    temp_list = authority_link_string.split(config["subdelimiter"])
    for item in temp_list:
        if item.count("%%") == 2:
            item_list = item.split("%%", 2)
            item_dict = {
                "source": item_list[0].strip(),
                "uri": item_list[1].strip(),
                "title": item_list[2].strip(),
            }
            return_list.append(item_dict)
        if item.count("%%") == 1:
            # There is no title.
            item_list = item.split("%%", 1)
            item_dict = {
                "source": item_list[0].strip(),
                "uri": item_list[1].strip(),
                "title": "",
            }
            return_list.append(item_dict)

    return return_list


def split_link_string(config: dict, link_string: str) -> list:
    """Fields of type 'link' are represented in the CSV file using a structured string,
    specifically uri%%title, e.g. "https://www.lib.sfu.ca%%SFU Library Website".
    This function takes one of those strings (optionally with a multivalue subdelimiter)
    and returns a list of dictionaries with 'uri' and 'title' keys required by the
    'link' field type.
    :param config: dict - The configuration settings defined by WorkbenchConfig.get_config().
    :param link_string: str - The link string from the CSV.
    :return: list - A list of dictionaries representing the links with keys uri and title.
    """
    link_string = link_string.strip()

    return_list = []
    if len(link_string) == 0:
        return return_list

    temp_list = link_string.split(config["subdelimiter"])
    for item in temp_list:
        if "%%" in item:
            item_list = item.split("%%", 1)
            item_dict = {"uri": item_list[0].strip(), "title": item_list[1].strip()}
            return_list.append(item_dict)
        else:
            # If there is no %% and title, use the URL as the title.
            item_dict = {"uri": item.strip(), "title": item.strip()}
            return_list.append(item_dict)

    return return_list


def value_is_numeric(value) -> bool:
    """Tests to see if value is a number.
    Parameters
    ----------
    value : varies
        The value to check. By design, we don't know what data type it is.

    Returns
    -------
    boolean
    """
    if isinstance(value, bool):
        return False
    try:
        int(value)
        return True
    except ValueError:
        try:
            float(value)
            return True
        except ValueError:
            pass
    return False


def download_remote_archive_file(config: dict, remote_archive_url: str):
    """Downloads a remote Zip archive to the temp directory.
    Parameters
    :param config: dict - The configuration settings defined by WorkbenchConfig.get_config().
    :param remote_archive_url: string - The URL of the remote Zip archive.
    :return: string|bool - The path to the downloaded Zip archive, or False on error.
    """
    message = f'Downloading Zip archive "{remote_archive_url}"...'
    print(message)
    logging.info(message)
    sections = urllib.parse.urlparse(remote_archive_url)
    archive_filename = os.path.basename(sections.path)
    if archive_filename.lower().endswith(".zip") is False:
        archive_filename = archive_filename + ".zip"
    try:
        if config["secure_ssl_only"] is False:
            requests.packages.urllib3.disable_warnings()
        # Do not cache the responses for downloaded files in requests_cache
        with requests_cache.disabled():
            response = requests.get(
                remote_archive_url,
                allow_redirects=True,
                stream=True,
                verify=config["secure_ssl_only"],
            )
    except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as error:
        message = (
            "Workbench " + "timed out trying to reach "
            if isinstance(error, requests.exceptions.Timeout)
            else "cannot connect to "
            + sections.netloc
            + " while connecting to "
            + remote_archive_url
            + ". Please verify that URL and check your network connection."
        )
        logging.error(message)
        logging.error(error)
        print("Error: " + message)
        return False

    downloaded_file_path = os.path.join(config["temp_dir"], archive_filename)
    with open(downloaded_file_path, "wb+") as output_file:
        for chunk in response.iter_content(chunk_size=8192):
            if chunk:
                output_file.write(chunk)

    return downloaded_file_path


def get_remote_file_extension(config: dict, file_url: str) -> str:
    """For remote files that have no extension, such as http://acme.com/islandora/object/some:pid/datastream/OBJ/download,
    assign an extension, with a leading dot. If the file has an extension, return it, also with dot.
    Parameters
    :param config: dict - The configuration settings defined by WorkbenchConfig.get_config().
    :param file_url: str - The URL of the remote file.
    :return: str - The file extension, with a leading dot.
    """
    # If the file has an extension, just return it.
    extension = os.path.splitext(file_url)[1]
    extension = extension.lstrip(".").lower()
    if len(extension) > 0:
        return "." + extension

    # If it doesn't have an extension, assign one based on its MIME type. Request's docs at
    # https://requests.readthedocs.io/en/latest/user/quickstart/#response-headers say that
    # headers can be accessed regardless of capitalization, but that's not the case (ha).
    try:
        head_response = requests.head(
            file_url, allow_redirects=True, verify=config["secure_ssl_only"]
        )
        mimetype = head_response.headers["Content-Type"]
        if mimetype is None:
            mimetype = head_response.headers["content-type"]
            if mimetype is None:
                message = f'Cannot reliably get MIME type of file "{file_url}" from remote server.'
                logging.error(message)
                sys.exit("Error: " + message)

        # In case servers return stuff beside the MIME type in Content-Type header.
        # Assumes they use ; to separate stuff and that what we're looking for is
        # in the first position.
        if ";" in mimetype:
            mimetype_parts = mimetype.split(";")
            mimetype = mimetype_parts[0].strip()
    except KeyError:
        mimetype = "application/octet-stream"

    extension_with_dot = get_extension_from_mimetype(config, mimetype)

    if extension_with_dot is None:
        message = f'Workbench does not recognize the MIME type "{mimetype}" received from the remote server for the file "{file_url}". '
        message = (
            message
            + 'You can assign an extension to this MIME type using the "mimetype_extensions" config setting.'
        )
        logging.error(message)
        sys.exit("Error: " + message)

    return extension_with_dot


def unzip_archive(config: dict, archive_file_path: Union[str, bool]) -> None:
    """Unzips a Zip archive to the input directory.
    Parameters
    :param config: dict - The configuration settings defined by WorkbenchConfig.get_config().
    :param archive_file_path: string|bool - The path to the Zip archive to unzip, or False if the download failed.
    """
    if archive_file_path is False:
        return None

    if os.path.exists(archive_file_path):
        if zipfile.is_zipfile(archive_file_path) is True:
            with zipfile.ZipFile(archive_file_path, "r") as zip_ref:
                zip_ref.extractall(config["input_dir"])
                message = f'Zip archive "{archive_file_path}" extracted to "{config["input_dir"]}".'
                print("OK, " + message)
                logging.info(message)

            if (
                archive_file_path.lower().startswith("http")
                and config["delete_zip_archive_after_extraction"] is True
            ):
                if config["check"] is False:
                    try:
                        os.remove(archive_file_path)
                        logging.info(f'Zip archive "{archive_file_path}" deleted."')
                    except Exception as e:
                        logging.error(
                            f'Could not remove input archive file "{archive_file_path}": {e}.'
                        )
        else:
            message = f'"{archive_file_path}" does not appear to be a valid Zip file.'
            logging.error(message)
            sys.exit("Error: " + message)
    else:
        message = f'Zip archive "{archive_file_path}" not extracted to "{config["input_dir"]}": cannot find zip archive.'
        logging.error(message)
        sys.exit("Error: " + message)


def check_file_exists(ctx: dict, filename: str) -> bool:
    """Confirms file exists and is a file (not a directory).
    For remote/downloaded files, checks for a 200 response from a HEAD request.

    Does not check whether filename value is blank.
    Parameters
        ----------
        ctx : dict
            The context dictionary containing the configuration and other relevant information.
        filename: string
            The filename or path.
        Returns
        -------
        boolean
            True if the file exists, false if not.
    """
    # It's a remote file.
    if filename.startswith("http"):
        try:
            headers = {"User-Agent": ctx["config"]["user_agent"]}
            cookies = {
                ctx["config"]["remote_file_cookie_name"]: ctx["config"][
                    "remote_file_cookie_value"
                ]
            }

            head_response = requests.head(
                filename,
                allow_redirects=True,
                verify=ctx["config"]["secure_ssl_only"],
                headers=headers,
                cookies=cookies,
            )
            if head_response.status_code == 200:
                return True
            else:
                return False
        except (
            requests.exceptions.Timeout,
            requests.exceptions.ConnectionError,
        ) as error:
            message = (
                "Workbench " + "timed out trying to reach "
                if isinstance(error, requests.exceptions.Timeout)
                else "cannot connect to " + filename + ". Details in next log entry."
            )
            ctx["log"].error(message, log_only=True)
            ctx["log"].error(error, log_only=True)
            return False

    # It's a local file.
    else:
        filename = os.path.expanduser(filename)
        if os.path.isabs(filename):
            file_path = filename
        else:
            file_path = os.path.join(ctx["config"]["input_dir"], filename)

        if os.path.isfile(file_path):
            return True
        else:
            return False


def parents_first_order(ids: list[str], parents: list[str]) -> list[int]:
    """
    Orders the rows in the CSV file such that each row comes after its parent row.
    :param ids: list[str] - The list of row IDs in order.
    :param parents: list[str] - The list of parent IDs in order.
    :return: list[int] - The order of the rows organized so that each row comes after its parent row.
    """
    index_by_id = collections.defaultdict(list)
    for i, id_ in enumerate(ids):
        index_by_id[id_].append(i)

    # Build a graph of parent-child relationships and count how many parents each row has.
    pending_parents = [0] * len(parents)
    children = collections.defaultdict(list)
    for i, parent in enumerate(parents):
        if not parent:
            continue  # no parent, so no ordering constraint
        for p in index_by_id.get(parent, ()):
            children[p].append(i)
            pending_parents[i] += 1

    # Repeatedly take a row with no pending parents and add it to the order, then decrement the pending parent count of its children.
    ready = [i for i, n in enumerate(pending_parents) if n == 0]
    heapq.heapify(ready)
    order = []
    while ready:
        i = heapq.heappop(ready)
        order.append(i)
        for c in children[i]:
            pending_parents[c] -= 1
            if pending_parents[c] == 0:
                heapq.heappush(ready, c)

    if len(order) != len(
        parents
    ):  # two rows that are parents of each other, or a row that is its own parent cause a loop
        stuck = [
            i + 2 for i, n in enumerate(pending_parents) if n > 0
        ]  # +2: header is line 1
        raise WorkbenchException(
            f"Values form a loop; CSV lines involved: {stuck[:20]}"
        )
    return order


def ping_remote_file(ctx: dict, url: str) -> int:
    """Ping remote file, but logging, exiting, etc. happens in caller, except on requests error.
    Parameters
    ----------
    ctx : dict
        The context dictionary containing configuration, logging and other relevant information.
    url : str
        URL of remote file to be pinged.
    Returns
    -------
    int: Status code of the remote URL
    """
    headers = {"User-Agent": ctx["config"]["user_agent"]}
    cookies = {
        ctx["config"]["remote_file_cookie_name"]: ctx["config"][
            "remote_file_cookie_value"
        ]
    }

    sections = urllib.parse.urlparse(url)
    try:
        response = requests.head(
            url,
            allow_redirects=True,
            verify=ctx["config"]["secure_ssl_only"],
            headers=headers,
            cookies=cookies,
        )
        return response.status_code
    except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as error:
        message = (
            "Workbench " + "timed out trying to reach "
            if isinstance(error, requests.exceptions.Timeout)
            else "cannot connect to "
            + sections.netloc
            + " while connecting to "
            + url
            + ". Please verify that URL and check your network connection."
        )
        ctx["log"].error(message)
        ctx["log"].error(error, log_only=True)
        raise WorkbenchException("Error: " + message)


def get_registered_media_extensions(
    config: dict,
    media_bundle: str,
    media_field_definitions: dict,
    field_name_filter: Union[str, None] = None,
) -> dict:
    """For the given media bundle, gets a list of file extensions registered in Drupal's
    "Allowed file extensions" configuration for each field that has this setting.
    """
    """Parameters
        ----------
        config : dict
            The configuration settings defined by workbench_config.get_config().
        media_field_definitions : dict
            The field definitions for the media bundle.
        media_bundle : string
            The media bundle name.
        field_name_filter: string
            If not None, filter the return value to just that field; if the field is
            not a key in the return dict, return an empty dictionary.
        Returns
        -------
        dict
            A dictionary with one key per media bundle field name that has registered extensions.
            Each key has as its value a list of file extensions, without leading periods,
            registered for those fields in Drupal. All extensions are lower case.
    """
    registered_extensions = dict()
    for field_name, field_def in media_field_definitions.items():
        if "file_extensions" in field_def:
            registered_extensions[field_name] = re.split(
                r"\s+", field_def["file_extensions"]
            )
            for i in range(len(registered_extensions[field_name])):
                registered_extensions[field_name][i] = registered_extensions[
                    field_name
                ][i].lower()

    if field_name_filter is not None:
        return {
            k: v for k, v in registered_extensions.items() if k == field_name_filter
        }
    else:
        return registered_extensions


def paged_content_ignore_file(config: dict, filename_to_check: str) -> bool:
    """Checks to see if a given page filename matches an entry in the
    paged_content_ignore_files config setting.
    Params
    ----------
        config : dict
            The configuration settings defined by workbench_config.get_config().
        filename_to_check : string
            The filename to check. Is lower-cased and stripped prior to the check.
    Return
    ------
        bool
            True if the file is to be ignored, False if the file is not be ignored.
    """
    # Normalize the incoming filename and paged_content_ignore_files entries.
    filename_to_check_normalized = filename_to_check.lower().strip()
    filters = copy.copy(config["paged_content_ignore_files"])
    for i in range(len(filters)):
        filters[i] = filters[i].lower().strip()

    # * wildcard is the filename (e.g., ["*.db", "*.xml"]), so we can match on the extension with the wildcard filename.
    # First, get a list of the *. patterns from configuration.
    filename_is_wildcard_patterns = [fnp for fnp in filters if fnp.startswith("*.")]
    # Then see if the filename_to_check ends with any of the extensions in those patterns.
    extension_matches = any(
        # Get rid of the leading * but keep the period.
        filename_to_check_normalized.endswith(filename.lstrip("*"))
        for filename in filename_is_wildcard_patterns
    )
    if extension_matches is True:
        return True

    # * wildcard is the extension (e.g., ["matchme.*", "imamatch.*"]), so we can match on the filename with the wildcard extension.
    # First, get a list of the .* patterns from configuration.
    extension_is_wildcard_patterns = [extp for extp in filters if extp.endswith(".*")]
    # Then see if the filename_to_check starts with any of the filenames in those patterns.
    filename_matches = any(
        # Get rid of the trailing * but keep the period.
        filename_to_check_normalized.startswith(filename.rstrip("*"))
        for filename in extension_is_wildcard_patterns
    )
    if filename_matches is True:
        return True

    # Whole filenames with extensions.
    if filename_to_check.strip().lower() in [
        fn.strip().lower() for fn in config["paged_content_ignore_files"]
    ]:
        return True

    return False


def get_additional_files_config(config: dict) -> dict:
    """Converts values in 'additional_files' config setting to a simple
    dictionary for easy access.
    """
    additional_files_entries = dict()
    if "additional_files" in config and len(config["additional_files"]) > 0:
        for additional_files_entry in config["additional_files"]:
            for (
                additional_file_field,
                additional_file_media_use_tid,
            ) in additional_files_entry.items():
                additional_files_entries[additional_file_field] = (
                    additional_file_media_use_tid
                )
    return additional_files_entries


def get_field_vocabularies(
    field_definitions: dict, field_name: str
) -> Union[list, bool]:
    """Gets IDs of vocabularies linked from the current field (could be more than one).
    Parameters
    :param field_definitions: dict - The field definitions.
    :param field_name: string - The field machine name.
    :return: list|bool - The list of vocabulary IDs, or False if there are none.
    """
    return field_definitions[field_name].get("vocabularies", False)


def get_page_title_from_template(config: dict, parent_title: str, weight: str) -> str:
    """Generates a page title from a simple template.
    Parameters
        ----------
        config : dict
            The configuration settings defined by workbench_config.get_config().
        parent_title : string
            The parent node's title.
        weight: string
            The weight value for the given page.
        Returns
        -------
        string
            The output of the template.
    """
    page_title_template = string.Template(config["page_title_template"])
    page_title = str(
        page_title_template.substitute({"parent_title": parent_title, "weight": weight})
    )
    return page_title


def workbench_command(config: dict, config_file: str, *extras):
    """Returns a command string that can be used to run the workbench with the given config file and any extra arguments.
    :param config: dict - The configuration settings defined by workbench_config.get_config().
    :param config_file: string - The path to the configuration file.
    :param extras: tuple - Any extra arguments to pass to the workbench command.
    :return: list - A list of command arguments that can be used to run the workbench.
    """
    return [
        config.get("path_to_python", sys.executable),
        "-m",
        "islandora_workbench",
        "--config",
        config_file,
    ] + list(extras)


def convert_list_of_single_key_dicts_to_dict(list_of_dicts: list) -> dict:
    """Converts a list of single-key dictionaries to a single dictionary.
    :param list_of_dicts: list - The list of single-key dictionaries to convert.
    :return: dict - A single dictionary containing all the key-value pairs from the input list.
    """
    result_dict = {}
    for d in list_of_dicts:
        if len(d) == 1:
            key, value = next(iter(d.items()))
            if key in result_dict:
                raise ValueError(
                    f"Duplicate key '{key}' found in the list of dictionaries."
                )
            result_dict[key] = value
        else:
            raise ValueError(
                "Each dictionary in the list must have exactly one key-value pair."
            )
    return result_dict

import datetime
import logging
import os
import re
import sys
from typing import Union, Any

import edtf_validate.valid_edtf

from islandora_workbench.exceptions import (
    WorkbenchValidationException,
    WorkbenchValidationWarning,
)

from islandora_workbench.utils import value_is_numeric, get_field_vocabularies
from islandora_workbench.drupal.client import (
    ping_url_alias,
    get_term_vocab,
    find_term_in_vocab,
    ping_uid,
    ping_view_endpoint,
)
from islandora_workbench.drupal.utils import (
    validate_language_code,
    get_term_id_from_uri,
    issue_request,
)


def validate_geolocation_fields_action(
    config: dict, row: dict[Union[str, Any], Union[str, Any]], field_name: str
) -> None:
    """Check that values in the given CSV row's geolocation field are valid lat,long pairs.
    Parameters
    :param config: dict - The configuration settings defined by WorkbenchConfig.get_config().
    :param row: dict - The CSV row.
    :param field_name: string - The geolocation field's machine name.

    :raise WorkbenchValidationException: If the CSV row contains an invalid geolocation field value.
    """
    if field_name in row:
        delimited_field_values = row[field_name].split(config["subdelimiter"])
        for field_value in delimited_field_values:
            if len(field_value.strip()):
                if not validate_latlong_value(field_value.strip()):
                    message = f'Value in field "{field_name}" in row with ID {row[config["id_field"]]} ({field_value}) is not a valid lat,long pair.'
                    raise WorkbenchValidationException(message)


def validate_latlong_value(latlong: str) -> bool:
    """Validate that the value in 'latlong' is a valid latitude,longitude pair.
    Parameters
    :param latlong: string - The lat,long string.
    :return: boolean - True if it is valid, False if not.
    """
    # Remove leading \ that may be present if input CSV is from a spreadsheet.
    latlong = latlong.lstrip("\\")
    if re.match(
        r"^[-+]?([1-8]?\d(\.\d+)?|90(\.0+)?),\s*[-+]?(180(\.0+)?|((1[0-7]\d)|([1-9]?\d))(\.\d+)?)$",
        latlong,
    ):
        return True
    else:
        return False


def validate_link_fields_action(
    config: dict, row: dict[Union[str, Any], Union[str, Any]], field_name: str
) -> None:
    """Check that values in the given CSV row's link field are valid URLs.

    :param config: dict - The configuration settings defined by WorkbenchConfig.get_config().
    :param row: dict - The CSV row.
    :param field_name: string - The link field's machine name.

    :raise WorkbenchValidationException: If the CSV row contains an invalid link field value.
    """
    if field_name in row:
        delimited_field_values = row[field_name].split(config["subdelimiter"])
        for field_value in delimited_field_values:
            if len(field_value.strip()):
                if not validate_link_value(field_value.strip()):
                    message = f'Value in field "{field_name}" in row with ID {row[config["id_field"]]} ({field_value}) is not a valid link.'
                    raise WorkbenchValidationException(message)


def validate_link_value(link_value: str) -> bool:
    """Validates that the value in 'link_value' starts with either 'http://' or 'https://'
    and optionally contains the url/label delimiter '%%'.
    Parameters
        ----------
        link_value : string
            The URL.
        Returns
        -------
        boolean
            True if it does, False if not.
    """
    parts = link_value.split("%%", 1)
    if re.match(r"^https?://", parts[0]):
        return True
    else:
        return False


def validate_authority_link_value_action(
    config: dict, authority_sources: list, row: dict, field_name: str
) -> None:
    """Check that values in the given CSV row's authority link field are valid authority link values.
    :param config: dict - The configuration settings defined by WorkbenchConfig.get_config().
    :param authority_sources: list - The list of authority sources (e.g. lcsh, cash, viaf, etc.) configured for the field.
    :param row: dict - The CSV row.
    :param field_name: string - The authority link field's machine name.

    :raises WorkbenchValidationException: If the CSV row contains an invalid authority link field value.
    """
    if field_name in row:
        delimited_field_values = row[field_name].split(config["subdelimiter"])
        for field_value in delimited_field_values:
            if len(field_value.strip()):
                if not validate_authority_link_value(
                    field_value.strip(), authority_sources
                ):
                    message = (
                        'Value in field "'
                        + field_name
                        + '" in row with ID "'
                        + row[config["id_field"]]
                        + '" ('
                        + field_value
                        + ") is not a valid authority link field value."
                    )
                    raise WorkbenchValidationException(message)


def validate_authority_link_value(
    authority_link_value: str, authority_sources: list
) -> bool:
    """Validates that the value in 'authority_link_value' has a 'source' and that the URI
    component starts with either 'http://' or 'https://'.
    Parameters
        ----------
        authority_link_value : string
            The authority link string, with a sourcea, URI, and optionally a title.
        authority_sources : list
            The list of authority sources (e.g. lcsh, cash, viaf, etc.) configured for the field.
        Returns
        -------
        boolean
            True if it does, False if not.
    """
    parts = authority_link_value.split("%%", 2)
    if parts[0] not in authority_sources:
        return False
    if re.match(r"^https?://", parts[1]):
        return True
    else:
        return False


def validate_node_created_date_action(
    config: dict,
    row: dict[Union[str, Any], Union[str, Any]],
    field_name: str = "created",
) -> None:
    """Validate that the value in the "created" field of the given CSV row is in the format used by Drupal's 'created' node property
    Parameters
    :param config: dict - The configuration settings defined by WorkbenchConfig.get_config().
    :param row: dict - The CSV row.
    :param field_name: string - The field name to validate.
    :raises WorkbenchValidationException: If the CSV row contains a date in the wrong format.
    """
    if field_name in row:
        field_value = row[field_name]
        if len(field_value) > 0:
            # matches = re.match(r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d$', field_value)
            if not validate_node_created_date_string(field_value):
                message = (
                    'CSV field "created" in record with ID '
                    + row[config["id_field"]]
                    + ' contains a date "'
                    + field_value
                    + '" that is not formatted properly.'
                )
                raise WorkbenchValidationException(message)

            now = datetime.datetime.now()
            # Remove the GMT differential at the end of the time string.
            date_string_trimmed = re.sub(r"[+-]\d\d:\d\d$", "", field_value)
            created_date = datetime.datetime.strptime(
                date_string_trimmed, "%Y-%m-%dT%H:%M:%S"
            )
            if created_date > now:
                message = (
                    'CSV field "created" in record with ID '
                    + row[config["id_field"]]
                    + ' contains a date "'
                    + field_value
                    + '" that is in the future.'
                )
                raise WorkbenchValidationException(message)


def validate_node_created_date_string(created_date_string: str) -> bool:
    """Checks that date_string is in the format used by Drupal's 'created' node property,
    e.g., 2020-11-15T23:49:22+00:00.
    Parameters
    :param created_date_string: str - The date string.
    :return: bool - True if it is valid, False if not.
    """
    if re.match(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d$", created_date_string):
        return True
    else:
        return False


def validate_weight_value(weight_value: str) -> bool:
    """Validates that the value in 'weight_value' is a numeric value.
    Parameters
    :param weight_value: string - The weight value.
    :return: boolean - True if it is valid, False if not
    """
    weight = weight_value.lstrip("0")
    if re.match(r"^\d+$", weight) and int(weight) > 0:
        return True
    else:
        return False


def validate_url_aliases_action(
    ctx: dict, row: dict[Union[str, Any], Union[str, Any]]
) -> None:
    """Checks that URL aliases in the given CSV row don't already exist.
    Parameters
    :param ctx: dict - The context dictionary containing the configuration and other relevant information.
    :param row: dict - The CSV row.
    :raise WorkbenchValidationException: If the CSV row contains a URL alias that already exists in the target Drupal.
    """
    if "url_alias" in row and len(row["url_alias"]) > 0:
        field_value = row["url_alias"]
        if field_value.strip()[0] != "/":
            message = (
                'CSV field "url_alias" in record with ID '
                + row[ctx["config"]["id_field"]]
                + ' contains an alias "'
                + field_value
                + '" that is missing its leading /.'
            )
            raise WorkbenchValidationException(message)

        alias_ping = ping_url_alias(ctx, field_value)
        # @todo: Add 301 and 302 as acceptable status codes?
        if alias_ping == 200:
            message = (
                'CSV field "url_alias" in record with ID '
                + row[ctx["config"]["id_field"]]
                + ' contains an alias "'
                + field_value
                + '" that already exists.'
            )
            raise WorkbenchValidationException(message)


def validate_node_uid_action(
    ctx: dict, row: dict[Union[str, Any], Union[str, Any]]
) -> None:
    """Checks that the user identified in the 'uid' field of the given CSV row exists
    Parameters
    :param ctx: dict - The context dictionary containing the configuration and other relevant information.
    :param row: dict - The CSV row.

    :raise WorkbenchValidationException: If the user identified in the 'uid' field does not exist in the target Drupal.
    """
    if "uid" in row.values():
        field_value = row["uid"]
        if len(field_value) > 0 and ping_uid(ctx, field_value) is False:
            message = f'CSV field "uid" in record with ID {row[ctx["config"]["id_field"]]} contains a user ID "{field_value}" that does not exist in the target Drupal.'
            raise WorkbenchValidationException(message)


def validate_typed_relation_field_value_action(
    ctx: dict,
    field_definitions: dict,
    csv_field_name: str,
    csv_field_value: str,
    row_id: int,
) -> bool:
    """Validate that the value(s) in 'csv_field_value' are valid for a typed relation field.
    :param ctx: dict - The context dictionary containing configuration, logging and other relevant information.
    :param field_definitions: dict - The dictionary of field definitions.
    :param csv_field_name: str - The name of the CSV field to validate.
    :param csv_field_value: str - The value from the CSV field to validate.
    :param row_id: int - The ID of the current row.
    :return: bool - Returns True if new term names are present and valid to add; otherwise False.
    :raise WorkbenchValidationException: If the CSV row contains an invalid typed relation field value.
    """
    new_terms_present = False
    vocabularies = False
    if "vocabularies" in field_definitions[csv_field_name]:
        vocabularies = get_field_vocabularies(field_definitions, csv_field_name)
    delimited_field_values = csv_field_value.split(ctx["config"]["subdelimiter"])
    for field_value in delimited_field_values:
        if len(field_value) == 0:
            continue
        if not re.match("^[0-9a-zA-Z]+:[0-9a-zA-Z]+:.+$", field_value.strip()):
            message = f'Value in field "{csv_field_name}" in row with ID {row_id} ({field_value}) does not use the structure required for typed relation fields.'
            raise WorkbenchValidationException(message)

        # Then, check to see if the relator string (the first two parts of the
        # value) exist in the field_definitions[fieldname]['typed_relations'] list.
        typed_relation_value_parts = csv_field_value.split(":", 2)
        relator_string = (
            typed_relation_value_parts[0] + ":" + typed_relation_value_parts[1]
        )
        if relator_string not in field_definitions[csv_field_name]["typed_relations"]:
            message = f'Value in field "{csv_field_name}" in row with ID {row_id} contains a relator ({relator_string}) that is not configured for that field.'
            raise WorkbenchValidationException(message)
        try:
            if len(vocabularies) > 0:
                delimited_field_values_without_relator_strings = []
                # Strip the relator string out from field_value, leaving the vocabulary ID and term ID/name/URI.
                term_to_check = re.sub("^[0-9a-zA-Z]+:[0-9a-zA-Z]+:", "", field_value)
                delimited_field_values_without_relator_strings.append(term_to_check)

                field_value_to_check = ctx["config"]["subdelimiter"].join(
                    delimited_field_values_without_relator_strings
                )
                if validate_taxonomy_reference_value_action(
                    ctx,
                    field_definitions,
                    csv_field_name,
                    field_value_to_check,
                    row_id,
                ):
                    new_terms_present = True
        except TypeError:
            message = f'Workbench cannot get vocabularies linked to field "{csv_field_name}". Please confirm that field has at least one vocabulary.'
            raise WorkbenchValidationException(message)
    return new_terms_present


def validate_numeric_field_action(
    config: dict, field_value: Union[str, float, int], field_name: str, is_decimal: bool
) -> None:
    """Validate that the value(s) in 'field_name' are valid numeric fields.
    :param config: dict - The configuration settings defined by WorkbenchConfig.get_config().
    :param field_value: str, float, or int - The value(s) to validate.
    :param field_name: str - The name of the CSV field to validate.
    :param is_decimal: bool - Whether or not the field is a decimal number.

    :raise WorkbenchValidationException: If the field is not a valid numeric field.
    """
    delimited_field_values = field_value.split(config["subdelimiter"])
    for field_value_part in delimited_field_values:
        if len(field_value_part.strip()):
            if not value_is_numeric(field_value_part.strip()):
                message = (
                    'Value in field "'
                    + field_name
                    + f'" ({field_value}) is not a valid '
                    + "decimal"
                    if is_decimal
                    else "integer" + " value."
                )
                raise WorkbenchValidationException(message)


def validate_taxonomy_reference_value_action(
    ctx: dict,
    field_definitions: dict,
    csv_field_name: str,
    csv_field_value: str,
    row_id: Union[int, str],
) -> bool:
    """Validate that the value(s) in 'csv_field_value' exist in the vocabularies or are valid to add.
    Parameters
    :param ctx: dict - The context dictionary containing configuration, logging and other relevant information.
    :param field_definitions: dict - The dictionary of field definitions.
    :param csv_field_name: str - The name of the CSV field to validate.
    :param csv_field_value: str - The value from the CSV field to validate.
    :param row_id: Union[int, str] - The ID of the current row.
    :return: bool - Returns True if new term names are present and valid to add; otherwise False.
    """

    # Not an entity reference field on a vocabulary or a typed relation field.
    if (
        field_definitions[csv_field_name]["field_type"]
        in ["entity_reference", "typed_relation"]
        and "vocabularies" not in field_definitions[csv_field_name]
    ):
        return False

    this_fields_vocabularies = get_field_vocabularies(field_definitions, csv_field_name)

    this_field_vocabularies_string = ",".join(this_fields_vocabularies)

    terms_to_check = csv_field_value.split(ctx["config"]["subdelimiter"])
    terms_with_errors = []
    new_terms_to_add = []
    for field_value in terms_to_check:
        # Try to catch internal WorkbenchValidationExceptions and accumulate them in a list
        try:
            # If this is a multi-taxonomy field, all term names (not IDs or URIs) must be namespaced using the vocab_id:term_name pattern,
            # regardless of whether config['allow_adding_terms'] is True. Also, we need to accommodate terms that are namespaced
            # and also contain a ':'.
            if (
                len(this_fields_vocabularies) > 1
                and value_is_numeric(field_value) is False
                and not field_value.startswith("http")
            ):
                field_value = field_value.strip()
                if ":" in field_value:
                    # If the : is present, validate that the namespace is one of the vocabulary IDs referenced by this field.
                    tentative_namespace, _ = field_value.split(":", 1)
                    if tentative_namespace not in this_fields_vocabularies:
                        message = (
                            f'Vocabulary ID "{tentative_namespace}" used in CSV column "{csv_field_name}", row with ID {str(row_id)}'
                            + " does not match any of the vocabularies referenced by the corresponding Drupal field ("
                            + this_field_vocabularies_string
                            + ")."
                        )
                        raise WorkbenchValidationException(message)
                else:
                    message = (
                        f'Term names in CSV field "{csv_field_name}" require a vocabulary namespace; CSV value '
                        f'"{field_value}" in row with ID {str(row_id)} does not have one.'
                    )
                    raise WorkbenchValidationException(message)

                if len(field_value.strip()) > 255:
                    message = (
                        f'CSV field "{csv_field_name}" in record with ID {str(row_id)} contains a taxonomy term that exceeds Drupal\'s limit of 255 characters (length of term is '
                        + str(len(field_value))
                        + " characters)."
                    )
                    raise WorkbenchValidationException(message)

            # Check to see if field_value is a member of the field's vocabularies. First, check whether field_value is a term ID.
            if (
                value_is_numeric(field_value)
                and csv_field_name not in ctx["config"]["columns_with_term_names"]
            ):
                field_value = field_value.strip()
                term_in_vocabs = False
                for vocab_id in this_fields_vocabularies:
                    term_vocab = get_term_vocab(ctx, field_value)
                    if term_vocab == vocab_id:
                        term_in_vocabs = True
                        break
                if not term_in_vocabs:
                    message = (
                        f'CSV field "{csv_field_name}" in row with ID {str(row_id)} contains a term ID ('
                        + f"{field_value}) that is "
                    )
                    if len(this_fields_vocabularies) > 1:
                        message += f"not in one of the referenced vocabularies ({this_field_vocabularies_string})."
                    else:
                        message += f'not in the referenced vocabulary ("{this_fields_vocabularies[0]}").'
                    raise WorkbenchValidationException(message)
            # Then check values that are URIs.
            elif field_value.startswith("http"):
                tid_from_uri = get_term_id_from_uri(ctx, field_value)
                if value_is_numeric(tid_from_uri):
                    term_vocab = get_term_vocab(ctx, tid_from_uri)
                    term_in_vocabs = (
                        term_vocab != False and term_vocab in this_fields_vocabularies
                    )
                    if not term_in_vocabs:
                        message = (
                            f'CSV field "{csv_field_name}" in row with ID {str(row_id)} contains a term URI ({field_value}) that is '
                            + "not in "
                            + ("one of " if len(this_fields_vocabularies) > 1 else "")
                            + (
                                "the referenced vocabular"
                                + ("ies" if len(this_fields_vocabularies) > 1 else "y")
                                + f"({this_field_vocabularies_string})."
                            )
                        )
                        raise WorkbenchValidationException(message)
                else:
                    message = f'Term URI "{field_value}" used in CSV column "{csv_field_name}" row with ID {str(row_id)} does not match any terms.'
                    raise WorkbenchValidationException(message)
            # Finally, check values that are string term names.
            else:

                for vocabulary in this_fields_vocabularies:
                    tid = find_term_in_vocab(ctx, vocabulary, field_value)
                    if not value_is_numeric(tid):
                        # Single taxonomy fields.
                        if len(this_fields_vocabularies) == 1:
                            if ctx["config"]["allow_adding_terms"] is True:
                                # Warn if namespaced term name is not in specified vocab.
                                if tid is not False:
                                    continue
                                if field_value not in new_terms_to_add:
                                    new_terms_to_add.append(field_value)
                                if len(field_value.strip()) > 255:
                                    message = (
                                        f'CSV field "{csv_field_name}" in record with ID {str(row_id)} contains a taxonomy term that exceeds Drupal\'s limit of 255 characters (length of term is '
                                        + str(len(field_value))
                                        + " characters)."
                                    )
                                    raise WorkbenchValidationException(message)
                                message = (
                                    f'CSV field "{csv_field_name}" in row with ID {str(row_id)} contains a term ("{field_value}")'
                                    + '") that is '
                                )

                                if (
                                    this_fields_vocabularies[0]
                                    in ctx["config"]["protected_vocabularies"]
                                ):
                                    message += (
                                        'not in the referenced vocabulary ("'
                                        + this_fields_vocabularies[0]
                                        + '"). The term will not be created since "'
                                        + this_fields_vocabularies[0]
                                        + '" is registered in the "protected_vocabularies" config setting.'
                                    )
                                else:
                                    message += (
                                        'not in the referenced vocabulary ("'
                                        + this_fields_vocabularies[0]
                                        + '"). That term will be created.'
                                    )
                                if ctx["config"]["validate_terms_exist"] is True:
                                    ctx["log"].warning(message)
                            else:
                                message = (
                                    f'CSV field "{csv_field_name}" in row with ID {str(row_id)} contains a term ("{field_value}")'
                                    + '") that is '
                                    + f'not in the referenced vocabulary ("{this_fields_vocabularies[0]}").'
                                )
                                raise WorkbenchValidationException(message)

                        # If this is a multi-taxonomy field, all term names must be namespaced using the vocab_id:term_name pattern,
                        # regardless of whether config['allow_adding_terms'] is True.
                        elif len(this_fields_vocabularies) > 1:
                            # Check to see if the namespaced vocab is referenced by this field.
                            namespace_vocab_id, namespaced_term_name = (
                                field_value.split(":", 1)
                            )
                            if namespace_vocab_id not in this_fields_vocabularies:
                                message = (
                                    f'CSV field "{csv_field_name}" in row with ID {str(row_id)} contains a namespaced term name '
                                    f'("{namespaced_term_name.strip()}") that specifies a vocabulary not associated with that field ('
                                    + namespace_vocab_id
                                    + ")."
                                )
                                raise WorkbenchValidationException(message)

                            tid = find_term_in_vocab(
                                ctx, namespace_vocab_id, namespaced_term_name
                            )

                            # Warn if namespaced term name is not in specified vocab.
                            if ctx["config"]["allow_adding_terms"] is True:
                                if tid is False and field_value not in new_terms_to_add:
                                    message = (
                                        f'CSV field "{csv_field_name}" in row with ID {str(row_id)} contains a term ("'
                                        + namespaced_term_name.strip()
                                        + '") that is '
                                    )

                                    if (
                                        namespace_vocab_id
                                        in ctx["config"]["protected_vocabularies"]
                                    ):
                                        message += (
                                            f'not in the referenced vocabulary ("{namespace_vocab_id}"). The term will not be created since "'
                                            + namespace_vocab_id
                                            + '" is registered in the "protected_vocabularies" config setting.'
                                        )
                                    else:
                                        message += f'not in the referenced vocabulary ("{namespace_vocab_id}"). That term will be created.'
                                    if ctx["config"]["validate_terms_exist"] is True:
                                        ctx["log"].warning(message)
                                    new_terms_to_add.append(field_value)
                                    if len(field_value.strip()) > 255:
                                        message = (
                                            f'CSV field "{csv_field_name}" in record with ID {str(row_id)} contains a taxonomy term that exceeds Drupal\'s limit of 255 characters (length of term is '
                                            + str(len(field_value))
                                            + " characters)."
                                        )
                                        raise WorkbenchValidationException(message)
                            # Die if namespaced term name is not specified vocab.
                            elif tid is False:
                                message = (
                                    f'CSV field "{csv_field_name}" in row with ID {str(row_id)} contains a term ("'
                                    + namespaced_term_name.strip()
                                    + '") that is not in the referenced vocabulary ("'
                                    + namespace_vocab_id
                                    + '").'
                                )
                                raise WorkbenchValidationException(message)
        except WorkbenchValidationException as e:
            terms_with_errors.append((row_id, str(e)))
    if len(terms_with_errors) > 0:
        error_messages = "\n".join(
            [
                f"Row ID {row_id}: {error_message}"
                for row_id, error_message in terms_with_errors
            ]
        )
        raise WorkbenchValidationException(
            f"One or more taxonomy reference values are invalid:\n{error_messages}",
            wrapped=True,
        )
    return len(new_terms_to_add) > 0


def validate_media_track_value(media_track_value: str) -> bool:
    """Validates that the string in "media_track_value" has valid values in its subparts.
    Parameters
        ----------
        media_track_value : string
            The CSV value to validate.
        Returns
        -------
        boolean
            True if it does, False if not.
    """
    valid_kinds = ["subtitles", "descriptions", "metadata", "captions", "chapters"]
    parts = media_track_value.split(":", 3)
    # First part, the label, needs to have a length; second part needs to be one of the
    # values in 'valid_kinds'; third part needs to be a valid Drupal language code; the fourth
    # part needs to end in '.vtt'.
    if (
        len(parts) == 4
        and len(parts[0]) > 0
        and validate_language_code(parts[2])
        and parts[1] in valid_kinds
        and parts[3].lower().endswith(".vtt")
    ):
        return True
    else:
        return False


def validate_term_name_length(
    term_name: str, row_id: Union[int, str], column_name: str
) -> None:
    """Checks that the length of a term name does not exceed
    Drupal's 255 character length.
    Parameters
    :param term_name: str - The taxonomy term name.
    :param row_id: Union[int, str] - The ID of the CSV row.
    :param column_name: str - The name of the CSV column.
    """
    term_name = term_name.strip()
    if len(term_name) > 255:
        message = (
            'CSV field "'
            + column_name
            + '" in record with ID '
            + str(row_id)
            + " contains a taxonomy term that exceeds Drupal's limit of 255 characters (length of term is "
            + str(len(term_name))
            + " characters)."
        )
        message_2 = ' Term provided in CSV is "' + term_name + '".'
        message_3 = " Please reduce the term's length to less than 256 characters."
        raise WorkbenchValidationException(message + message_2 + message_3)


def validate_edtf_date(date: str) -> bool:
    """Validates that the value in 'date' is a valid EDTF date.
    Parameters
    :param date: string - The EDTF date.
    :return: boolean - True if it is valid, False if not.
    """
    date = date.strip()
    # 195X-01~
    # nnnX-nn~
    if re.match(r"^[1-2]\d\dX\-\d\d\~", date):
        return True
    # nnnX?
    elif re.match(r"^[1-2]\d\dX\?", date):
        return True
    # nnXX?
    elif re.match(r"^[1-2]\dXX\?", date):
        return True
    # nXXX?
    elif re.match(r"^[1-2]XXX\?", date):
        return True
    # nXXX~
    elif re.match(r"^[1-2]XXX\~", date):
        return True
    # nnXX~
    elif re.match(r"^[1-2]\dXX\~", date):
        return True
    # nnnX~
    elif re.match(r"^[1-2]\d\dX\~", date):
        return True
    # nXXX%
    elif re.match(r"^[1-2]XXX\%", date):
        return True
    # nnXX%
    elif re.match(r"^[1-2]\dXX\%", date):
        return True
    # nnnX%
    elif re.match(r"^[1-2]\d\dX\%", date):
        return True
    # XXXX?
    elif re.match(r"^XXXX\?", date):
        return True
    # XXXX~
    elif re.match(r"^XXXX\~", date):
        return True
    # XXXX%
    elif re.match(r"^XXXX\%", date):
        return True
    elif edtf_validate.valid_edtf.is_valid(date):
        return True
    else:
        return False


def validate_taxonomy_reference_value(
    ctx: dict,
    field_definitions: dict,
    csv_field_name: str,
    csv_field_value: str,
    row_id: Union[int, str],
) -> Union[bool, None]:
    """Validate that the value(s) in 'csv_field_value' exist in the vocabularies
    referenced by the field 'csv_field_name'.
    Parameters
    :param ctx: dict - The context dictionary containing configuration and other relevant settings and information.
    :param field_definitions: dict - The dictionary of field definitions.
    :param csv_field_name: str - The name of the CSV field to validate.
    :param csv_field_value: str - The value from the CSV field to validate.
    :param row_id: Union[int, str] - The ID of the current row.
    :return: Union[bool, None] - Returns None if no taxonomy reference fields, True if new term names are present; otherwise False.
    """

    this_fields_vocabularies = get_field_vocabularies(field_definitions, csv_field_name)

    # Not an entity reference field on a vocabulary or a typed relation field.
    if (
        field_definitions[csv_field_name]["field_type"]
        in ["entity_reference", "typed_relation"]
        and "vocabularies" in field_definitions[csv_field_name]
    ) is False:
        return None

    this_fields_vocabularies_string = ", ".join(this_fields_vocabularies)

    new_term_names_in_csv = False

    # Allow for multiple values in one field.
    terms_to_check = csv_field_value.split(ctx["config"]["subdelimiter"])
    for field_value in terms_to_check:
        # If this is a multi-taxonomy field, all term names (not IDs or URIs) must be namespaced using the vocab_id:term_name pattern,
        # regardless of whether config['allow_adding_terms'] is True. Also, we need to accommodate terms that are namespaced
        # and also contain a ':'.
        if (
            len(this_fields_vocabularies) > 1
            and value_is_numeric(field_value) is False
            and not field_value.startswith("http")
        ):
            split_field_values = field_value.split(ctx["config"]["subdelimiter"])
            for split_field_value in split_field_values:
                if ":" in field_value:
                    # If the : is present, validate that the namespace is one of the vocabulary IDs referenced by this field.
                    [tentative_namespace, tentative_term_name] = field_value.split(
                        ":", 1
                    )
                    if tentative_namespace not in this_fields_vocabularies:
                        message = (
                            'Vocabulary ID "'
                            + tentative_namespace
                            + '" used in CSV column "'
                            + csv_field_name
                            + '", row with ID '
                            + str(row_id)
                            + " does not match any of the vocabularies referenced by the"
                            + " corresponding Drupal field ("
                            + this_fields_vocabularies_string
                            + ")."
                        )
                        ctx["log"].error(message)
                        raise WorkbenchValidationException(message)
                else:
                    message = (
                        'Term names in CSV field "'
                        + csv_field_name
                        + '" require a vocabulary namespace; CSV value '
                    )
                    message_2 = (
                        '"'
                        + field_value
                        + '" in row with ID '
                        + str(row_id)
                        + " does not have one."
                    )
                    ctx["log"].error(message + message_2)
                    raise WorkbenchValidationException(message + message_2)

                validate_term_name_length(
                    split_field_value, str(row_id), csv_field_name
                )

        # Check to see if field_value is a member of the field's vocabularies. First, check whether field_value is a term ID.
        if (
            value_is_numeric(field_value)
            and csv_field_name not in ctx["config"]["columns_with_term_names"]
        ):
            field_value = field_value.strip()
            term_in_vocabs = False
            for vocab_id in this_fields_vocabularies:
                term_vocab = get_term_vocab(ctx, field_value)
                if term_vocab == vocab_id:
                    term_in_vocabs = True
            if term_in_vocabs is False:
                message = (
                    'CSV field "'
                    + csv_field_name
                    + '" in row with ID '
                    + str(row_id)
                    + " contains a term ID ("
                    + field_value
                    + ") that is "
                )
                if len(this_fields_vocabularies) > 1:
                    message_2 = (
                        "not in one of the referenced vocabularies ("
                        + this_fields_vocabularies_string
                        + ")."
                    )
                else:
                    message_2 = (
                        'not in the referenced vocabulary ("'
                        + this_fields_vocabularies[0]
                        + '").'
                    )
                ctx["log"].error(message + message_2)
                raise WorkbenchValidationException(message + message_2)
        # Then check values that are URIs.
        elif field_value.strip().startswith("http"):
            field_value = field_value.strip()
            tid_from_uri = get_term_id_from_uri(ctx, field_value)
            if value_is_numeric(tid_from_uri):
                term_vocab = get_term_vocab(ctx, tid_from_uri)
                term_in_vocabs = False
                for vocab_id in this_fields_vocabularies:
                    if term_vocab == vocab_id:
                        term_in_vocabs = True
                if term_in_vocabs is False:
                    message = (
                        'CSV field "'
                        + csv_field_name
                        + '" in row with ID '
                        + str(row_id)
                        + " contains a term URI ("
                        + field_value
                        + ") that is "
                    )
                    if len(this_fields_vocabularies) > 1:
                        message_2 = (
                            "not in one of the referenced vocabularies ("
                            + this_fields_vocabularies_string
                            + ")."
                        )
                    else:
                        message_2 = (
                            'not in the referenced vocabulary ("'
                            + this_fields_vocabularies[0]
                            + '").'
                        )
                    ctx["log"].error(message + message_2)
                    raise WorkbenchValidationException(message + message_2)
            else:
                message = (
                    'Term URI "'
                    + field_value
                    + '" used in CSV column "'
                    + csv_field_name
                    + '" row with ID '
                    + str(row_id)
                    + " does not match any terms."
                )
                ctx["log"].error(message)
                raise WorkbenchValidationException(message)
        # Finally, check values that are string term names.
        else:
            new_terms_to_add = []
            for vocabulary in this_fields_vocabularies:
                tid = find_term_in_vocab(ctx, vocabulary, field_value)
                if value_is_numeric(tid) is False:
                    # Single taxonomy fields.
                    if len(this_fields_vocabularies) == 1:
                        if ctx["config"]["allow_adding_terms"] is True:
                            # Warn if namespaced term name is not in specified vocab.
                            if tid is False:
                                new_term_names_in_csv = True
                                validate_term_name_length(
                                    field_value, str(row_id), csv_field_name
                                )
                                message = (
                                    'CSV field "'
                                    + csv_field_name
                                    + '" in row with ID '
                                    + str(row_id)
                                    + ' contains a term ("'
                                    + field_value.strip()
                                    + '") that is '
                                )

                                if (
                                    this_fields_vocabularies[0]
                                    in ctx["config"]["protected_vocabularies"]
                                ):
                                    message_2 = (
                                        'not in the referenced vocabulary ("'
                                        + this_fields_vocabularies[0]
                                        + '"). The term will not be created since "'
                                        + this_fields_vocabularies[0]
                                        + '" is registered in the "protected_vocabularies" config setting.'
                                    )
                                else:
                                    message_2 = (
                                        'not in the referenced vocabulary ("'
                                        + this_fields_vocabularies[0]
                                        + '"). That term will be created.'
                                    )
                                if ctx["config"]["validate_terms_exist"] is True:
                                    ctx["log"].warning(message + message_2)
                        else:
                            new_term_names_in_csv = True
                            message = (
                                'CSV field "'
                                + csv_field_name
                                + '" in row with ID '
                                + str(row_id)
                                + ' contains a term ("'
                                + field_value.strip()
                                + '") that is '
                            )
                            message_2 = (
                                'not in the referenced vocabulary ("'
                                + this_fields_vocabularies[0]
                                + '").'
                            )
                            ctx["log"].error(message + message_2)
                            raise WorkbenchValidationException(message + message_2)

                # If this is a multi-taxonomy field, all term names must be namespaced using the vocab_id:term_name pattern,
                # regardless of whether config['allow_adding_terms'] is True.
                if len(this_fields_vocabularies) > 1:
                    split_field_values = field_value.split(
                        ctx["config"]["subdelimiter"]
                    )
                    for split_field_value in split_field_values:
                        # Check to see if the namespaced vocab is referenced by this field.
                        [namespace_vocab_id, namespaced_term_name] = (
                            split_field_value.split(":", 1)
                        )
                        if namespace_vocab_id not in this_fields_vocabularies:
                            message = (
                                'CSV field "'
                                + csv_field_name
                                + '" in row with ID '
                                + str(row_id)
                                + " contains a namespaced term name "
                            )
                            message_2 = (
                                '("'
                                + namespaced_term_name.strip()
                                + '") that specifies a vocabulary not associated with that field ('
                                + namespace_vocab_id
                                + ")."
                            )
                            ctx["log"].error(message + message_2)
                            raise WorkbenchValidationException(message + message_2)

                        tid = find_term_in_vocab(
                            ctx, namespace_vocab_id, namespaced_term_name
                        )

                        # Warn if namespaced term name is not in specified vocab.
                        if ctx["config"]["allow_adding_terms"] is True:
                            if (
                                tid is False
                                and split_field_value not in new_terms_to_add
                            ):
                                new_term_names_in_csv = True
                                message = (
                                    'CSV field "'
                                    + csv_field_name
                                    + '" in row with ID '
                                    + str(row_id)
                                    + ' contains a term ("'
                                    + namespaced_term_name.strip()
                                    + '") that is '
                                )

                                if (
                                    namespace_vocab_id
                                    in ctx["config"]["protected_vocabularies"]
                                ):
                                    message_2 = (
                                        'not in the referenced vocabulary ("'
                                        + namespace_vocab_id
                                        + '"). The term will not be created since "'
                                        + namespace_vocab_id
                                        + '" is registered in the "protected_vocabularies" config setting.'
                                    )
                                else:
                                    message_2 = (
                                        'not in the referenced vocabulary ("'
                                        + namespace_vocab_id
                                        + '"). That term will be created.'
                                    )
                                if ctx["config"]["validate_terms_exist"] is True:
                                    ctx["log"].warning(message + message_2)
                                new_terms_to_add.append(split_field_value)

                                validate_term_name_length(
                                    split_field_value,
                                    str(row_id),
                                    csv_field_name,
                                )
                        # Die if namespaced term name is not specified vocab.
                        else:
                            if tid is False:
                                message = (
                                    'CSV field "'
                                    + csv_field_name
                                    + '" in row with ID '
                                    + str(row_id)
                                    + ' contains a term ("'
                                    + namespaced_term_name.strip()
                                    + '") that is '
                                )
                                message_2 = (
                                    'not in the referenced vocabulary ("'
                                    + namespace_vocab_id
                                    + '").'
                                )
                                ctx["log"].warning(message + message_2)
                                raise WorkbenchValidationException(message + message_2)

    return new_term_names_in_csv


def validate_required_fields_have_values_action(
    config: dict, required_fields: list, row: dict
) -> None:
    """Check that required fields have values in the given CSV row. If not, log an error and exit.
    Parameters
    :param config: dict - The configuration settings defined by WorkbenchConfig.get_config().
    :param required_fields: list - List of required field names.
    :param row: dict - The CSV row.

    :raise WorkbenchValidationException: If a required field is empty in the given row.
    """
    for required_field in required_fields:
        if (
            required_field == "field_model"
            and config["paged_content_from_directories_parents_exist"] is True
            and "paged_content_page_model_tid" in config.keys()
            and config["paged_content_page_model_tid"] is not None
        ):
            continue
        if required_field not in row or len(row[required_field].strip()) == 0:
            message = f"Required Drupal field \"{required_field}\" in row with ID \"{row[config['id_field']]}\" is empty."
            raise WorkbenchValidationException(message)


def validate_input_dir(config: dict) -> None:
    """Check that the input directory specified in the configuration exists. If not,
    log an error and exit.
    Parameters
    :param config: dict - The configuration settings defined by WorkbenchConfig.get_config().
    """
    # Check existence input directory.
    if os.path.isabs(config["input_dir"]):
        input_dir_path = config["input_dir"]
    else:
        input_dir_path = os.path.abspath(config["input_dir"])
    if not os.path.exists(input_dir_path):
        message = (
            'Input directory specified in the "input_dir" configuration setting ("'
            + config["input_dir"]
            + '") not found.'
        )
        logging.error(message)
        sys.exit("Error: " + message)


def validate_entity_reference_view_endpoints(
    ctx: dict, csv_column_headers: list
) -> None:
    """Validate that the entity reference view endpoints specified in the configuration are accessible and that the corresponding CSV columns exist."""
    # Check the configuration that is necessary for enabling use of term names in Entity Reference Views fields.
    for entity_reference_view_field_name, entity_reference_view_endpoint in (
        ctx["config"].get("entity_reference_view_endpoints", {}).items()
    ):
        if entity_reference_view_field_name not in csv_column_headers:
            message = f'CSV column {entity_reference_view_field_name} identified in "entity_reference_view_endpoints" is not in your CSV file.'
            ctx["log"].error(message)
            raise WorkbenchValidationException(message)
        view_url = (
            f'{ctx["config"]["host"]}/{entity_reference_view_endpoint.lstrip("/")}'
        )
        view_path_status_code = ping_view_endpoint(ctx, view_url)
        if view_path_status_code != 200:
            message = f'Cannot access View REST export configured in "entity_reference_view_endpoints" ({view_url}).'
            ctx["log"].error(message)
            raise WorkbenchValidationException(message)
        else:
            message = f'View REST export configured in "entity_reference_view_endpoints" ({view_url}) is accessible.'
            ctx["log"].info(message)


def validate_media_use_tid(
    ctx: dict,
    media_use_tid_value_from_csv: Union[int, str, None] = None,
    csv_row_id: Union[int, str, None] = None,
) -> None:
    """Validate whether the term ID, term name, or terms URI provided in the
    config value for media_use_tid is in the Islandora Media Use vocabulary.
    :param ctx: dict - The configuration settings and other relevant contextual data and logging.
    :param media_use_tid_value_from_csv: int or str - The term ID, term name, or term URI to validate.
    :param csv_row_id: int or str - The CSV row ID, if applicable.

    :raise WorkbenchValidationException: If the term ID, term name, or term URI is not found in the Islandora Media Use vocabulary.
    """
    if (
        media_use_tid_value_from_csv is not None
        and csv_row_id is not None
        and len(str(media_use_tid_value_from_csv)) > 0
    ):
        media_use_tid_value = media_use_tid_value_from_csv
        message_wording = ' in the CSV "media_use_tid" column '
    else:
        media_use_tid_value = ctx["config"]["media_use_tid"]
        message_wording = ' in configuration option "media_use_tid" '

    media_use_terms = str(media_use_tid_value).split(ctx["config"]["subdelimiter"])
    for media_use_term in media_use_terms:
        if value_is_numeric(
            media_use_term
        ) is not True and media_use_term.strip().startswith("http"):
            media_use_tid = get_term_id_from_uri(ctx, media_use_term.strip())
            row_id_msg = (
                f" {message_wording}"
                if csv_row_id is None
                else f' provided in "media_use_tid" field in CSV row {str(csv_row_id)}'
            )
            if media_use_tid is False:
                message = f'URI "{media_use_term}" provided{row_id_msg} does not match any taxonomy terms.'
                ctx["log"].error(message)
                raise WorkbenchValidationException(message)
            elif media_use_term.strip() != "http://pcdm.org/use#OriginalFile":
                message = (
                    f'Warning: URI "{media_use_term}" provided{row_id_msg}'
                    + "will assign an Islandora Media Use term that might conflict with derivative media. "
                    + "You should temporarily disable the Context or Action that generates those derivatives."
                )
                ctx["log"].warning(message)
        elif not value_is_numeric(media_use_term):
            media_use_tid = find_term_in_vocab(
                ctx, "islandora_media_use", media_use_term.strip()
            )
            if media_use_tid is False:
                row_id_msg = (
                    " configuration option"
                    if csv_row_id is None
                    else f" field in CSV row {str(csv_row_id)}"
                )
                message = (
                    'Warning: Term name "'
                    + media_use_term.strip()
                    + f'" used in the "media_use_tid"{row_id_msg} does not match any taxonomy terms.'
                )
                ctx["log"].warning(message)
                raise WorkbenchValidationException(message)

        else:
            # Confirm the tid exists and is in the islandora_media_use vocabulary
            term_endpoint = (
                ctx["config"]["host"]
                + "/taxonomy/term/"
                + str(media_use_term.strip())
                + "?_format=json"
            )
            headers = {"Accept": "application/json"}
            response = issue_request(ctx, "GET", term_endpoint, headers)
            if response.status_code == 404:
                row_id_msg = (
                    " configuration option"
                    if csv_row_id is None
                    else f" field in CSV row {str(csv_row_id)}"
                )
                message = f'Warning: Term ID "{media_use_term}" used in the "media_use_tid"{row_id_msg} is not a term ID (term doesn\'t exist).'
                ctx["log"].error(message)
                raise WorkbenchValidationException(message)
            elif response.status_code == 200:
                response_body = response.json()
                row_id_msg = (
                    " configuration option"
                    if csv_row_id is None
                    else f" field in CSV row {str(csv_row_id)}"
                )
                if "vid" in response_body:
                    if response_body["vid"][0]["target_id"] != "islandora_media_use":
                        message = f'Term ID "{str(media_use_term)}" used in the "media_use_tid"{row_id_msg} is not in the Islandora Media Use vocabulary.'
                        ctx["log"].error(message)
                        raise WorkbenchValidationException(message)
                elif "field_external_uri" in response_body:
                    if (
                        response_body["field_external_uri"][0]["uri"]
                        != "http://pcdm.org/use#OriginalFile"
                    ):
                        message = (
                            f'Warning: Term ID "{media_use_term}" used in the "media_use_tid"{row_id_msg} '
                            + "will assign an Islandora Media Use term that might conflict with derivative media. "
                            + " You should temporarily disable the Context or Action that generates those derivatives."
                        )
                        ctx["log"].warning(message)


def validate_media_use_tids_in_csv_action(ctx: dict, row: dict) -> None:
    """Validate 'media_use_tid' values in a single CSV row.
    :param ctx: dict - The context dictionary.
    :param row: dict - The CSV row.

    :raise WorkbenchValidationException: If the term ID, term name, or term URI is not found in the Islandora Media Use vocabulary.
    """
    if ctx["config"]["task"] == "add_media":
        csv_id_field = "node_id"
    else:
        csv_id_field = ctx["config"]["id_field"]

    if "media_use_tid" in row:
        delimited_field_values = row["media_use_tid"].split(
            ctx["config"]["subdelimiter"]
        )
        for field_value in delimited_field_values:
            if len(field_value.strip()) > 0:
                validate_media_use_tid(ctx, field_value, row[csv_id_field])


def validate_media_use_tid_in_additional_files_setting(
    ctx: dict, media_use_tid_value: Union[int, str], additional_field_name: str
) -> None:
    """Validate whether the term ID registered in the "additional_files" config setting
    is in the Islandora Media Use vocabulary.
    :param ctx: dict - The context dictionary containing configuration settings and logging.
    :param media_use_tid_value: int or str - The term ID, term name, or term URI to validate.
    :param additional_field_name: str - The name of the field in the "additional_files" config setting.
    :raise WorkbenchValidationException: If the term ID, term name, or term URI is not found in the Islandora Media Use vocabulary.
    :raise WorkbenchValidationWarning: If the term ID, term name, or term URI is found in the Islandora Media Use vocabulary but may conflict with derivative media.
    """
    media_use_tids = []
    if ctx["config"]["subdelimiter"] in str(media_use_tid_value):
        media_use_tids = str(media_use_tid_value).split(ctx["config"]["subdelimiter"])
    else:
        media_use_tids.append(media_use_tid_value)

    for media_use_tid in media_use_tids:
        if not value_is_numeric(media_use_tid) and media_use_tid.strip().startswith(
            "http"
        ):
            media_use_tid = get_term_id_from_uri(ctx, media_use_tid.strip())
        elif not value_is_numeric(
            media_use_tid
        ) and not media_use_tid.strip().startswith("http"):
            media_use_tid = find_term_in_vocab(
                ctx, "islandora_media_use", media_use_tid.strip()
            )

        term_endpoint = (
            ctx["config"]["host"]
            + "/taxonomy/term/"
            + str(media_use_tid).strip()
            + "?_format=json"
        )
        headers = {"Content-Type": "application/json"}
        response = issue_request(ctx, "GET", term_endpoint, headers)
        if response.status_code == 404:
            message = (
                'Term ID "'
                + str(media_use_tid)
                + '" registered in the "additional_files" config option '
                + 'for field "'
                + additional_field_name
                + "\" is not a term ID (term doesn't exist)."
            )
            raise WorkbenchValidationException(message)
        if response.status_code == 200:
            response_body = response.json()
            if "vid" in response_body:
                if response_body["vid"][0]["target_id"] != "islandora_media_use":
                    message = (
                        'Term ID "'
                        + str(media_use_tid)
                        + '" registered in the "additional_files" config option '
                        + 'for field "'
                        + additional_field_name
                        + '" is not in the Islandora Media Use vocabulary.'
                    )
                    raise WorkbenchValidationException(message)
            if "field_external_uri" in response_body:
                if (
                    len(response_body["field_external_uri"]) > 0
                    and response_body["field_external_uri"][0]["uri"]
                    != "http://pcdm.org/use#OriginalFile"
                ):
                    # TODO: This message is never output?
                    message = (
                        'Warning: Term ID "'
                        + str(media_use_tid)
                        + '" registered in the "additional_files" config option '
                        + 'for CSV field "'
                        + additional_field_name
                        + '" will assign an Islandora Media Use term that might '
                        + "conflict with derivative media. You should temporarily disable the Context or Action that generates those derivatives."
                    )
                else:
                    # There is no field_external_uri so we can't identify the term. Provide a generic message.
                    message = (
                        'Warning: Terms registered in the "additional_files" config option '
                        + 'for CSV field "'
                        + additional_field_name
                        + '" may assign an Islandora Media Use term that will '
                        + "conflict with derivative media. You should temporarily disable the Context or Action that generates those derivatives."
                    )
                    raise WorkbenchValidationWarning(message)

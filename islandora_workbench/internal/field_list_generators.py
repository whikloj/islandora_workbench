"""Generate lists of fields based on their field type and presence in the CSV file."""


def generate_geolocation_field_list(
    field_definitions: dict, field_names_in_csv: list
) -> list:
    """Generate a list of geolocation fields that are present in the CSV file.
    Parameters:
    :param field_definitions: dict - the field definitions from Drupal
    :param field_names_in_csv: list - the list of field names in the CSV file
    """
    return _generate_general_field_lists(
        field_definitions, field_names_in_csv, "geolocation"
    )


def generate_link_field_list(field_definitions: dict, field_names_in_csv: list) -> list:
    """Generate a list of link fields that are present in the CSV file.
    Parameters:
    :param field_definitions: dict - the field definitions from Drupal
    :param field_names_in_csv: list - the list of field names in the CSV file
    """
    return _generate_general_field_lists(field_definitions, field_names_in_csv, "link")


def generate_authority_link_field_list(
    field_definitions: dict, field_names_in_csv: list
) -> list:
    """Generate a list of authority link fields that are present in the CSV file.
    Parameters:
    :param field_definitions: dict - the field definitions from Drupal
    :param field_names_in_csv: list - the list of field names in the CSV file
    """
    return _generate_general_field_lists(
        field_definitions, field_names_in_csv, "authority_link"
    )


def generate_edtf_field_list(field_definitions: dict, field_names_in_csv: list) -> list:
    """Generate a list of EDTF fields that are present in the CSV file.
    Parameters:
    :param field_definitions: dict - the field definitions from Drupal
    :param field_names_in_csv: list - the list of field names in the CSV file
    """
    return _generate_general_field_lists(field_definitions, field_names_in_csv, "edtf")


def _generate_general_field_lists(
    field_definitions: dict, field_names_in_csv: list, field_type: str
) -> list:
    """Generate a list of fields of a specific type that are present in the CSV file.
    Parameters:
    :param field_definitions: dict - the field definitions from Drupal
    :param field_names_in_csv: list - the list of field names in the CSV file
    :param field_type: str - the field type to filter by (e.g., "authority_link", "edtf")
    """
    return [
        key
        for key, val in field_definitions.items()
        if val["field_type"] == field_type and key in field_names_in_csv
    ]


def generate_cardinality_field_list(
    field_definitions: dict, csv_column_headers: list
) -> dict:
    """Generate a list of fields with cardinality >= 1 that are present in the CSV file.
    Parameters:
    :param field_definitions: dict - the field definitions from Drupal
    :param csv_column_headers: list - the list of column headers in the CSV file
    """
    return {
        key: field_definitions[key]["cardinality"]
        for key in csv_column_headers
        if key in field_definitions
        and field_definitions[key]["cardinality"] > 0
        and key != "title"
    }


def generate_taxonomy_term_reference_field_list(
    field_definitions: dict, csv_column_headers: list
) -> list:
    """Generate a list of taxonomy term reference fields that are present in the CSV file.
    Parameters:
    :param field_definitions: dict - the field definitions from Drupal
    :param csv_column_headers: list - the list of column headers in the CSV file
    """
    return [
        key
        for key, val in field_definitions.items()
        if val["field_type"] == "entity_reference"
        and val["target_type"] == "taxonomy_term"
        and key in csv_column_headers
    ]


def generate_typed_relation_field_list(
    field_definitions: dict, csv_column_headers: list
) -> list:
    """Generate a list of typed relation reference fields that are present in the CSV file.
    Parameters:
    :param field_definitions: dict - the field definitions from Drupal
    :param csv_column_headers: list - the list of column headers in the CSV file

    :return: list - a list of typed relation field names that are present in the CSV file
    """
    return [
        key
        for key, val in field_definitions.items()
        if val["field_type"] == "typed_relation"
        and "typed_relations" in val
        and key in csv_column_headers
    ]


def generate_text_with_allowed_field_list(
    field_definitions: dict, csv_column_headers: list
) -> dict:
    """Generate a list of fields that have allowed values defined in their field definitions and are present in the CSV file.
    :param field_definitions: dict - the field definitions from Drupal
    :param csv_column_headers: list - the list of column headers in the CSV file
    :return: dict - a dictionary where keys are field names and values are their corresponding allowed values
    """
    return {
        key: field_definitions[key]["allowed_values"]
        for key in csv_column_headers
        if key in field_definitions
        and "allowed_values" in field_definitions[key]
        and field_definitions[key]["allowed_values"] is not None
    }


def generate_max_length_field_list(
    field_definitions: dict, csv_column_headers: list
) -> dict:
    """Generate a dictionary of fields that have a max_length defined in their field definitions and are present in the CSV file.
    :param field_definitions: dict - the field definitions from Drupal
    :param csv_column_headers: list - the list of column headers in the CSV file
    :return: dict - a dictionary where keys are field names and values are their corresponding max_length values
    """
    return {
        key: field_definitions[key]["max_length"]
        for key in csv_column_headers
        if key in field_definitions
        and "max_length" in field_definitions[key]
        and field_definitions[key]["max_length"] is not None
    }


def generate_numeric_field_list(
    field_definitions: dict, csv_column_headers: list
) -> dict:
    """Generate a list of numeric fields that are present in the CSV file.
    :param field_definitions: dict - the field definitions from Drupal
    :param csv_column_headers: list - the list of column headers in the CSV file
    :return: dict - a dictionary where keys are field names and values are whether it is a decimal containing field
    """
    return {
        key: field_definitions[key]["field_type"] in ["decimal", "float"]
        for key in csv_column_headers
        if key in field_definitions
        and "field_type" in field_definitions[key]
        and field_definitions[key]["field_type"] in ["decimal", "float", "integer"]
    }


def generate_media_field_list(config: dict, csv_column_headers: list) -> dict:
    """Generate a list of media fields that are present in the CSV file.
    :param config: dict - The configuration dictionary.
    :param csv_column_headers: list - the list of column headers in the CSV file
    :return: dict - a dictionary where keys are field names and values are media bundles parsed from the field_name
    """
    return {k: k.split(":")[1] for k in csv_column_headers if k.startswith("media:")}

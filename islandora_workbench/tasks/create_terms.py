from typing import Union, Generator

from islandora_workbench.checks.validation import (
    validate_geolocation_fields_action,
    validate_link_value,
    validate_authority_link_value,
    validate_edtf_date,
    validate_taxonomy_reference_value_action,
    validate_typed_relation_field_value_action,
)
from islandora_workbench.drupal.fields import (
    get_required_bundle_fields,
    find_or_create_term,
)
from islandora_workbench.drupal.field_definitions import get_field_definitions
from islandora_workbench.exceptions import WorkbenchValidationException
from islandora_workbench.tasks import Task
from islandora_workbench.utils import parents_first_order, get_field_vocabularies


class CreateTermsTask(Task):

    name = "create_terms"
    required_fields = ("term_name",)
    required_config_keys = ("task", "host", "username", "password", "vocab_id")
    parent_id_field = (
        "parent"  # Necessary so the ParentPrecedsChildCheck uses the correct field.
    )
    id_field = "term_name"

    def __init__(self, ctx: dict):
        super().__init__(ctx)
        if "vocab_id" not in self.ctx["config"]:
            raise ValueError("Missing required config key: vocab_id")
        self.required_fields = tuple(
            get_required_bundle_fields(
                self.ctx, "taxonomy_term", self.ctx["config"]["vocab_id"]
            )
            + list(self.required_fields)
        )
        self.field_configs["entity_field_definitions"] = get_field_definitions(
            self.ctx, "taxonomy_term", self.ctx["config"]["vocab_id"]
        )

    def general_checks(self):
        self.generate_field_lists(self.ctx["csv"].field_names)
        taxonomy_reference_errors = []
        for taxonomy_reference_field in self.field_configs["taxonomy_term_reference"]:
            try:
                vocabularies = get_field_vocabularies(
                    self.field_configs["entity_field_definitions"],
                    taxonomy_reference_field,
                )
                _ = len(vocabularies)
            except TypeError:
                message = f'Workbench cannot get vocabularies linked to field "{taxonomy_reference_field}". Please confirm that field has at least one vocabulary.'
                taxonomy_reference_errors.append(message)

        if len(taxonomy_reference_errors) > 0:
            error_messages = "\n".join(taxonomy_reference_errors)
            self.ctx["log"].error(
                f"Errors found in taxonomy reference field configuration:\n{error_messages}"
            )
            raise WorkbenchValidationException(
                f"Errors found in taxonomy reference field configuration:\n{error_messages}"
            )

    def row_checks(self, row: Union[dict, str], row_number: int):
        row_errors = []
        if "term_name" in row and len(row["term_name"]) > 255:
            message = f"The 'term_name' column in row for term '{row['term_name']}' of your CSV file exceeds Drupal's maximum length of 255 characters."
            row_errors.append((row_number, message))

        for geolocation_field in self.field_configs["geolocation"]:
            try:
                validate_geolocation_fields_action(
                    self.ctx["config"], row, geolocation_field
                )
            except WorkbenchValidationException as e:
                row_errors.append((row_number, str(e)))

        for link_field in self.field_configs["link"]:
            if link_field in row and len(row[link_field]) > 0:
                link_value = row[link_field].strip()
                delimited_field_values = link_value.split(
                    self.ctx["config"]["subdelimiter"]
                )
                for field_value in delimited_field_values:
                    if len(field_value.strip()) > 0 and not validate_link_value(
                        field_value
                    ):
                        message = (
                            f'Value in field "{link_field}" in row with ID {row[self.id_field]} ('
                            + f"{field_value}) is not a valid link field value."
                        )
                        row_errors.append((row_number, message))

        for authority_link_field in self.field_configs["authority_link"]:
            if authority_link_field in row and len(row[authority_link_field]) > 0:
                authority_link_value = row[authority_link_field].strip()
                delimited_field_values = authority_link_value.split(
                    self.ctx["config"]["subdelimiter"]
                )
                for field_value in delimited_field_values:
                    if len(
                        field_value.strip()
                    ) > 0 and not validate_authority_link_value(
                        field_value.strip(),
                        self.field_configs["entity_field_definitions"][
                            authority_link_field
                        ]["authority_sources"],
                    ):
                        message = (
                            f'Value in field "{authority_link_field}" in row with ID {row[self.id_field]} ('
                            + f"{field_value}) is not a valid authority link field value."
                        )
                        row_errors.append((row_number, message))

        for edtf_field in self.field_configs["edtf"]:
            if edtf_field in row and len(row[edtf_field]) > 0:
                edtf_value = row[edtf_field].strip()
                delimited_field_values = edtf_value.split(
                    self.ctx["config"]["subdelimiter"]
                )
                for field_value in delimited_field_values:
                    if len(field_value.strip()) > 0 and not validate_edtf_date(
                        field_value.strip()
                    ):
                        message = (
                            f'Value in field "{edtf_field}" in row with ID {row[self.id_field]} ('
                            + f"{field_value}) is not a valid EDTF date/time."
                        )
                        row_errors.append((row_number, message))

        for cardinality_field, cardinality_value in self.field_configs["cardinality"]:
            delimited_field_values = row[cardinality_field].split(
                self.ctx["config"]["subdelimiter"]
            )
            if len(delimited_field_values) > cardinality_value:
                message = (
                    f'CSV field "{cardinality_field}" in record with ID {row[self.id_field]} contains more values '
                    + f'than the number of values allowed for that field (max {cardinality_value}). Workbench with add only the first{"" if cardinality_value == 1 else f" {cardinality_value}"} value(s) for that field.'
                )
                self.ctx["log"].warning(message)

        for header in self.field_configs["max_length"]:
            delimited_field_values = row[header].split(
                self.ctx["config"]["subdelimiter"]
            )
            for field_value in delimited_field_values:
                if len(field_value) > int(
                    self.field_configs["entity_field_definitions"][header]["max_length"]
                ):
                    message = (
                        f'CSV field "{header}" in record with ID {row[self.id_field]} contains a value that is '
                        + f'longer ({str(len(field_value))} characters) than allowed for that field ({str(self.field_configs["entity_field_definitions"][header]["max_length"])}) '
                        + " characters). Workbench will truncate this value prior to populating Drupal."
                    )
                    self.ctx["log"].warning(message)

        self.testing_flags["has_new_taxonomy_terms"] = False
        for taxonomy_reference_field in self.field_configs["taxonomy_term_reference"]:
            if len(row[taxonomy_reference_field]) > 0:
                try:
                    if validate_taxonomy_reference_value_action(
                        self.ctx,
                        self.field_configs["entity_field_definitions"],
                        taxonomy_reference_field,
                        row[taxonomy_reference_field],
                        row[self.id_field],
                    ):
                        self.testing_flags["has_new_taxonomy_terms"] = True
                except WorkbenchValidationException as e:
                    if e.wrapped:
                        # Wrapped exception is the compilation of one or more validation errors for the individual values in a multi-valued typed relation field.
                        row_errors.append((row_number, str(e)))

        self.testing_flags["has_new_typed_relation_terms"] = False
        for typed_relation_reference_field in self.field_configs["typed_relation"]:
            if len(row[typed_relation_reference_field]) > 0:
                delimited_field_values = row[typed_relation_reference_field].split(
                    self.ctx["config"]["subdelimiter"]
                )
                for field_value in delimited_field_values:
                    if len(field_value.strip()) > 0:
                        try:
                            if validate_typed_relation_field_value_action(
                                self.ctx,
                                self.field_configs["entity_field_definitions"],
                                typed_relation_reference_field,
                                field_value.strip(),
                                row[self.id_field],
                            ):
                                self.testing_flags["has_new_typed_relation_terms"] = (
                                    True
                                )
                        except WorkbenchValidationException as e:
                            message = (
                                f'Value in field "{typed_relation_reference_field}" in row with ID {row[self.id_field]} ('
                                + f"{field_value}) is not a valid typed relation reference field value: {str(e)}"
                            )
                            row_errors.append((row_number, message))

        if len(row_errors) > 0:
            error_messages = "\n".join(
                [
                    f"Row {row_num}: {error_message}"
                    for row_num, error_message in row_errors
                ]
            )
            self.ctx["log"].error(f"Errors found in CSV data:\n{error_messages}")
            raise WorkbenchValidationException(
                f"Errors found in CSV data:\n{error_messages}"
            )

    def finish_checks(self):
        if len(self.field_configs["geolocation"]) > 0:
            message = "OK, geolocation field values in the CSV file validate."
            self.ctx["log"].info(message)
        if len(self.field_configs["link"]) > 0:
            message = "OK, link field values in the CSV file validate."
            self.ctx["log"].info(message)
        if len(self.field_configs["authority_link"]) > 0:
            message = "OK, authority link field values in the CSV file validate."
            self.ctx["log"].info(message)
        if len(self.field_configs["edtf"]) > 0:
            message = "OK, EDTF field values in the CSV file validate."
            self.ctx["log"].info(message)
        if len(self.field_configs["typed_relation"]) > 0:
            message = "OK, term IDs/names used in typed relation fields in the CSV file exist in their respective taxonomies"
            if (
                self.testing_flags["has_new_typed_relation_terms"]
                and self.ctx["config"]["allow_adding_terms"]
            ):
                if self.ctx["config"]["log_term_creation"] is True:
                    message += (
                        " (new terms will be created as noted in the Workbench log)."
                    )
                else:
                    message += ' (new terms will be created but not noted in the Workbench log since "log_term_creation" is set to false).'
            else:
                message += "."
            self.ctx["log"].info(message)
        if len(self.field_configs["taxonomy_term_reference"]) > 0:
            if (
                self.testing_flags["has_new_taxonomy_terms"]
                and self.ctx["config"]["allow_adding_terms"]
            ):
                if self.ctx["config"]["validate_terms_exist"]:
                    message = "OK, term IDs/names in CSV file exist in their respective taxonomies (new terms will be created"
                    if self.ctx["config"]["log_term_creation"] is True:
                        message += " as noted in the Workbench log)."
                    else:
                        message += ' but not noted in the Workbench log since "log_term_creation" is set to false).'
                    self.ctx["log"].info(message)
                else:
                    message = "Skipping check for existence of terms (note: new terms will be created "
                    if self.ctx["config"]["log_term_creation"] is True:
                        message += "as noted in the Workbench log)."
                    else:
                        message += 'but not noted in the Workbench log - "log_term_creation" is set to false).'
                    self.ctx["log"].warning(message)
            elif not self.testing_flags["has_new_taxonomy_terms"]:
                # All term IDs are in their field's vocabularies.
                self.ctx["log"].info(
                    "OK, term IDs/names in CSV file exist in their respective taxonomies."
                )

    def general_process(self):
        self.required_fields = tuple(
            get_required_bundle_fields(
                self.ctx, "taxonomy_term", self.ctx["config"]["vocab_id"]
            )
            + list(self.required_fields)
        )
        self.field_configs["entity_field_definitions"] = get_field_definitions(
            self.ctx, "taxonomy_term", self.ctx["config"]["vocab_id"]
        )

    def row_process(self, row: Union[dict, str], row_number: int):
        term_id = find_or_create_term(
            self.ctx, self.ctx["config"]["vocab_id"], row["term_name"], row
        )
        if term_id is False:
            self.ctx["log"].error(
                f'Error: Term "{row["term_name"]}" not created. See log for more information.'
            )
            return

    def rows(self):
        """Override the rows method to reorder the rows if necessary."""
        if not self.ctx["config"]["reorder_rows"]:
            # We didn't reorder the rows when preprocessing the CSV, so now we have to.
            for row in self.reorder_rows():
                yield row
        else:
            for row in self.ctx["csv"].rows():
                yield row

    def reorder_rows(self) -> Generator[dict, None, None]:
        """We didn't reorder the rows when preprocessing the CSV, so now we have to."""
        ids = []
        parents = []
        original_rows = []
        for row_number, row in enumerate(self.ctx["csv"].rows(), start=1):
            ids.append((row.get(self.id_field) or "").strip())
            parents.append((row.get("parent") or "").strip())
            original_rows.append(row)

        # Reorder the rows.
        order = parents_first_order(ids, parents)
        for index in order:
            row = original_rows[index]
            yield row

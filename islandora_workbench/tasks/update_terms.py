from typing import Union

from islandora_workbench.drupal.client import (
    find_term_in_vocab,
    get_term_field_values,
    issue_request,
)
from islandora_workbench.drupal.fields import WorkbenchFieldFactory, ping_term
from islandora_workbench.drupal.taxonomy import get_term, update_term
from islandora_workbench.tasks.create_terms import CreateTermsTask
from islandora_workbench.utils import value_is_numeric


class UpdateTermsTask(CreateTermsTask):

    name = "update_terms"
    required_fields = ("term_id",)
    parent_id_field = "parent"
    id_field = "term_id"

    def row_process(self, row: Union[dict, str], row_number: int):
        if not value_is_numeric(row["term_id"]):
            row["term_id"] = str(
                find_term_in_vocab(
                    self.ctx, self.ctx["config"]["vocab_id"], row["term_id"]
                )
            )
        term_ping_result = ping_term(self.ctx, row["term_id"])

        if not term_ping_result:
            self.ctx["log"].warning(
                f"Warning: Term {row['term_id']} not found or not accessible, skipping update.",
                log_only=self.ctx["config"]["progress_bar"],
            )
            return

        term_fields = list(get_term(self.ctx, row["term_id"]).keys())

        term = {
            "vid": [
                {
                    "target_id": self.ctx["config"]["vocab_id"],
                    "target_type": "taxonomy_vocabulary",
                }
            ],
        }

        term_field_values = get_term_field_values(self.ctx, row["term_id"])

        if (
            "term_name" in self.ctx["csv"].field_names
            and row["term_name"].strip() != ""
        ):
            term["name"] = [{"value": row["term_name"]}]

        # Some optional term base fields.
        if "parent" in self.ctx["csv"].field_names and len(row["parent"].strip()) != 0:
            if not value_is_numeric(row["parent"]):
                row["parent"] = find_term_in_vocab(
                    self.ctx, self.ctx["config"]["vocab_id"], row["parent"]
                )
            term["parent"] = [{"target_id": row["parent"]}]

        if (
            "weight" in self.ctx["csv"].field_names
            and len(row["weight"].strip()) != 0
            and value_is_numeric(row["weight"])
        ):
            term["weight"] = [{"value": row["weight"]}]

        if (
            "description" in self.ctx["csv"].field_names
            and len(row["description"].strip()) != 0
        ):
            term["description"] = [{"value": row["description"]}]

        if (
            "published" in self.ctx["csv"].field_names
            and len(row["published"].strip()) != 0
        ):
            term["status"] = [{"value": row["published"]}]

        # Add custom (non-required) fields.
        reserved_fields = [
            "parent",
            "weight",
            "description",
            "term_name",
            "published",
        ]
        all_fields = ["term_id"] + term_fields + reserved_fields
        custom_fields = list(set(self.ctx["csv"].field_names) - set(all_fields))
        if len(custom_fields) > 0:
            message = f'Term {row["term_name"]} does not have "{", ".join(custom_fields)}" field(s), skipping update.'
            self.ctx["log"].warning(message)
            return

        for custom_field in custom_fields:

            # 'term_name' is a reserved CSV field.
            # 'parent' is a reserved CSV field.
            # 'weight' is a reserved CSV field.
            # 'description' is a reserved CSV field.
            # 'published' is a reserved CSV field.
            if custom_field in [
                "term_name",
                "parent",
                "weight",
                "description",
                "published",
            ]:
                continue

            # Assemble Drupal field structures from CSV data. If new field types are added to
            # fields.py, they need to be registered in the following if/elif/else block.
            field = WorkbenchFieldFactory.get_field_handler(
                self.field_configs["entity_field_definitions"][custom_field][
                    "field_type"
                ]
            )
            term = field.update(
                self.ctx,
                self.field_configs["entity_field_definitions"],
                term,
                row,
                custom_field,
                term_field_values[custom_field],
            )

            term_endpoint = (
                f'{self.ctx["config"]["host"]}/taxonomy/term/{row["term_id"]}'
            )
            update_response = update_term(self.ctx["config"], row["term_id"], term)
            if update_response["success"]:
                self.ctx["log"].info(
                    f'Term {row["term_name"]} at {term_endpoint} updated successfully.',
                    log_only=self.ctx["config"]["progress_bar"],
                )
            else:
                message = f'Term {row["term_name"]} at {term_endpoint} update failed.'
                self.ctx["log"].error(
                    message,
                    log_message=message + f": {update_response['message']}",
                )
                self.ctx["log"].error(
                    f'JSON request body used in previous PATCH to "{term_endpoint}" was {term}.'
                )

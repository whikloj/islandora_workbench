import csv
import os
from typing import Union

from islandora_workbench.drupal.field_definitions import get_field_definitions
from islandora_workbench.tasks import Task


class GetCsvTemplateTask(Task):

    name = "get_csv_template"
    required_fields = ()
    required_config_keys = ()
    is_use_csv = False

    def __init__(self, ctx: dict):
        super().__init__(ctx)
        self.id_field = ctx["config"]["id_field"]

    def general_checks(self):
        # This only runs, it has no --check action.
        pass

    def row_checks(self, row: Union[dict, str], row_number: int):
        # This only runs, it has no --check action.
        pass

    def general_process(self):
        """Generates a CSV file template for node import based on field definitions.
        Parameters
        :param config: dict - The configuration settings defined by WorkbenchConfig.get_config().
        :param args: Namespace - The command-line arguments passed to Workbench.
        """
        self.field_configs["entity_field_definitions"] = get_field_definitions(
            self.ctx, "node", self.ctx["config"]["content_type"]
        )

        field_labels = dict()
        field_labels["REMOVE THIS COLUMN (KEEP THIS ROW)"] = "LABEL (REMOVE THIS ROW)"

        required = dict()
        required["REMOVE THIS COLUMN (KEEP THIS ROW)"] = (
            "REQUIRED IN CREATE TASKS (REMOVE THIS ROW)"
        )
        required["title"] = "Yes"
        required["uid"] = "No"
        required["langcode"] = "No"
        required["created"] = "No"
        required[self.id_field] = "Yes"
        required["file"] = "Yes" if self.ctx["config"]["nodes_only"] else "No"

        mapping = dict()
        mapping["string"] = "Free text"
        mapping["string_long"] = "Free text"
        mapping["text"] = "Free text"
        mapping["text_long"] = "Free text"
        mapping["geolocation"] = "+49.16,-123.93"
        mapping["entity_reference"] = "100 [or term name or http://foo.com/someuri]"
        mapping["edtf"] = "2020-10-28"
        mapping["typed_relation"] = "relators:art:30"
        mapping["integer"] = 100

        sample_data = dict()
        sample_data["REMOVE THIS COLUMN (KEEP THIS ROW)"] = (
            "SAMPLE DATA (REMOVE THIS ROW)"
        )
        sample_data[self.id_field] = "0001"
        sample_data["file"] = "myimage.jpg"
        sample_data["uid"] = "21"
        sample_data["langcode"] = "fr"
        sample_data["created"] = "2020-11-15T23:49:22+00:00"
        sample_data["title"] = "Free text"

        cardinality = dict()
        cardinality["REMOVE THIS COLUMN (KEEP THIS ROW)"] = (
            "NUMBER OF VALUES ALLOWED (REMOVE THIS ROW)"
        )
        cardinality[self.id_field] = "1"
        cardinality["file"] = "1"
        cardinality["uid"] = "1"
        cardinality["langcode"] = "1"
        cardinality["created"] = "1"
        cardinality["title"] = "1"

        docs = dict()
        docs["string"] = "Single-valued fields"
        docs["string_long"] = "Single-valued fields"
        docs["text"] = "Single-valued fields"
        docs["text_long"] = "Single-valued fields"
        docs["geolocation"] = "Geolocation fields"
        docs["entity_reference"] = "Taxonomy reference fields"
        docs["edtf"] = "EDTF fields"
        docs["typed_relation"] = "Typed Relation fields"
        docs["integer"] = "Single-valued fields"

        docs_tips = dict()
        docs_tips["REMOVE THIS COLUMN (KEEP THIS ROW)"] = (
            "SECTION IN DOCUMENTATION (REMOVE THIS ROW)"
        )
        docs_tips[self.id_field] = "Required fields"
        docs_tips["file"] = "Required fields"
        docs_tips["uid"] = "Base fields"
        docs_tips["langcode"] = "Base fields"
        docs_tips["created"] = "Base fields"
        docs_tips["title"] = "Base fields"
        docs_tips["field_member_of"] = ""

        # Only loop through the field definitions once.
        for field_name, field_def in self.field_configs["entity_field_definitions"]:
            field_labels[field_name] = (
                field_def["label"] if field_def["label"] != "" else ""
            )
            if field_def["required"] != "":
                required[field_name] = "Yes" if field_def["required"] else "No"
            if field_def["field_type"] in mapping.keys():
                sample_data[field_name] = mapping[field_def["field_type"]]
            cardinality[field_name] = (
                "unlimited"
                if field_def["cardinality"] == -1
                else field_def["cardinality"]
            )
            docs_tips[field_name] = (
                docs[field_def["field_type"]]
                if field_def["field_type"] in docs.keys()
                else ""
            )

        csv_file_path = os.path.join(
            self.ctx["config"]["input_dir"],
            self.ctx["config"]["input_csv"] + ".csv_file_template",
        )
        with open(csv_file_path, "a+", encoding="utf-8") as csv_file:
            writer = csv.DictWriter(
                csv_file, fieldnames=sample_data.keys(), lineterminator="\n"
            )
            writer.writeheader()
            # We want the labels and required rows to appear as the second and third rows so
            # add them before we add the sample data.
            writer.writerow(field_labels)
            writer.writerow(required)
            writer.writerow(sample_data)
            writer.writerow(cardinality)
            writer.writerow(docs_tips)

        self.ctx["log"].info(f"CSV template saved at {csv_file_path}.")

    def row_process(self, row: Union[dict, str], row_number: int):
        # This only runs to produce a CSV template, it does not process rows.
        pass

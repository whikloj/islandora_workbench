import json
from typing import Optional

from cachetools import cached, LFUCache
from cachetools.keys import hashkey

from islandora_workbench.drupal.client import get_entity_field_config, get_entity_field_storage, get_entity_fields
from islandora_workbench.utils import integration_supports_field_bundle


def parse_field_definition(
    ctx: dict, fields: dict, entity_type: str, bundle_type: str
) -> dict:
    """Parse a single field's definition into a more digestible format.
    Parameters
    :param ctx: dict - The configuration settings and other context information.
    :param fields: dict - The field names and information or just names. From get_entity_fields().
    :param entity_type: string - One of 'node', 'media', 'taxonomy_term', or 'paragraph'.
    :param bundle_type: string - The bundle type of the entity.
    :return: dict - A dictionary with the field's properties in a more digestible format.
    """
    field_definitions = {}
    for fieldname, field_info in fields.items():
        if integration_supports_field_bundle(ctx):
            field_config = field_info["config"]
            field_storage_config = field_info["storage_config"]
        else:
            raw_field_config = get_entity_field_config(
                ctx, fieldname, entity_type, bundle_type
            )
            field_config = json.loads(raw_field_config)
            raw_field_storage = get_entity_field_storage(ctx, fieldname, entity_type)
            field_storage_config = json.loads(raw_field_storage)
        # Currently skip all base fields as they screw up required field checks.
        if (
            "is_base_field" in field_config.keys()
            and field_config["is_base_field"] is True
        ):
            continue
        field_definitions[fieldname] = {}
        field_definition = {"entity_type": field_config["entity_type"]}

        if field_config["entity_type"] == "media":
            field_definition["media_type"] = field_config["bundle"]

        field_definition["required"] = field_config["required"]
        field_definition["label"] = field_config["label"]

        if "dependencies" in field_config and "config" in field_config["dependencies"]:
            # Base fields tend to lack the dependencies key.
            vocabularies = [
                x.replace("taxonomy.vocabulary.", "")
                for x in field_config["dependencies"]["config"]
                if x.startswith("taxonomy.vocabulary.")
            ]
            if len(vocabularies) > 0:
                field_definition["vocabularies"] = vocabularies

        # Reference 'handler' could be nothing, 'default:taxonomy_term' (or some other entity type), or 'views'.
        if "handler" in field_config["settings"]:
            field_definition["handler"] = field_config["settings"]["handler"]
        else:
            field_definition["handler"] = None

        if "handler_settings" in field_config["settings"]:
            field_definition["handler_settings"] = field_config["settings"][
                "handler_settings"
            ]
        else:
            field_definition["handler_settings"] = None

        if entity_type == "media":
            if "file_extensions" in field_config["settings"]:
                field_definition["file_extensions"] = field_config["settings"][
                    "file_extensions"
                ]

        field_definition["field_type"] = field_storage_config["type"]
        field_definition["cardinality"] = field_storage_config["cardinality"]

        if "max_length" in field_storage_config["settings"]:
            field_definition["max_length"] = field_storage_config["settings"][
                "max_length"
            ]
        else:
            field_definition["max_length"] = None

        if "target_type" in field_storage_config["settings"]:
            field_definition["target_type"] = field_storage_config["settings"][
                "target_type"
            ]
        else:
            field_definition["target_type"] = None

        if (
            field_storage_config["type"] == "typed_relation"
            and "rel_types" in field_config["settings"]
        ):
            field_definition["typed_relations"] = field_config["settings"]["rel_types"]

        if "authority_sources" in field_config["settings"]:
            field_definition["authority_sources"] = list(
                field_config["settings"]["authority_sources"].keys()
            )
        else:
            field_definition["authority_sources"] = None

        if "allowed_values" in field_storage_config["settings"]:
            field_definition["allowed_values"] = list(
                field_storage_config["settings"]["allowed_values"].keys()
            )
        else:
            field_definition["allowed_values"] = None

        if field_config["field_type"].startswith("text"):
            field_definition["formatted_text"] = True
        else:
            field_definition["formatted_text"] = False
        field_definitions[fieldname] = field_definition

    return field_definitions


def cache_key(*args):
    """Custom cache key function for get_field_definitions.
    We want to cache field definitions by entity type and bundle, but because the bundle_type is not required means we
    need to handle getting the content_type config key to construct the cache key.
    Parameters
    :param args: The arguments passed to get_field_definitions, which are ctx, entity_type, and bundle_type.
    Returns
    :return: A cache key string constructed from the entity type and bundle type (or content type for nodes).
    """
    if len(args) <= 2:
        raise ValueError(
            "cache_key function requires at least 3 arguments to construct a cache key."
        )
    else:
        return hashkey(args[1], args[2])


@cached(cache=LFUCache(maxsize=128), key=cache_key)
def get_field_definitions(
    ctx: dict, entity_type: str, bundle_type: str, node_max_length: Optional[int] = None
) -> dict:
    """Get field definitions from Drupal.

    Parameters
    ----------
    ctx : dict
        The context dictionary containing the configuration and other relevant data.
    entity_type : string
        One of 'node', 'media', 'taxonomy_term', or 'paragraph'.
    bundle_type : string, optional
        None for nodes (the content type can optionally be gotten from config),
        the vocabulary name, or the media type (image', 'document', 'audio',
        'video', 'file', etc.).
    node_max_length : int, optional
        The maximum length of the node title field.
    Returns
    -------
    dict
        A dictionary with field names as keys and values arrays containing
        field config data. Config data varies slightly by entity type.
    """
    if entity_type == "node":
        max_length = node_max_length
        label = "Title"
        field_key = "title"

    elif entity_type == "taxonomy_term":
        max_length = 255
        label = "Name"
        field_key = "term_name"

    elif entity_type == "media":
        max_length = 255
        label = "Name"
        field_key = "name"

    fields = get_entity_fields(ctx, entity_type, bundle_type)
    field_definitions = parse_field_definition(
        ctx, fields, entity_type, bundle_type
    )

    if entity_type != "paragraph":
        # Paragraphs don't seem to need this field defined.
        field_definitions[field_key] = {
            "entity_type": entity_type,
            "required": True,
            "label": label,
            "field_type": "string",
            "cardinality": 1,
            "max_length": max_length,
            "target_type": None,
            "handler": None,
            "handler_settings": None,
        }


    return field_definitions

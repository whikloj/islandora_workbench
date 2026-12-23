import argparse
import json
import os
from logging import Logger
from typing import Optional, Any

from islandora_workbench.config import do_overrides
from islandora_workbench.internal import Reporter, ResponseTimeTracker
from islandora_workbench.state.node_id_map import NodeIdMap


def is_secondary_task(config: dict) -> bool:
    """
    Determine if the current task is a secondary task based on the configuration.
    :param config: The configuration settings defined by workbench_config.get_config().
    :return: True if the task is a secondary task, False otherwise.
    """
    return os.environ.get(
        "ISLANDORA_WORKBENCH_SECONDARY_TASKS"
    ) is not None and os.path.abspath(config["config_file"]) in json.loads(
        os.environ["ISLANDORA_WORKBENCH_SECONDARY_TASKS"]
    )


def initialize_context(
    config: dict,
    args: argparse.Namespace,
    log: Optional[Logger] = None,
    node_map: Optional[NodeIdMap] = None,
) -> dict:
    """Initialize the context object with the given configuration, an optional logger, and optional node ID map.
    :param config: The configuration settings defined by workbench_config.get_config().
    :param args: The command-line arguments parsed by argparse.
    :param log: An optional Logger instance for logging.
    :param node_map: An optional NodeIdMap instance for managing node IDs. If not provided, create a new NodeIdMap.
    :return: The initialized context object.

    Other potential context keys added for specific tasks:
    - "output_csv_writer": An instance of OutputCSVWriter for writing to the output CSV.
    - "progress_bar": An instance of an InitBar for displaying progress.
    - "rollback": An instance of RollbackMgr for writing rollback CSV and configurations.
    - "response_time_tracker": An instance of ResponseTimeTracker for tracking response times.
    """
    if is_secondary_task(config):
        config["query_csv_id_to_node_id_map_for_parents"] = True
    ctx: dict[str, Any] = {
        "config": config,
        "log": Reporter(log if log is not None else None),
    }
    do_overrides(ctx, args)
    ctx["node_map"] = node_map if node_map is not None else NodeIdMap(ctx)
    ctx["response_time_tracker"] = ResponseTimeTracker(ctx)
    return ctx

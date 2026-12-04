from logging import Logger
from typing import Optional, Any

from islandora_workbench.internal import Reporter, ResponseTimeTracker
from islandora_workbench.state.node_id_map import NodeIdMap


def initialize_context(config: dict, log: Optional[Logger] = None, node_map: Optional[NodeIdMap] = None) -> dict:
    """Initialize the context object with the given configuration, an optional logger, and optional node ID map.
    :param config: The configuration settings defined by workbench_config.get_config().
    :param log: An optional Logger instance for logging.
    :param node_map: An optional NodeIdMap instance for managing node IDs. If not provided, create a new NodeIdMap.
    :return: The initialized context object.

    Other potential context keys added for specific tasks:
    - "output_csv_writer": An instance of OutputCSVWriter for writing to the output CSV.
    - "progress_bar": An instance of an InitBar for displaying progress.
    - "rollback": An instance of RollbackMgr for writing rollback CSV and configurations.
    """
    ctx: dict[str, Any] = {
        "config": config,
        "log": Reporter(log if log is not None else None),
        "node_map": node_map if node_map is not None else NodeIdMap(config),
    }
    ctx["response_time_tracker"] = ResponseTimeTracker(ctx)
    return ctx

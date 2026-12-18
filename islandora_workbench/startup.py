import argparse
import datetime
import json
import os

from islandora_workbench.config import WorkbenchConfig, print_config, do_overrides
from islandora_workbench.context import initialize_context
from islandora_workbench.drupal.client import ping_islandora
from islandora_workbench.internal import get_integration_module_version
from islandora_workbench.tasks import get_task


def startup(args: argparse.Namespace):
    """
    Startup function to initialize the application context and logger.
    :param args: The command-line arguments parsed by argparse.
    :return: A dictionary containing the application context and logger.
    """
    wc = WorkbenchConfig(args)
    context = initialize_context(wc.get_config(), wc.get_logger())
    try:
        do_overrides(context, args)

        if args.print_config:
            print_config(context)
            return

        ping_islandora(context, print_message=False)

        context["EXECUTION_START_TIME"] = datetime.datetime.now()
        get_integration_module_version(context)

        task = get_task(context)
        if task.is_check_mode:
            task.check()
        else:
            task.run()
    finally:
        context["node_map"].close()

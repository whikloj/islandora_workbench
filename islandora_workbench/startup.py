import argparse
import json
import logging
import sys
import time
from argparse import Namespace

import requests

from islandora_workbench.config import WorkbenchConfig, print_config, do_overrides
from islandora_workbench.context import initialize_context
from islandora_workbench.drupal.client import ping_islandora, \
    get_mid_from_media_url_alias
from islandora_workbench.internal import get_integration_module_version
from islandora_workbench.drupal.utils import issue_request
from islandora_workbench.drupal.media import remove_media_and_file
from islandora_workbench.drupal.node import get_nid_from_url_alias
from islandora_workbench.tasks import get_task
from islandora_workbench.utils import value_is_numeric


def startup(args: argparse.Namespace):
    """
    Startup function to initialize the application context and logger.
    :param args: The command-line arguments parsed by argparse.
    :return: A dictionary containing the application context and logger.
    """
    config = WorkbenchConfig(args)
    context = initialize_context(config.get_config(), config.get_logger())
    try:
        do_overrides(context, args)

        if args.print_config:
            print_config(context)
            return

        ping_islandora(context["config"], print_message=False)

        context["EXECUTION_START_TIME"] = time.time()
        context["INTEGRATION_MODULE_VERSION"] = get_integration_module_version(context["config"])

        task = get_task(context)
        if task.is_check_mode:
            task.check()
        else:
            task.run()
    finally:
        context["node_map"].close()

"""Internal checks and functions for Islandora Workbench."""

import logging
import os
import sys
from collections import deque
from pathlib import Path
from typing import Union

from rich.console import Console

from islandora_workbench.drupal.client import issue_request
from islandora_workbench.exceptions import WorkbenchException
from islandora_workbench.utils import convert_semver_to_number


def create_temp_dir(config: dict):
    """Creates the temporary directory if it doesn't already exist.
    Parameters
    :param config: dict - The configuration settings defined by WorkbenchConfig.get_config().
    """
    if os.path.exists(config["temp_dir"]):
        temp_dir_exists_message = "already exists"
        make_temp_dir = False
    else:
        temp_dir_exists_message = "does not exist, will create it"
        make_temp_dir = True

    if config["temp_dir"] == config["input_dir"]:
        logging.info(
            f"Using directory defined in the 'input_dir' config setting ({config['input_dir']}) as the temporary directory ({temp_dir_exists_message})."
        )
    else:
        logging.info(
            f"Using directory defined in the 'temp_dir' config setting ({config['temp_dir']}) as the temporary directory ({temp_dir_exists_message})."
        )

    if make_temp_dir is True:
        Path(config["temp_dir"]).mkdir(exist_ok=True)


def check_integration_module_version(ctx: dict, log_success: bool = True) -> None:
    """Verifies if the minimum required version of the workbench integration module is being used.

    Parameters
    ----------
    ctx : dict
        The context dictionary containing the configuration settings.
    log_success : bool
        Whether or not to log that the desired version of the module is installed
        on the remote Drupal. Lack of minimum version is always logged.
    Returns
    -------
    None
    """
    version = get_integration_module_version(ctx)

    integration_module_min_version = "1.0"
    log_message = f'Drupal must be running version {integration_module_min_version} or higher of the Islandora Workbench Integration module. ({ctx["config"]["host"]} is running version {version}).'

    #####################################################################################################################
    # Add logic here that maps a feature to a miniumum Integration module version, and produces a specific log message. #
    #####################################################################################################################
    if ctx["config"]["use_workbench_permissions"] is True:
        integration_module_min_version = "1.2"
        log_message = f'In order to use the "use_workbench_permissions" config setting, Drupal must be running version {integration_module_min_version} or higher of the Islandora Workbench Integration module ({ctx["config"]["host"]} is running version {version}).'
    #####################################################################################################################

    if version is False:
        message = f"Workbench cannot determine the Islandora Workbench Integration module's version number. It must be version {integration_module_min_version} or higher."
        ctx["log"].error(message)
        raise WorkbenchException(message)
    else:
        version_number = convert_semver_to_number(version)
        minimum_version_number = convert_semver_to_number(
            integration_module_min_version
        )
        if version_number < minimum_version_number:
            console_message = f'The Islandora Workbench Integration module installed on {ctx["config"]["host"]} must be upgraded to version {integration_module_min_version}. See your Workbench log for more information.'
            ctx["log"].error(console_message, log_message=log_message)
            raise WorkbenchException(console_message)
        else:
            if log_success is True:
                ctx["log"].info(
                    f'OK, Islandora Workbench Integration module installed on {ctx["config"]["host"]} is at version {version}.'
                )


class Reporter:
    """A simple reporter that provides a message to logs and/or console."""

    def __init__(self, logger=None, console=None):
        self.logger = logger or logging.getLogger("islandora_workbench")
        self.console = console or Console(soft_wrap=True)

    def debug(self, message, log_message=None, log_only=False, print_only=False):
        """Log a debug message.
        :param message: Message to be logged
        :param log_message: Optional message to be logged (if different from message)
        :param log_only: If True, only log the message without printing to console
        :param print_only: If True, only print the message to console without logging
        """
        self._process_message(
            message,
            log_message=log_message,
            log_only=log_only,
            print_only=print_only,
            level="debug",
        )

    def info(self, message, log_message=None, log_only=False, print_only=False):
        """Log an info message.
        :param message: Message to be logged
        :param log_message: Optional message to be logged (if different from message)
        :param log_only: If True, only log the message without printing to console
        :param print_only: If True, only print the message to console without logging
        """
        self._process_message(
            message,
            log_message=log_message,
            log_only=log_only,
            print_only=print_only,
            level="info",
        )

    def warning(self, message, log_message=None, log_only=False, print_only=False):
        """Log a warning message.
        :param message: Message to be logged
        :param log_message: Optional message to be logged (if different from message)
        :param log_only: If True, only log the message without printing to console
        :param print_only: If True, only print the message to console without logging
        """
        self._process_message(
            message,
            log_message=log_message,
            log_only=log_only,
            print_only=print_only,
            level="warning",
        )

    def error(self, message, log_message=None, log_only=False, print_only=False):
        """Log an error message.
        :param message: Message to be logged
        :param log_message: Optional message to be logged (if different from message)
        :param log_only: If True, only log the message without printing to console
        :param print_only: If True, only print the message to console without logging
        """
        self._process_message(
            message, log_message=log_message, log_only=log_only, level="error"
        )

    def _process_message(
        self, message, log_message=None, print_only=False, log_only=False, level="info"
    ):
        """Process the message for logging and/or console output.
        :param message: Message to be logged
        :param log_message: Optional message to be logged (if different from message)
        :param print_only: If True, only print the message to console without logging
        :param log_only: If True, only log the message without printing to console
        :param level: Logging level (info, error, debug)
        """
        if log_message is None:
            log_message = message
        if not print_only or log_only:
            if level == "info":
                self.logger.info(log_message)
            elif level == "warning":
                self.logger.warning(log_message)
            elif level == "error":
                self.logger.error(log_message)
            elif level == "debug":
                self.logger.debug(log_message)
        if print_only or not log_only:
            # Prepend the level to the message for console output (i.e. info => Info, error => Error, etc.)
            self.console.print(level[0].upper() + level[1:] + ": " + message)


class ResponseTimeTracker:
    """A class to track and calculate the average response time of the most recent HTTP requests."""

    def __init__(self, ctx: dict):
        """Initializes the ResponseTimeTracker with a logger and a flag to log samples.
        :param ctx: The context dictionary containing configuration and logger.
        """
        self.logger = ctx["log"]
        self.log_sample = ctx["config"]["log_response_time"]
        self.response_times: deque[float] = deque(maxlen=20)

    def calculate_response_time_trend(self, response_time: Union[int, float]) -> float:
        """Gets the average response time from the most recent 20 HTTP requests.
        :param response_time: Response time of current request, in seconds.
        :return float: The average response time of the most recent requests up to 20.
        """
        self.response_times.append(response_time)
        if self.log_sample:
            self.logger.info("Response time trend sample: %s", self.response_times)
        average = sum(self.response_times) / len(self.response_times)
        return average


def get_integration_module_version(ctx: dict) -> Union[str, bool]:
    """Get the Islandora Workbench Integration module's version number.

    Parameters
    ----------
    ctx : dict
        The context dictionary containing the configuration settings.
    Returns
    -------
    string|False
        The version number string (i.e., may contain -dev, etc.) from the
        Islandora Workbench Integration module.
    """
    if (
        "INTEGRATION_MODULE_VERSION" not in ctx.keys()
        or ctx["INTEGRATION_MODULE_VERSION"] is None
    ):
        url = ctx["config"]["host"] + "/islandora_workbench_integration/version"
        response = issue_request(ctx, "GET", url)
        if response.status_code == 200:
            version_body = response.json()
            ctx["INTEGRATION_MODULE_VERSION"] = version_body[
                "integration_module_version"
            ]
        else:
            ctx["log"].warning(
                f"Attempt to get the Islandora Workbench Integration module's version number returned a {response.status_code} status code"
            )
            return False

    return ctx["INTEGRATION_MODULE_VERSION"]


def is_running_in_docker() -> bool:
    """Assumes Dockerfile sets an environment variable ISLANDORA_WORKBENCH_IS_RUNNING_IN_DOCKER.
    If that environment variable is not present, return False.
    """
    if "ISLANDORA_WORKBENCH_IS_RUNNING_IN_DOCKER" in os.environ:
        return True
    else:
        return False

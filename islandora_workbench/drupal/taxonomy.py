"""Higher level taxonomy related functions for creating and updating terms in Drupal."""

import logging
from typing import Union

from islandora_workbench.drupal.utils import issue_request


def get_term(ctx: dict, term_id: Union[str, int]) -> Union[dict, None]:
    """Get a term from Drupal by its term ID.
    Parameters
        ----------
        ctx: dict
            The context dictionary containing the configuration and other relevant data.
        term_id: string|int
            The term ID to retrieve.
    Returns
    -------
        dict|None
            The term data as a dictionary, or None if the term could not be retrieved.
    """
    response = issue_request(
        ctx["config"], "GET", ctx["config"]["host"] + "/taxonomy/term/" + str(term_id) + "?_format=json"
    )
    if response.status_code == 200:
        return response.json()
    else:
        ctx["log"].warning(
            f"Failed to retrieve term with ID {term_id}. HTTP status code: {response.status_code}"
        )
        return None

def update_term(ctx: dict, term_id: Union[str, int], term_data: dict) -> dict:
    """Update a term in Drupal by its term ID.
    Parameters
        ----------
        ctx: dict
            The context dictionary containing the configuration and other relevant data.
        term_id: string|int
            The term ID to update.
        term_data: dict
            The term data to update.
    Returns
    -------
        dict
            Dict with keys 'success', 'status_code' and 'message'.
    """
    response = issue_request(
        ctx["config"], "PATCH", ctx["config"]["host"] + "/taxonomy/term/" + str(term_id) + "?_format=json", json_data=term_data
    )
    result = {
        "success": response.status_code in [200, 204],
        "status_code": response.status_code,
        "message": response.text
    }
    if not result["success"]:
        ctx["log"].warning(
            f"Failed to update term with ID {term_id}. HTTP status code: {response.status_code}"
        )
    return result


def ping_vocabulary(config: dict, vocab_id: str) -> bool:
    """Ping the node to see if it exists.

    Parameters
    ----------
    config : dict
        The configuration settings defined by workbench_config.get_config().
    vocab_id : str
        The string with the vocabulary ID being pinged.
    Returns
    -------
    boolean
        Returns Ture if HTTP status code returned is 200, if not False is returned.
    """
    url = (
        config["host"]
        + "/entity/taxonomy_vocabulary/"
        + vocab_id.strip()
        + "?_format=json"
    )
    response = issue_request(config, "GET", url)
    if response.status_code == 200:
        return True
    else:
        logging.warning(
            "Node ping (GET) on %s returned a %s status code.",
            url,
            response.status_code,
        )
        return False



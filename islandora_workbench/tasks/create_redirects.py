from typing import Union

from islandora_workbench.drupal.utils import issue_request
from islandora_workbench.exceptions import WorkbenchValidationException
from islandora_workbench.tasks import Task


class CreateRedirectsTask(Task):

    name = "create_redirects"
    required_fields = ("redirect_source", "redirect_target")
    required_config_keys = ("host", "redirect_status_code")

    def general_checks(self):
        # Ping /entity/redirect and expect a 405 response.
        endpoint_ping_response = issue_request(
            self.ctx, "HEAD", "/entity/redirect?_format=json", allow_redirects=True
        )
        if endpoint_ping_response.status_code != 405:
            message = (
                'Cannot access "'
                + self.ctx["config"]["host"].rstrip("/")
                + "/entity/redirect"
                + '". Please confirm that the "Redirect" REST endpoint is configured properly.'
            )
            self.ctx["log"].error(message)
            raise WorkbenchValidationException(message)

        self.testing_flags["redirect_warnings"] = False

    def row_checks(self, row: Union[dict, str], row_number: int):
        try:
            self.do_redirect_check(row, row_number)
        except RedirectInternalException as e:
            self.ctx["log"].warning(str(e), log_only=True)
            self.testing_flags["redirect_warnings"] = True
            return

        redirect_source = row.get("redirect_source", "").strip()
        message = f'Redirect source path "{redirect_source}" (row {row_number}) does not exist so is available as a redirect.'
        self.ctx["log"].info(message, log_only=True)

    def finish_checks(self):
        if self.testing_flags["redirect_warnings"]:
            message = "One or more warnings were generated during the redirect creation checks. Please review the log file for details."
            self.ctx["log"].warning(message, display_only=True)

    def general_process(self):
        pass

    def row_process(self, row: Union[dict, str], row_number: int):
        try:
            self.do_redirect_check(row, row_number)
        except RedirectInternalException as e:
            # Catch the exception and log it, but we don't fail the entire run because of it. We just skip this row.
            self.ctx["log"].warning(str(e))
            return

        redirect_source = row.get("redirect_source", "").strip().lstrip("/")
        redirect_target = row.get("redirect_target", "").strip()

        redirect = {
            "type": [{"value": "redirect"}],
            "redirect_source": [{"path": redirect_source}],
            "redirect_redirect": [{"uri": redirect_target}],
            "status_code": [{"value": int(self.ctx["config"]["redirect_status_code"])}],
        }
        redirect_endpoint = self.ctx["config"]["host"] + "/entity/redirect?_format=json"
        headers = {"Content-Type": "application/json"}
        response = issue_request(self.ctx, "POST", redirect_endpoint, headers, redirect)
        if response.status_code == 201:
            message = (
                f'OK, Redirect from "{redirect_source}" to "{redirect_target}" created.'
            )
            self.ctx["log"].info(message, log_only=self.ctx["config"]["progress_bar"])
        else:
            message = f'OK, Redirect from "{redirect_source}" to "{redirect_target}" not created.'
            self.ctx["log"].error(
                message + " See log for more info.",
                log_message=message + f" HTTP status code: {response.status_code}",
                log_only=self.ctx["config"]["progress_bar"],
            )

    def do_redirect_check(self, row: Union[dict, str], row_number: int):
        """Internal checks because we do the same checks in check_row() and process_row()
        :param row: The row from the CSV file.
        :param row_number: The row number in the CSV file.
        :return: None
        :raise RedirectInternalException: If the redirect source path is already a redirect or exists.
        """
        redirect_source = row.get("redirect_source", "").strip()
        redirect_target = row.get("redirect_target", "").strip()

        if len(redirect_source) == 0:
            message = f"Redirect source value in input CSV row {row_number} is empty. Redirect will not be created."
            raise RedirectInternalException(message)

        if len(redirect_target) == 0:
            message = f"Redirect target value in input CSV row {row_number} is empty. Redirect will not be created."
            raise RedirectInternalException(message)

        if redirect_source.lower().startswith(("http://", "https://")):
            message = (
                'Redirect source values cannot contain a hostname, they must be a path only, without a hostname. Please correct "'
                + redirect_source
                + f'" (row {row_number}).'
            )
            raise RedirectInternalException(message)

        # Check to see if the redirect source value is already a redirect. We don't use issue_request()
        # since we don't want to override config["allow_redirects"] for this one request.
        is_redirect_url = self.ctx["config"]["host"].rstrip("/") + "/" + redirect_source
        is_redirect_response = issue_request(
            self.ctx, "HEAD", is_redirect_url, allow_redirects=False
        )
        if str(is_redirect_response.status_code).startswith("30"):
            message = (
                f'Redirect source path "{redirect_source}" (row {row_number}) is already a redirect to "'
                + is_redirect_response.headers["Location"]
                + f'" (HTTP response code is {is_redirect_response.status_code}).'
            )
            raise RedirectInternalException(message)
        elif is_redirect_response.status_code != 404:
            # We've already tested for 3xx responses, so assume that the path exists if not 404 response code.
            message = f'Redirect source path "{redirect_source}" (row {row_number}) already exists.'
            raise RedirectInternalException(message)


class RedirectInternalException(Exception):
    """Exception raised when a redirect source path is already a redirect or exists."""

    pass

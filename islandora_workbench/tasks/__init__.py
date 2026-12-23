import importlib

from .base import Task

# Task registry to hold all the tasks to be available to workbench.
task_registry = {
    "add_alt_text": "islandora_workbench.tasks.add_alt_text.AddAltTextTask",
    "add_media": "islandora_workbench.tasks.add_media.AddMediaTask",
    "create": "islandora_workbench.tasks.create.CreateTask",
    "create_from_files": "islandora_workbench.tasks.create_from_files.CreateFromFilesTask",
    "create_redirects": "islandora_workbench.tasks.create_redirects.CreateRedirectsTask",
    "create_terms": "islandora_workbench.tasks.create_terms.CreateTermsTask",
    "delete": "islandora_workbench.tasks.delete.DeleteTask",
    "delete_media": "islandora_workbench.tasks.delete_media.DeleteMediaTask",
    "delete_media_by_node": "islandora_workbench.tasks.delete_media_by_node.DeleteMediaByNodeTask",
    "export_csv": "islandora_workbench.tasks.export_csv.ExportCsvTask",
    "get_csv_template": "islandora_workbench.tasks.get_csv_template.GetCsvTemplateTask",
    "get_data_from_view": "islandora_workbench.tasks.get_data_from_view.GetDataFromViewTask",
    "get_media_report_from_view": "islandora_workbench.tasks.get_media_report_from_view.GetMediaReportFromViewTask",
    "quick_delete_media": "islandora_workbench.tasks.quick_delete_media.QuickDeleteMediaTask",
    "quick_delete_node": "islandora_workbench.tasks.quick_delete_node.QuickDeleteNodeTask",
    "run_scripts": "islandora_workbench.tasks.run_scripts.RunScriptsTask",
    "update": "islandora_workbench.tasks.update.UpdateTask",
    "update_alt_text": "islandora_workbench.tasks.update_alt_text.UpdateAltTextTask",
    "update_media": "islandora_workbench.tasks.update_media.UpdateMediaTask",
    "update_media_by_node": "islandora_workbench.tasks.update_media_by_node.UpdateMediaByNodeTask",
    "update_terms": "islandora_workbench.tasks.update_terms.UpdateTermsTask",
}


def get_task(ctx: dict) -> Task:
    """Get the correct task class from the registry
    :param ctx: The context to use
    :return The task class
    """
    task_name = ctx["config"]["task"]
    try:
        task = task_registry[task_name]
        task_module = task.rsplit(".", 1)[0]
        # Dynamically import the module and get the task class
        task_impl = getattr(
            importlib.import_module(task_module), task.rsplit(".", 1)[1]
        )
        return task_impl(ctx)
    except KeyError as e:
        tasks = sorted(task_registry)
        ctx["log"].error(
            f'"task" in your configuration file ({task_name}) must be one of {", ".join(tasks)}.'
        )
        raise e

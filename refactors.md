# Islandora Workbench Refactoring

This document covers the effort to refactor the Islandora Workbench codebase to improve
clarity, maintainability and performance. The goal was to split up the many functions contained
in only 4 files into a more modular structure.

## Refactoring Goals

1. The goal was to move all actual code under the `islandora_workbench` namespace but keep the `workbench` command in the root of the module for backwards compatibility.
2. Split the code flow into tasks that can be followed, understood and tested more easily.
3. Pass a shared context object which can hold configuration, logging and other shared tools/state (i.e. node id map, csv reader, rollback writer, output csv writer)
4. Move from using a sqlite_manager that accepts SQL to using a specific NodeIdMap class with defined methods for adding, retrieving and checking for node ids.

## Flow of Control

The flow of control in the refactored Islandora Workbench is as follows:

1. The `workbench` command is executed from the command line. This is an alias to the `islandora_workbench.cli::main()` function, which is the entry point for workbench.
2. The `cli.py` file's `main()` function is executed, which parses the command line arguments and calls the startup function in `startup.py`.
3. The `startup.py` file creates a `WorkbenchConfig` object and then calls `initialize_context` from `context.py`.
4. The `initialize_context` function creates and returns a dictionary with the following keys: values.

   "config": the configuration dictionary

   "logger": the Reporter object

   "node_id_map": the NodeIdMap object

5. Back in `startup.py`, the appropriate task is instantiated.
6. If the task has a `is_use_csv` attribute set to `True`, a `CsvReader` is created and added to the context dictionary with the "csv" key.
7. The task's `check()` or `run()` method is called, depending on whether the `--check` flag was passed on the command line.
8. The base task class handles calling common checks and defaults for rows to be processed/checked. The implementing task class handles the specific checks and processing for that task.
9. Once all rows have been processed/checked, the base task class handles calling any secondary tasks, shutdown tasks and cleanup.


## File Map

- `islandora_workbench/cli.py` - This file contains the main entry point for the CLI and handles argument parsing and dispatching to the appropriate functions.
- `islandora_workbench/config.py` - This file contains the configuration handling code, it began with moving the `WorkbenchConfig.py` file from the root of the module.
- `islandora_workbench/context.py` - This file sets up the shared context of all tasks. Overrides the configuration file with any command line arguments and then sets up some of the other resources. Some tasks may add their own state objects to the context.
- `islandora_workbench/exceptions.py` - This file contains the custom exceptions used throughout the module.
- `islandora_workbench/export.py` - This file contains the code from `workbench_export.py`, which handles exporting data from Drupal to CSV.
- `islandora_workbench/external_scripts.py` - This file contains the code that calls external scripts, such as bootstrap or shutdown functions.
- `islandora_workbench/startup.py` - This file contains the startup code. It creates a configuration object, initializes the context, and then tries to instantiate and run either `check()` or `run()` on this task.
- `islandora_workbench/utils.py` - This file contains general utility functions, these should be the lowest level functions that are used.
- `islandora_workbench/checks/` - This directory contains the code that performs **general** checks on the input data and configuration. Additional task specific checks are in the relevant `tasks/` files.
- `islandora_workbench/checks/common.py` - This file contains the common checks that are used by all tasks.
- `islandora_workbench/checks/csv_checks.py` - This file contains the general checks that are specific to CSV input files.
- `islandora_workbench/checks/validation.py` - This file contains all of the validation functions used to validate the input data and configuration.
- `islandora_workbench/data_io` - This directory contains the code that handles reading and writing data to and from files.
- `islandora_workbench/data_io/csv/` - This directory contains the code that handles reading and writing CSV files.
- `islandora_workbench/data_io/csv/csv_cache.py` - This file contains various functions for the preprocessed CSV data, including name normalization and fingerprinting
- `islandora_workbench/data_io/csv/csv_process.py` - This file contains the code to generate the preprocessed CSV data file.
- `islandora_workbench/data_io/csv/csv_reader.py` - This file contains the CsvReader class, which is a thin wrapper with the field names, row count and a csv.DictReader.
- `islandora_workbench/data_io/contact_sheet.py` - This file contains the code to generate a contact sheet of the input data.
- `islandora_workbench/data_io/output_csv.py` - This file contains the OutputCsvWriter class, which is used to write output data and configuration.
- `islandora_workbench/data_io/rollback.py` - This file contains the RollbackMgr class, which is used to write rollback data to a CSV file.
- `islandora_workbench/drupal/` - This directory contains the code that interacts with the Drupal API.
- `islandora_workbench/drupal/__init__.py` - This file contains the FILE_FIELDS constant used to label expected file fields in an Islandora instance.
- `islandora_workbench/drupal/client.py` - This file contains generic client code for interacting with the Drupal API.
- `islandora_workbench/drupal/field_definitions.py` - This file contains the code for retrieving field definitions from the Drupal API.
- `islandora_workbench/drupal/fields.py` - This file contains the code for the different WorkbenchFields. Much of the workbench_fields.py file was moved here.
- `islandora_workbench/drupal/file.py` - This file contains code for performing file operations with the Drupal API.
- `islandora_workbench/drupal/media.py` - This file contains code for performing media operations with the Drupal API.
- `islandora_workbench/drupal/node.py` - This file contains code for performing node operations with the Drupal API.
- `islandora_workbench/drupal/taxonomy.py` - This file contains code for performing taxonomy operations with the Drupal API.
- `islandora_workbench/drupal/utils.py` - This file contains utility functions related to the Drupal API.
- `islandora_workbench/internal/__init__.py` - This file contains utilities for internal use of Workbench, such as `create_temp_dir()` and `check_integration_module_version()`.
- `islandora_workbench/internal/field_list_generators.py` - This file contains the code for generating lists of different types of fields that exist in a CSV file.
- `islandora_workbench/state/node_id_map.py` - This file contains the `NodeIdMap` class which is used to keep track of the mapping between CSV IDs and the Drupal Node IDs.
- `islandora_workbench/tasks/` - This directory contains the code that performs the actual tasks of the Workbench, such as creating nodes, uploading files, and setting relationships.
- `islandora_workbench/tasks/__init__.py` - This file contains the `get_task()` function which dynamically imports and returns the appropriate task class based on the task name.
- `islandora_workbench/tasks/base.py` - This file contains the base class for all task classes. All task classes inherit from this base class and need to implement the abstract methods defined in it. More information about this can be found in the [Tasks](#tasks) section below.
- `islandora_workbench/tasks/*.py` - The remaining files in this directory are the individual task classes that implement the specific functionality for each task. The are named after the "task" they perform to make it easier to find and understand the code related to a specific task.

## Tasks

The idea behind this refactor was to split up the code by task to avoid searching through a large file to find the checks or code related to a specific task. Each task has its own file, tasks that run for every task are separated into the `checks` directory, specifically in the `internal.py`, `common.py` and `csv_checks.py` files.

The base class (defined in `islandora_workbench/tasks/base.py`) defines the interface for all tasks. Each task class inherits from this base class and implements the abstract methods defined in it. 

### Required Variables and Methods

An implementing task class must implement the following variables and methods:
- `required_fields`: this is a tuple of CSV field names that are required for the task to run if the task's `is_use_csv` attribute is `True`. If any of these fields are missing from the input CSV a `WorkbenchValidationException` will be raised and processing will stop.
- `required_config_keys`: this is a tuple of configuration keys that are required for the task to run. If any of these keys are missing from the configuration a `WorkbenchValidationException` will be raised and processing will stop.
- `general_checks(self):` - this method is called once during a `--check` run and is used to perform general checks that are not specific to any row of the input CSV. If any of these checks fail a `WorkbenchValidationException` will be raised and processing will stop.
- `row_checks(self, row: Union[dict, str], row_number: int):` - this method is called once for each row of the input CSV (returning a `dict`) or each filename in a directory of files (returning a `str`). It is used to perform checks that are specific to each row of the input CSV or each file in the directory. If any of these checks fail a `WorkbenchValidationException` will be raised and processing will stop.
- `general_process(self):` - this method is called once during a workbench run and is used to perform general processing or setup that is required before processing individual rows. It is also used when a process is handed off to another process, for example, an `export_csv` task hands off the actual exporting to the `CSVExporter` class.
- `row_process(self, row: Union[dict, str], row_number: int):` - this method is called once for each row of the input CSV (returning a `dict`) or each filename in a directory of files (returning a `str`). It is used to perform processing that is specific to each row of the input CSV or each file in the directory.

### Other Methods
These are optional methods that either have a default implementation or are built in anticipation of future functionality. They can be overridden by the implementing task class if needed.
- `finish_checks(self):` - this method is called once after all rows have been processed during a `--check` run. It is used to perform any final checks or to report on any checks that have been tracking during the row processing.
- `finish_process(self): ` -  this method is called once after all rows have been processed during a workbench run. It is used to perform any final processing or to report on any processing that has been tracking during the row processing. **\*\* This process has a default implementation, so if you override it you must call `super().finish_process()` at the end of your implementation to ensure that the secondary tasks, shutdown tasks and cleanup is completed.**
- `rows(self):` - this method returns a generator that yields individual rows that will be processed by the `row_checks()` and `row_process()` methods. The default implementation returns a generator that yields each row of the input CSV as a `dict`. Except in the `create_from_files` task, which overrides this method to yield a filename string for each file in the input directory. This only current restriction is that the `row_checks()` and `row_process()` methods only accept either a `dict` or a `str` as their first argument.
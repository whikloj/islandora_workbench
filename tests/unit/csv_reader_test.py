import os
import tempfile

import pytest

from islandora_workbench.data_io.csv.csv_reader import CsvReader
from islandora_workbench.exceptions import WorkbenchCsvReaderException
from tests.workbench_test_class import (
    TestReporter,
    cleanup_paths,
    generate_minimal_config,
)


class TestCSVReader:

    @pytest.fixture(autouse=True)
    def setup_method(self):
        self.tests_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def test_read_csv(self):
        # Test reading a CSV file
        csv_path = os.path.join(self.tests_dir, "assets", "create_test", "metadata.csv")
        configuration = generate_minimal_config({"input_csv": csv_path})
        context = {
            "config": configuration,
            "log": TestReporter(),
        }

        csv_reader = CsvReader.open(context, parent_field=None)
        assert isinstance(csv_reader, CsvReader)
        assert csv_reader.row_count == 2
        assert csv_reader.field_names == [
            "file",
            "title",
            "id",
            "field_model",
            "field_description",
        ]
        for row in csv_reader.rows():
            assert isinstance(row, dict)
            assert "file" in row
            assert "title" in row
            assert "id" in row
            assert "field_model" in row
            assert "field_description" in row

    def test_read_csv_with_ignored_columns(self):
        # Test reading a CSV file with ignored columns
        csv_path = os.path.join(self.tests_dir, "assets", "create_test", "metadata.csv")
        configuration = generate_minimal_config(
            {"input_csv": csv_path, "ignore_csv_columns": ["field_description"]}
        )
        context = {
            "config": configuration,
            "log": TestReporter(),
        }

        csv_reader = CsvReader.open(context, parent_field=None)
        assert isinstance(csv_reader, CsvReader)
        assert csv_reader.row_count == 2
        assert csv_reader.field_names == ["file", "title", "id", "field_model"]
        for row in csv_reader.rows():
            assert isinstance(row, dict)
            assert "file" in row
            assert "title" in row
            assert "id" in row
            assert "field_model" in row
            assert "field_description" not in row

    def test_read_csv_with_start_rows(self):
        # Test reading a CSV file with a start row
        csv_path = os.path.join(self.tests_dir, "assets", "create_test", "metadata.csv")
        configuration = generate_minimal_config(
            {"input_csv": csv_path, "csv_start_row": "2"}
        )
        context = {
            "config": configuration,
            "log": TestReporter(),
        }

        csv_reader = CsvReader.open(context, parent_field=None)
        assert isinstance(csv_reader, CsvReader)
        assert csv_reader.row_count == 1
        assert csv_reader.field_names == [
            "file",
            "title",
            "id",
            "field_model",
            "field_description",
        ]
        for row in csv_reader.rows():
            assert isinstance(row, dict)
            assert "file" in row
            assert "title" in row
            assert "id" in row
            assert "field_model" in row
            assert "field_description" in row

    def test_read_empty_csv(self):
        # Test reading an empty CSV file
        with tempfile.NamedTemporaryFile(mode="w", delete=False) as temp_csv:
            temp_csv.write("ID,title,field_model,field_type\n")
            temp_csv.write("\n")
            temp_csv_path = temp_csv.name

        configuration = generate_minimal_config(
            {
                "input_csv": temp_csv_path,
                "input_dir": os.path.dirname(temp_csv_path),
            }
        )

        context = {
            "config": configuration,
            "log": TestReporter(),
        }

        try:
            csv_reader = CsvReader.open(context, parent_field=None)
            assert isinstance(csv_reader, CsvReader)
            assert csv_reader.row_count == 0
            assert csv_reader.field_names == [
                "ID",
                "title",
                "field_model",
                "field_type",
            ]
        finally:
            cleanup_paths(temp_csv_path)

    def test_read_invalid_csv(self):
        # Test reading an invalid CSV file
        invalid_csv_path = os.path.join(
            self.tests_dir,
            "assets",
            "create_from_files_test",
            "files",
            "Bathing_at_English_Bay_Vancouver_B_C.png",
        )

        configuration = generate_minimal_config(
            {
                "input_csv": invalid_csv_path,
            }
        )

        context = {
            "config": configuration,
            "log": TestReporter(),
        }

        with pytest.raises(WorkbenchCsvReaderException):
            csv_reader = CsvReader.open(context, parent_field=None)

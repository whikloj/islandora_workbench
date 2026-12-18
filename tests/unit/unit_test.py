"""unittest tests that do not require a live Drupal."""

import argparse
import os
import re
from datetime import timedelta
from unittest import mock

import pytest
import requests
from ruamel.yaml import YAML
import collections
import tempfile
import unittest

from islandora_workbench.checks import validation
from islandora_workbench.data_io.csv import csv_process, csv_cache
from islandora_workbench.drupal import utils, node, file, client
from islandora_workbench.drupal.utils import get_preprocessed_file_path
from islandora_workbench.config import WorkbenchConfig
from islandora_workbench.exceptions import WorkbenchException
from islandora_workbench.internal import ResponseTimeTracker
from islandora_workbench.utils import compare_strings, split_geolocation_string, split_link_string, \
    split_authority_link_string, split_typed_relation_string, split_media_track_string, convert_semver_to_number, \
    value_is_numeric, get_page_title_from_template, check_file_exists, deduplicate_field_values, \
    get_mimetype_from_extension, file_is_utf8, paged_content_ignore_file, get_file_hash_from_local
from tests.workbench_test_class import TestReporter



class TestCompareStings:

    def test_strings_match(self):
        res = compare_strings("foo", "foo  ")
        assert res is True
        res = compare_strings("foo", "Foo")
        assert res is True
        res = compare_strings("foo", "Foo#~^.")
        assert res is True
        res = compare_strings("foo bar baz", "foo   bar baz")
        assert res is True
        res = compare_strings(
            "Lastname,Firstname", "Lastname, Firstname"
        )
        assert res is True
        res = compare_strings(
            "لدولي العاشر ليونيكود--", "لدولي, العاشر []ليونيكود"
        )
        assert res is True

    def test_strings_do_not_match(self):
        res = compare_strings("foo", "foot")
        assert res is False


class TestSplitGeolocationString:

    def test_split_geolocation_string_single(self):
        config = {"subdelimiter": "|"}
        res = split_geolocation_string(config, "49.16667, -123.93333")
        assert res[0] == {"lat": "49.16667", "lng": "-123.93333"}

    def test_split_geolocation_string_multiple(self):
        config = {"subdelimiter": "|"}
        res = split_geolocation_string(
            config, "30.16667, -120.93333|50.1,-120.5"
        )
        assert res[0] == {"lat": "30.16667", "lng": "-120.93333"}
        assert res[1] == {"lat": "50.1", "lng": "-120.5"}

    def test_split_geolocation_string_multiple_at_sign(self):
        config = {"subdelimiter": "@"}
        res = split_geolocation_string(
            config, "49.16667, -123.93333@50.1,-120.5"
        )
        assert res[0] == {"lat": "49.16667", "lng": "-123.93333"}
        assert res[1] == {"lat": "50.1", "lng": "-120.5"}

    def test_split_geolocation_string_with_leading_slash(self):
        config = {"subdelimiter": "@"}
        res = split_geolocation_string(
            config, r"\+49.16667, -123.93333@\+50.1,-120.5"
        )
        assert res[0] == {"lat": "+49.16667", "lng": "-123.93333"}
        assert res[1] == {"lat": "+50.1", "lng": "-120.5"}

    def test_split_geolocation_string_empty(self):
        config = {"subdelimiter": "|"}
        res = split_geolocation_string(config, " ")
        assert res == []


class TestSplitLinkString:

    def test_split_link_string_single(self):
        config = {"subdelimiter": "|"}
        res = split_link_string(
            config, "http://www.foo.bar%%Foobar website"
        )
        assert res[0] == {"uri": "http://www.foo.bar", "title": "Foobar website"}

    def test_split_geolocation_string_multiple(self):
        config = {"subdelimiter": "|"}
        res = split_link_string(
            config,
            "http://foobar.net%%Foobardotnet website|http://baz.com%%Baz website",
        )
        assert res[0] == {"uri": "http://foobar.net", "title": "Foobardotnet website"}
        assert res[1] == {"uri": "http://baz.com", "title": "Baz website"}

    def test_split_link_string_no_title_single(self):
        config = {"subdelimiter": "|"}
        res = split_link_string(config, "http://www.foo.bar")
        assert res[0] == {"uri": "http://www.foo.bar", "title": "http://www.foo.bar"}

    def test_split_geolocation_string_no_title_multiple(self):
        config = {"subdelimiter": "|"}
        res = split_link_string(
            config, "http://foobar.net|http://baz.com%%Baz website"
        )
        assert res[0] == {"uri": "http://foobar.net", "title": "http://foobar.net"}
        assert res[1] == {"uri": "http://baz.com", "title": "Baz website"}


class TestSplitAuthorityLinkString:

    def test_split_link_string_single(self):
        config = {"subdelimiter": "|"}
        res = split_authority_link_string(
            config, "foo%%http://www.foo.bar%%Foobar website"
        )
        assert res[0] == {"source": "foo", "uri": "http://www.foo.bar", "title": "Foobar website"}

    def test_split_geolocation_string_multiple(self):
        config = {"subdelimiter": "|"}
        res = split_authority_link_string(
            config,
            "bar%%http://foobar.net%%Foobardotnet website|xxx%%http://baz.com%%Baz website",
        )
        assert res[0] == {
                "source": "bar",
                "uri": "http://foobar.net",
                "title": "Foobardotnet website",
            }
        assert res[1] == {"source": "xxx", "uri": "http://baz.com", "title": "Baz website"}

    def test_split_link_string_no_title_single(self):
        config = {"subdelimiter": "|"}
        res = split_authority_link_string(
            config, "foo%%http://www.foo.bar"
        )
        assert res[0] == {"source": "foo", "uri": "http://www.foo.bar", "title": ""}

    def test_split_geolocation_string_no_title_multiple(self):
        config = {"subdelimiter": "|"}
        res = split_authority_link_string(
            config, "zzz%%http://foobar.net|rrr%%http://baz.com%%Baz website"
        )
        assert res[0] == {"source": "zzz", "uri": "http://foobar.net", "title": ""}
        assert res[1] == {"source": "rrr", "uri": "http://baz.com", "title": "Baz website"}


class TestSplitTypedRelationString(unittest.TestCase):

    def test_split_typed_relation_string_single(self):
        config = {"subdelimiter": "|"}
        res = split_typed_relation_string(
            config, "relators:pht:5", "foo"
        )
        assert res[0] == {"target_id": int(5), "rel_type": "relators:pht", "target_type": "foo"}

    def test_split_typed_relation_alpha_numeric_string_single(self):
        config = {"subdelimiter": "|"}
        res = split_typed_relation_string(
            config, "aat:300024987:5", "foo"
        )
        assert res[0] == {"target_id": int(5), "rel_type": "aat:300024987", "target_type": "foo"}

    def test_split_typed_relation_uri_single(self):
        config = {"subdelimiter": "|"}
        res = split_typed_relation_string(
            config, "relators:art:https://foo.bar/baz", "foo"
        )
        assert res[0] == {
                "target_id": "https://foo.bar/baz",
                "rel_type": "relators:art",
                "target_type": "foo",
            }

    def test_split_typed_relation_uri_multiple(self):
        config = {"subdelimiter": "|"}
        res = split_typed_relation_string(
            config,
            "relators:pht:https://example.com/example1|relators:con:https://example5.com/example6",
            "bar",
        )
        assert res[0] == {
                "target_id": "https://example.com/example1",
                "rel_type": "relators:pht",
                "target_type": "bar",
            }

        assert res[1] == {
            "target_id": "https://example5.com/example6",
            "rel_type": "relators:con",
            "target_type": "bar",
        }

    def test_split_typed_relation_string_single_with_delimter_in_value(self):
        config = {"subdelimiter": "|"}
        res = split_typed_relation_string(
            config, "relators:pbl:London: Bar Press", "foopub"
        )
        assert res[0] == {
            "target_id": "London: Bar Press",
            "rel_type": "relators:pbl",
            "target_type": "foopub",
            }

    def test_split_typed_relation_string_multiple(self):
        config = {"subdelimiter": "|"}
        res = split_typed_relation_string(
            config, "relators:pht:5|relators:con:10", "bar"
        )
        assert res[0] == {"target_id": int(5), "rel_type": "relators:pht", "target_type": "bar"}
        assert res[1] == {"target_id": int(10), "rel_type": "relators:con", "target_type": "bar"}

    def test_split_typed_relation_string_multiple_at_sign(self):
        config = {"subdelimiter": "@"}
        res = split_typed_relation_string(
            config, "relators:pht:5@relators:con:10", "baz"
        )
        assert res[0] == {"target_id": int(5), "rel_type": "relators:pht", "target_type": "baz"}
        assert res[1] == {"target_id": int(10), "rel_type": "relators:con", "target_type": "baz"}


class TestMediaTrackString:

    def test_split_media_track_string_single(self):
        config = {"subdelimiter": "|"}
        res = split_media_track_string(
            config, "Transcript:subtitles:en:/path/to/file"
        )
        assert res[0] == {
            "label": "Transcript",
            "kind": "subtitles",
            "srclang": "en",
                "file_path": "/path/to/file",
            }

    def test_split_media_track_string_single_windows(self):
        config = {"subdelimiter": "|"}
        res = split_media_track_string(
            config, "Foo:subtitles:en:c:/path/to/file"
        )
        assert res[0] == {
                "label": "Foo",
                "kind": "subtitles",
                "srclang": "en",
                "file_path": "c:/path/to/file",
            }

    def test_split_media_track_multiple(self):
        config = {"subdelimiter": "|"}
        res = split_media_track_string(
            config,
            "Bar:subtitles:en:c:/path/to/file.vtt|Baz:subtitles:fr:/path/to/file2.vtt",
        )
        assert res[0] == {
                "label": "Bar",
                "kind": "subtitles",
                "srclang": "en",
                "file_path": "c:/path/to/file.vtt",
            }
        assert res[1] == {
                "label": "Baz",
                "kind": "subtitles",
                "srclang": "fr",
                "file_path": "/path/to/file2.vtt",
            }


class TestValidateMediaTrackString:

    def test_validate_media_track_values(self):
        res = validation.validate_media_track_value(
            "Transcript:subtitles:en:c:/path/to/file.vtt"
        )
        assert res is True

        res = validation.validate_media_track_value(
            "Transcript:captions:de:c:/path/to/file.vtt"
        )
        assert res is True

        res = validation.validate_media_track_value(
            "Transcript:subtitles:fr:c:/path/to/file.VTT"
        )
        assert res is True

        res = validation.validate_media_track_value(
            "Transcript:subtitles:ff:c:/path/to/file.VTT"
        )
        assert res is False

        res = validation.validate_media_track_value(
            "Transcript:subtitles:en:c:/path/to/file.ccc"
        )
        assert res is False

        res = validation.validate_media_track_value(
            ":subtitles:en:c:/path/to/file.VTT"
        )
        assert res is False

        res = validation.validate_media_track_value(
            "Transcript:subtitle:en:c:/path/to/file.vtt"
        )
        assert res is False


class TestValidateLanguageCode:

    def test_validate_code_in_list(self):
        res = utils.validate_language_code("es")
        assert res is True

    def test_validate_code_not_in_list(self):
        res = utils.validate_language_code("foo")
        assert res is False


class TestValidateLatlongValue:

    def test_validate_good_latlong_values(self):
        values = [
            "+90.0, -127.554334",
            "90.0, -127.554334",
            "-90,-180",
            "+50.25,-117.8",
            "+48.43333,-123.36667",
        ]
        for value in values:
            res = validation.validate_latlong_value(value)
            assert res is True

    def test_validate_bad_latlong_values(self):
        values = ["+90.1 -100.111", "045, 180", "+5025,-117.8", "-123.36667"]
        for value in values:
            res = validation.validate_latlong_value(value)
            assert res is False


class TestValidateLinkValue:

    def test_validate_good_link_values(self):
        values = ["http://foo.com", "https://foo1.com%%Foo Hardware"]
        for value in values:
            res = validation.validate_link_value(value)
            assert res is True

    def test_validate_bad_link_values(self):
        values = [
            "foo.com",
            "http:/foo.com",
            "file://server/folder/data.xml",
            "mailto:someone@example.com",
        ]
        for value in values:
            res = validation.validate_link_value(value)
            assert res is False


class TestValidateAuthorityLinkValue:

    def test_validate_good_authority_link_values(self):
        values = [
            "viaf%%http://viaf.org/viaf/10646807%%VIAF Record",
            "cash%%http://cash.org%%foo",
        ]
        for value in values:
            res = validation.validate_authority_link_value(value, ["cash", "viaf"])
            assert res is True

    def test_validate_bad_authority_link_values(self):
        values = ["viaf%%htt://viaf.org/viaf/10646807%%VIAF Record"]
        for value in values:
            res = validation.validate_authority_link_value(value, ["cash", "viaf"])
            assert res is False

        values = ["xcash%%http://cash.org%%foo"]
        for value in values:
            res = validation.validate_authority_link_value(value, ["cash", "viaf"])
            assert res is False


class TestValidateNodeCreatedDateValue:

    def test_validate_good_date_string_values(self):
        values = ["2020-11-15T23:49:22+00:00"]
        for value in values:
            res = validation.validate_node_created_date_string(value)
            assert res is True

    def test_validate_bad_date_string_values(self):
        values = ["2020-11-15:23:49:22+00:00", "2020-11-15T:23:49:22", "2020-11-15"]
        for value in values:
            res = validation.validate_node_created_date_string(value)
            assert res is False


class TestValidEdtfDate:

    def test_validate_good_edtf_values(self):
        good_values = [
            "190X",
            "1900-XX",
            "1900",
            "2020-10",
            "2021-10-12",
            "2001-21",
            "2001-22",
            "2001-23",
            "2001-24",
            "2001-31",
            "193X/196X",
            "195X-01~",
            "198X?",
            "19XX?",
            "2XXX?",
            "198X~",
            "19XX~",
            "2XXX~",
            "198X%",
            "19XX%",
            "2XXX%",
            "XXXX?",
            "XXXX~",
            "XXXX%",
        ]
        for good_value in good_values:
            res = validation.validate_edtf_date(good_value)
            assert res is True

    def test_validate_bad_edtf_values(self):
        bad_values = [
            "1900-05-45",
            "1900-13-01",
            "1900-02-31",
            "1900-00-31",
            "1900-00",
            "19000",
            "7/5/51",
            "19X?",
            "2XX%",
        ]
        for bad_value in bad_values:
            res = validation.validate_edtf_date(bad_value)
            assert res is False


class TestSetMediaType:

    @pytest.fixture(autouse=True)
    def setup(self):
        yaml = YAML()
        dir_path = os.path.dirname(os.path.realpath(__file__))

        # Media types are mapped from extensions.
        types_config_file_path = os.path.join(
            dir_path, "../assets", "set_media_type_test", "multi_types_config.yml"
        )
        with open(types_config_file_path, "r") as f:
            multi_types_config_file_contents = f.read()
        self.multi_types_config_yaml = yaml.load(multi_types_config_file_contents)

        # Media type is set for all media.
        type_config_file_path = os.path.join(
            dir_path, "../assets", "set_media_type_test", "single_type_config.yml"
        )
        with open(type_config_file_path, "r") as f:
            single_type_config_file_contents = f.read()
        self.single_type_config_yaml = yaml.load(single_type_config_file_contents)
        self.ctx = {
            "log": TestReporter(),
            "config": {}
        }


    def test_multi_types_set_media_type(self):
        fake_csv_record = dict()
        fake_csv_record["file"] = "/tmp/foo.txt"
        self.ctx["config"] = self.multi_types_config_yaml
        res = utils.set_media_type(
            self.ctx, "/tmp/foo.txt", "file", fake_csv_record
        )
        assert res == "sometextmedia"

        fake_csv_record = dict()
        fake_csv_record["file"] = "/tmp/foo.tif"
        res = utils.set_media_type(
            self.ctx, "/tmp/foo.tif", "file", fake_csv_record
        )
        assert res == "file"

        fake_csv_record = dict()
        fake_csv_record["file"] = "/tmp/foo.tif"
        res = utils.set_media_type(
            self.ctx, "/tmp/foocaps.TIF", "file", fake_csv_record
        )
        assert res == "file"

        fake_csv_record = dict()
        fake_csv_record["file"] = "/tmp/foo.mp4"
        res = utils.set_media_type(
            self.ctx, "/tmp/foo.mp4", "file", fake_csv_record
        )
        assert res == "video"

        fake_csv_record = dict()
        fake_csv_record["file"] = "/tmp/foo.mp4"
        res = utils.set_media_type(
            self.ctx, "/tmp/foocaps.MP4", "file", fake_csv_record
        )
        assert res == "video"

        fake_csv_record = dict()
        fake_csv_record["file"] = "/tmp/foo.png"
        res = utils.set_media_type(
            self.ctx, "/tmp/foo.png", "file", fake_csv_record
        )
        assert res == "image"

        fake_csv_record = dict()
        fake_csv_record["file"] = "/tmp/foo.pptx"
        res = utils.set_media_type(
            self.ctx, "/tmp/foo.pptx", "file", fake_csv_record
        )
        assert res == "document"

        fake_csv_record = dict()
        fake_csv_record["file"] = "/tmp/foo.pptx"
        res = utils.set_media_type(
            self.ctx, "/tmp/foo.Pptx", "file", fake_csv_record
        )
        assert res == "document"

        fake_csv_record = dict()
        fake_csv_record["file"] = "/tmp/foo.xxx"
        res = utils.set_media_type(
            self.ctx, "/tmp/foo.xxx", "file", fake_csv_record
        )
        assert res == "file"

        fake_csv_record = dict()
        fake_csv_record["file"] = "/tmp/foo.wp"
        res = utils.set_media_type(
            self.ctx, "/tmp/foo.wp", "file", fake_csv_record
        )
        assert res == "document"

        fake_csv_record = dict()
        fake_csv_record["file"] = "/tmp/foo.ogg"
        res = utils.set_media_type(
            self.ctx, "/tmp/foo.ogg", "file", fake_csv_record
        )
        assert res == "video"

        fake_csv_record = dict()
        fake_csv_record["file"] = "/tmp/xxx.foo"
        res = utils.set_media_type(
            self.ctx, "/tmp/xxx.foo", "file", fake_csv_record
        )
        assert res == "foomedia"

        fake_csv_record = dict()
        fake_csv_record["file"] = "https://youtu.be/xxxx"
        res = utils.set_media_type(
            self.ctx,
            "https://youtu.be/xxxx",
            "file",
            fake_csv_record,
        )
        assert res == "remote_video"

        fake_csv_record = dict()
        fake_csv_record["file"] = "https://vimeo.com/xxxx"
        res = utils.set_media_type(
            self.ctx,
            "https://vimeo.com/xxxx",
            "file",
            fake_csv_record,
        )
        assert res == "remote_video"

    def test_single_type_set_media_type(self):
        fake_csv_record = dict()
        fake_csv_record["file"] = "/tmp/foo.xxx"
        self.ctx["config"] = self.single_type_config_yaml
        res = utils.set_media_type(
            self.ctx, "/tmp/foo.xxx", "file", fake_csv_record
        )
        assert res == "barmediatype"

class TestGetCsvFromExcel:
    """Note: this tests the extraction of CSV data from Excel only,
    not using an Excel file as an input CSV file. That is tested
    in TestCommentedCsvs in islandora_test.py.
    """

    @pytest.fixture
    def setup(self):
        self.ctx = {
            "config": {
                "input_dir": "tests/assets/excel_test",
                "temp_dir": "tests/assets/excel_test",
                "input_csv": "test_excel_file.xlsx",
                "excel_worksheet": "Sheet1",
                "excel_csv_filename": "excel_csv.csv",
                "id_field": "id",
            },
            "log": TestReporter()
        }

        self.csv_file_path = os.path.join(
            self.ctx["config"]["input_dir"], self.ctx["config"]["excel_csv_filename"]
        )

        yield {}

        os.remove(self.csv_file_path)


    def test_get_csv_from_excel(self, setup):
        csv_cache.get_csv_from_excel(self.ctx["config"])
        csv_data_fh = open(self.csv_file_path, "r")
        csv_data = csv_data_fh.readlines()
        csv_data_fh.close()

        assert len(csv_data) == 5

        fourth_row = csv_data[4]
        fourth_row_parts = fourth_row.split(",")
        assert fourth_row_parts[1] == "Title 4"


class TestDrupalCoreVersionNumbers:
    def test_version_numbers(self):
        minimum_core_version = tuple([8, 6])
        lower_versions = ["8.3.0", "8.5.0-alpha1", "8.5.0", "8.5.6"]
        for version in lower_versions:
            version_number = convert_semver_to_number(version)
            res = version_number < minimum_core_version
            assert res is True

        version_number = convert_semver_to_number("8.6")
        assert version_number == minimum_core_version

        higher_versions = [
            "8.6.1",
            "8.6.4",
            "8.9.14",
            "8.10.0-dev",
            "9.0",
            "9.1",
            "9.0.0-dev",
            "9.1.0-rc3",
            "9.0.2",
        ]
        for version in higher_versions:
            version_number = convert_semver_to_number(version)
            res = version_number >= minimum_core_version
            assert res is True


class TestIntegrationModuleVersionNumbers:
    def test_version_numbers(self):
        minimum_version = tuple([1, 0])
        lower_versions = ["0.9", "0.8", "0.8.0-dev"]
        for version in lower_versions:
            version_number = convert_semver_to_number(version)
            res = version_number < minimum_version
            assert res is True

        higher_versions = ["1.0.0", "1.0.1", "1.2", "1.0.1-dev", "10.0"]
        for version in higher_versions:
            version_number = convert_semver_to_number(version)
            res = version_number >= minimum_version
            assert res is True

        minimum_version = tuple([1, 2])
        lower_versions = ["0.9", "0.8", "0.8.0-dev", "1.0.0", "1.0.1", "1.1", "1.1.9"]
        for version in lower_versions:
            version_number = convert_semver_to_number(version)
            res = version_number < minimum_version
            assert res is True

        higher_versions = ["1.2.1", "1.3.0", "10.0"]
        for version in higher_versions:
            version_number = convert_semver_to_number(version)
            res = version_number >= minimum_version
            assert res is True


class TestDedupedFilePaths:
    def test_deduped_file_paths(self):
        paths = [
            ["/home/foo/bar.txt", "/home/foo/bar_1.txt"],
            ["/home/foo/bar_1.txt", "/home/foo/bar_2.txt"],
            ["/tmp/dir/dog_05.zip", "/tmp/dir/dog_6.zip"],
        ]
        for path_pair in paths:
            deduped_path = utils.get_deduped_file_path(path_pair[0])
            assert deduped_path == path_pair[1]


class TestValueIsNumeric:
    def test_value_is_numeric(self):
        values = ["200", "0", 999]
        for value in values:
            res = value_is_numeric(value)
            assert res is True

        values = ["200.23", "0.5", 999.999]
        for value in values:
            res = value_is_numeric(value)
            assert res is True

    def test_value_is_not_numeric(self):
        values = ["n200", False, "999-1000"]
        for value in values:
            res = value_is_numeric(value)
            assert res is False


class TestCleanCsvValues:
    def test_clean_csv_values(self):
        config = {"subdelimiter": "|", "clean_csv_values_skip": []}

        csv_record = collections.OrderedDict()
        csv_record["one"] = " blsidlw  "
        csv_record["two"] = 'hheo "s7s9w9"'
        csv_record["three"] = "b‘bbbbb’"
        csv_record["four"] = "لدولي, العاشر []ليونيكود "
        newline = "\n"
        csv_record["five"] = f"{newline}new lines{newline}"
        csv_record["six"] = "a  b c    d  e"

        clean_csv_record = collections.OrderedDict()
        clean_csv_record["one"] = "blsidlw"
        clean_csv_record["two"] = 'hheo "s7s9w9"'
        clean_csv_record["three"] = "b'bbbbb'"
        clean_csv_record["four"] = "لدولي, العاشر []ليونيكود"
        clean_csv_record["five"] = "new lines"
        clean_csv_record["six"] = "a b c d e"

        csv_record = csv_process.clean_csv_values(config, csv_record)
        assert clean_csv_record == csv_record

    def test_clean_csv_values_skip_smart_quotes(self):
        config = {"subdelimiter": "|", "clean_csv_values_skip": ["smart_quotes"]}

        csv_record = collections.OrderedDict()
        csv_record["smq1"] = "b‘bbxbbb’"

        clean_csv_record = collections.OrderedDict()
        clean_csv_record["smq1"] = "b‘bbxbbb’"

        csv_record = csv_process.clean_csv_values(config, csv_record)
        assert clean_csv_record == csv_record

    def test_clean_csv_values_skip_spaces(self):
        config = {
            "subdelimiter": "|",
            "clean_csv_values_skip": ["inside_spaces", "outside_spaces"],
        }

        csv_record = collections.OrderedDict()
        csv_record["one"] = " blsidlw  "
        csv_record["two"] = 'hheo "s7s9w9"'
        csv_record["three"] = "b‘bbbbb’"
        csv_record["four"] = "لدولي, العاشر []ليونيكود "
        newline = "\n"
        csv_record["five"] = f"{newline}new lines{newline}"
        csv_record["six"] = "a  b c    d  e"

        clean_csv_record = collections.OrderedDict()
        clean_csv_record["one"] = " blsidlw  "
        clean_csv_record["two"] = 'hheo "s7s9w9"'
        clean_csv_record["three"] = "b'bbbbb'"
        clean_csv_record["four"] = "لدولي, العاشر []ليونيكود "
        clean_csv_record["five"] = f"{newline}new lines{newline}"
        clean_csv_record["six"] = "a  b c    d  e"

        csv_record = csv_process.clean_csv_values(config, csv_record)
        assert clean_csv_record == csv_record

    def test_clean_csv_values_subdelimiters(self):
        # Most common case, using the default subdelimiter.
        config = {"subdelimiter": "|", "clean_csv_values_skip": []}

        csv_record = collections.OrderedDict()
        csv_record["one"] = " |blsidlw  "
        csv_record["two"] = "something|"
        csv_record["three"] = "something||"

        clean_csv_record = collections.OrderedDict()
        clean_csv_record["one"] = "blsidlw"
        clean_csv_record["two"] = "something"
        clean_csv_record["three"] = "something"

        csv_record = csv_process.clean_csv_values(config, csv_record)
        assert clean_csv_record == csv_record

        # Non-| dubdelimiter.
        config = {"subdelimiter": "%%", "clean_csv_values_skip": []}

        csv_record = collections.OrderedDict()
        csv_record["one"] = " %%blsidlw  "
        csv_record["two"] = "something%%"

        clean_csv_record = collections.OrderedDict()
        clean_csv_record["one"] = "blsidlw"
        clean_csv_record["two"] = "something"

        csv_record = csv_process.clean_csv_values(config, csv_record)
        assert clean_csv_record == csv_record

        # Skipping the outside whitespace and subdelimiter.
        config = {
            "subdelimiter": "|",
            "clean_csv_values_skip": ["outside_spaces", "outside_subdelimiters"],
        }

        csv_record = collections.OrderedDict()
        csv_record["one"] = " |blsidlw"
        csv_record["two"] = "something|"
        csv_record["three"] = "something||"

        clean_csv_record = collections.OrderedDict()
        clean_csv_record["one"] = " |blsidlw"
        clean_csv_record["two"] = "something|"
        clean_csv_record["three"] = "something||"

        csv_record = csv_process.clean_csv_values(config, csv_record)
        assert clean_csv_record == csv_record


class TestValidateWeightValue:

    def test_validate_weight_values(self):
        res = validation.validate_weight_value("002")
        assert res is True

        res = validation.validate_weight_value("100")
        assert res is True

        res = validation.validate_media_track_value("004a")
        assert res is False

        res = validation.validate_media_track_value("-500")
        assert res is False

        res = validation.validate_media_track_value("_200")
        assert res is False

        res = validation.validate_media_track_value("page1")
        assert res is False


class TestGetPageTitleFromTemplate:
    def test_get_page_title_from_template(self):
        fixtures = [
            {
                "config": {"page_title_template": "$parent_title, page $weight"},
                "parent_title": "Test parent title",
                "weight": 2,
                "control": "Test parent title, page 2",
            },
            {
                "config": {"page_title_template": "$parent_title, part $weight"},
                "parent_title": "Test parent title",
                "weight": 10,
                "control": "Test parent title, part 10",
            },
            {
                "config": {"page_title_template": "section $weight"},
                "parent_title": "Foo",
                "weight": 9,
                "control": "section 9",
            },
        ]

        for fixture in fixtures:
            page_title = get_page_title_from_template(
                fixture["config"], fixture["parent_title"], fixture["weight"]
            )
            assert fixture["control"] == page_title


class TestApplyCsvValueTemplates:
    def test_fixed_string_templates(self):
        """Tests $csv_value and $filenamne templates. Dynamically generated template strings
        have their own test functions, below.
        """
        fixtures = [
            {
                "config": {
                    "subdelimiter": "|",
                    "csv_value_templates": [{"field_foo_1": "$csv_value, bar"}],
                    "allow_csv_value_templates_if_field_empty": [],
                    "csv_value_templates_rand_length": 5,
                },
                "row": {"title": "Title 1", "field_foo_1": "I am foo", "file": ""},
                "control": {
                    "title": "Title 1",
                    "field_foo_1": "I am foo, bar",
                    "file": "",
                },
            },
            {
                "config": {
                    "subdelimiter": "|",
                    "csv_value_templates": [{"field_foo_2": "pre-$csv_value-post"}],
                    "allow_csv_value_templates_if_field_empty": [],
                    "csv_value_templates_rand_length": 5,
                },
                "row": {
                    "title": "Title 1",
                    "field_foo_2": "I am foo",
                    "file": "foo.jpg",
                },
                "control": {
                    "title": "Title 1",
                    "field_foo_2": "pre-I am foo-post",
                    "file": "foo.jpg",
                },
            },
            {
                "config": {
                    "subdelimiter": "|",
                    "csv_value_templates": [{"field_foo_2": "pre-$file-post"}],
                    "allow_csv_value_templates_if_field_empty": [],
                    "csv_value_templates_rand_length": 5,
                },
                "row": {
                    "title": "Title 1",
                    "field_foo_2": "I am foo",
                    "file": "bar.tif",
                },
                "control": {
                    "title": "Title 1",
                    "field_foo_2": "pre-bar.tif-post",
                    "file": "bar.tif",
                },
            },
            {
                "config": {
                    "subdelimiter": "|",
                    "csv_value_templates": [{"field_foo_2": "$csv_value-$file"}],
                    "allow_csv_value_templates_if_field_empty": [],
                    "csv_value_templates_rand_length": 5,
                },
                "row": {
                    "title": "Title 1",
                    "field_foo_2": "I am a value",
                    "file": "a good movie.mov",
                },
                "control": {
                    "title": "Title 1",
                    "field_foo_2": "I am a value-a good movie.mov",
                    "file": "a good movie.mov",
                },
            },
            {
                "config": {
                    "subdelimiter": "|",
                    "csv_value_templates": [{"field_foo_2": "$csv_value-$file"}],
                    "allow_csv_value_templates_if_field_empty": [],
                    "csv_value_templates_rand_length": 5,
                },
                "row": {
                    "title": "Title 1",
                    "field_foo_1": "",
                    "field_foo_2": "I am a value",
                    "file": "a good movie.mov",
                },
                "control": {
                    "title": "Title 1",
                    "field_foo_1": "",
                    "field_foo_2": "I am a value-a good movie.mov",
                    "file": "a good movie.mov",
                },
            },
            {
                "config": {
                    "subdelimiter": "|",
                    "csv_value_templates": [
                        {
                            "field_foo_1": "$csv_value-$file",
                            "field_foo_2": "$csv_value-$file",
                        }
                    ],
                    "allow_csv_value_templates_if_field_empty": ["field_foo_1"],
                    "csv_value_templates_rand_length": 5,
                },
                "row": {
                    "title": "Title 1",
                    "field_foo_1": "",
                    "field_foo_2": "I am a value",
                    "file": "a good movie.mov",
                },
                "control": {
                    "title": "Title 1",
                    "field_foo_1": "-a good movie.mov",
                    "field_foo_2": "I am a value-a good movie.mov",
                    "file": "a good movie.mov",
                },
            },
            {
                "config": {
                    "subdelimiter": "|",
                    "csv_value_templates": [{"field_foo_2": "$csv_value-$file"}],
                    "allow_csv_value_templates_if_field_empty": [],
                    "csv_value_templates_rand_length": 5,
                },
                "row": {
                    "title": "Title 1",
                    "field_foo_2": "I am a value",
                    "file": "a good movie.mov",
                },
                "control": {
                    "title": "Title 1",
                    "field_foo_2": "I am a value-a good movie.mov",
                    "file": "a good movie.mov",
                },
            },
        ]

        for fixture in fixtures:
            output_row = csv_process.apply_csv_value_templates(
                fixture["config"], "csv_value_templates", fixture["row"]
            )
            assert fixture["control"] == output_row

    def test_fixed_string_templates_in_paged_content(self):
        """Tests $filename_without_extension and $weight templates."""
        fixtures = [
            {
                "config": {
                    "subdelimiter": "|",
                    "csv_value_templates_for_paged_content": [
                        {"field_foo_1": "$filename_without_extension, bar"}
                    ],
                    "allow_csv_value_templates_if_field_empty": [],
                    "csv_value_templates_rand_length": 5,
                },
                "row": {
                    "title": "Title 1",
                    "field_foo_1": "I am foo",
                    "file": "baz.jpg",
                    "field_weight": 1,
                },
                "control": {
                    "title": "Title 1",
                    "field_foo_1": "baz, bar",
                    "file": "baz.jpg",
                    "field_weight": 1,
                },
            },
            {
                "config": {
                    "subdelimiter": "|",
                    "csv_value_templates_for_paged_content": [
                        {"field_foo_2": "pre-$weight"}
                    ],
                    "allow_csv_value_templates_if_field_empty": [],
                    "csv_value_templates_rand_length": 5,
                },
                "row": {
                    "title": "Title 1",
                    "field_foo_2": "I am foo",
                    "file": "foo.jpg",
                    "field_weight": 2,
                },
                "control": {
                    "title": "Title 1",
                    "field_foo_2": "pre-2",
                    "file": "foo.jpg",
                    "field_weight": 2,
                },
            },
        ]

        for fixture in fixtures:
            output_row = csv_process.apply_csv_value_templates(
                fixture["config"],
                "csv_value_templates_for_paged_content",
                fixture["row"],
            )
            assert fixture["control"] == output_row

    def test_alphanumeric_string_template(self):
        fixtures = [
            {
                "config": {
                    "subdelimiter": "|",
                    "csv_value_templates": [
                        {"field_foo_2": "bar -- $random_alphanumeric_string"}
                    ],
                    "allow_csv_value_templates_if_field_empty": [],
                    "csv_value_templates_rand_length": 6,
                },
                "row": {
                    "title": "Title 1",
                    "field_foo_1": "I am foo",
                    "field_foo_2": "ha",
                    "file": "",
                },
            },
            {
                "config": {
                    "subdelimiter": "|",
                    "csv_value_templates": [
                        {"field_foo_2": "bar -- $random_alphanumeric_string"}
                    ],
                    "allow_csv_value_templates_if_field_empty": [],
                    "csv_value_templates_rand_length": 10,
                },
                "row": {
                    "title": "Title 1",
                    "field_foo_1": "I am foo",
                    "field_foo_2": "ha",
                    "file": "",
                },
            },
        ]

        for fixture in fixtures:
            rand_str_length = fixture["config"]["csv_value_templates_rand_length"]
            output_row = csv_process.apply_csv_value_templates(
                fixture["config"], "csv_value_templates", fixture["row"]
            )
            # Sorry for the inscrutible {{{}}} in the regex quantifier...
            assert re.match(
                fr"bar -- [A-Za-z0-9]{{{rand_str_length}}}",
                output_row["field_foo_2"]
            )

    def test_numeric_string_template(self):
        fixtures = [
            {
                "config": {
                    "subdelimiter": "|",
                    "csv_value_templates": [
                        {"field_foo_2": "$random_number_string: xxx"}
                    ],
                    "allow_csv_value_templates_if_field_empty": [],
                    "csv_value_templates_rand_length": 5,
                },
                "row": {
                    "title": "Title 1",
                    "field_foo_1": "I am foo",
                    "field_foo_2": "ha",
                    "file": "",
                },
            },
            {
                "config": {
                    "subdelimiter": "|",
                    "csv_value_templates": [
                        {"field_foo_2": "$random_number_string: xxx"}
                    ],
                    "allow_csv_value_templates_if_field_empty": [],
                    "csv_value_templates_rand_length": 20,
                },
                "row": {
                    "title": "Title 1",
                    "field_foo_1": "I am foo",
                    "field_foo_2": "ha",
                    "file": "",
                },
            },
        ]

        for fixture in fixtures:
            rand_str_length = fixture["config"]["csv_value_templates_rand_length"]
            output_row = csv_process.apply_csv_value_templates(
                fixture["config"], "csv_value_templates", fixture["row"]
            )
            # Sorry about the inscrutible {{{rand_str_length}}} in the regex quantifier...
            assert re.match(
                fr"[A-Za-z0-9]{{{rand_str_length}}}: xxx",
                output_row["field_foo_2"]
            )

    def test_uuid_template(self):
        fixtures = [
            {
                "config": {
                    "subdelimiter": "|",
                    "csv_value_templates": [{"field_foo_3": "yyy:$uuid_string"}],
                    "allow_csv_value_templates_if_field_empty": [],
                    "csv_value_templates_rand_length": 5,
                },
                "row": {
                    "title": "Title 1",
                    "field_foo_1": "I am foo",
                    "field_foo_3": "ha",
                    "file": "",
                },
            },
            {
                "config": {
                    "subdelimiter": "|",
                    "csv_value_templates": [{"field_foo_3": "ggg:$uuid_string"}],
                    "allow_csv_value_templates_if_field_empty": ["field_foo_3"],
                    "csv_value_templates_rand_length": 5,
                },
                "row": {
                    "title": "Title 1",
                    "field_foo_1": "I am foo",
                    "field_foo_3": "",
                    "file": "",
                },
            },
        ]

        for fixture in fixtures:
            output_row = csv_process.apply_csv_value_templates(
                fixture["config"], "csv_value_templates", fixture["row"]
            )
            assert re.match(
                r"^.{3}:[a-f0-9]{8}-?[a-f0-9]{4}-?4[a-f0-9]{3}-?[89ab][a-f0-9]{3}-?[a-f0-9]{12}$",
                output_row["field_foo_3"]
            )


class TestGetPreprocessedFilePath:
    def test_get_preprocessed_file_path_with_extension(self):
        node_csv_record = collections.OrderedDict()
        node_csv_record["id"] = "id_0001"
        node_csv_record["file"] = (
            "https://example.com/somepathinfo/fullsize/test-filename.jpg"
        )
        node_csv_record["title"] = "Test Title"

        ctx = {
            "config": {
                "task": "create",
                "id_field": "id",
                "oembed_providers": [],
                "temp_dir": tempfile.gettempdir(),
            },
            "log": TestReporter()
        }

        path = get_preprocessed_file_path(
            ctx, "file", node_csv_record
        )
        expected_path = os.path.join(
            ctx["config"]["temp_dir"], node_csv_record["id"], "test-filename.jpg"
        )
        assert path == expected_path

    def test_get_preprocessed_file_path_use_node_title_for_remote_filename(self):
        node_csv_record = collections.OrderedDict()
        node_csv_record["id"] = "id_0001"
        node_csv_record["file"] = (
            "https://example.com/somepathinfo/fullsize/test-filename.jpg"
        )
        node_csv_record["title"] = "Test Title"

        config = {
            "task": "create",
            "id_field": "id",
            "oembed_providers": [],
            "temp_dir": tempfile.gettempdir(),
            "field_for_remote_filename": False,
            "use_node_title_for_remote_filename": True,
        }
        ctx = {
            "config": config,
            "log": TestReporter()
        }

        path = utils.get_preprocessed_file_path(
            ctx, "file", node_csv_record
        )
        expected_path = os.path.join(
            ctx["config"]["temp_dir"], node_csv_record["id"], "Test_Title.jpg"
        )
        assert path == expected_path

    def test_get_preprocessed_file_path_use_nid_in_remote_filename(self):
        node_csv_record = collections.OrderedDict()
        node_csv_record["id"] = "id_0001"
        node_csv_record["file"] = (
            "https://example.com/somepathinfo/fullsize/test-filename.jpg"
        )
        node_csv_record["title"] = "Test Title"

        config = {
            "task": "create",
            "id_field": "id",
            "oembed_providers": [],
            "temp_dir": tempfile.gettempdir(),
            "field_for_remote_filename": False,
            "use_nid_in_remote_filename": True,
        }
        ctx = {
            "config": config,
            "log": TestReporter()
        }
        path = utils.get_preprocessed_file_path(
            ctx, "file", node_csv_record, node_id=456
        )
        expected_path = os.path.join(
            ctx["config"]["temp_dir"], node_csv_record["id"], "456.jpg"
        )
        assert path == expected_path

    def test_get_preprocessed_file_path_field_for_remote_filename(self):
        node_csv_record = collections.OrderedDict()
        node_csv_record["id"] = "id_0001"
        node_csv_record["file"] = (
            "https://example.com/somepathinfo/fullsize/test-filename.jpg"
        )
        node_csv_record["title"] = "Test Title"
        node_csv_record["field_description"] = "A description used for testing."

        config = {
            "task": "create",
            "id_field": "id",
            "oembed_providers": [],
            "temp_dir": tempfile.gettempdir(),
            "field_for_remote_filename": False,
            "field_for_remote_filename": "field_description",
        }
        ctx = {
            "config": config,
            "log": TestReporter()
        }

        path = utils.get_preprocessed_file_path(
            ctx, "file", node_csv_record, node_id=456
        )
        expected_path = os.path.join(
            ctx["config"]["temp_dir"],
            node_csv_record["id"],
            "A_description_used_for_testing.jpg",
        )
        assert path == expected_path


class TestDeduplicateFieldValues:
    def test_strings(self):
        fixtures = [
            {
                "input": ["one", "two", "two", "three"],
                "control": ["one", "two", "three"],
            },
            {
                "input": ["one", "two", "two", "three", "three"],
                "control": ["one", "two", "three"],
            },
        ]

        for fixture in fixtures:
            unique_values = deduplicate_field_values(fixture["input"])
            assert fixture["control"] == unique_values

    def test_dictionaries(self):
        fixtures = [
            {
                "input": [{"foo": "bar"}, {"1": 2}, {"1": 2}, {"three": "four"}],
                "control": [{"foo": "bar"}, {"1": 2}, {"three": "four"}],
            },
            {
                "input": [
                    {"foo": "bar", "up": "down"},
                    {"1": 2},
                    {"three": "four"},
                    {"1": 2},
                ],
                "control": [{"foo": "bar", "up": "down"}, {"1": 2}, {"three": "four"}],
            },
            {
                "input": [
                    {"foo": {"up": "down"}},
                    {"1": 2},
                    {"three": "four"},
                    {"1": 2},
                ],
                "control": [{"foo": {"up": "down"}}, {"1": 2}, {"three": "four"}],
            },
            {
                "input": [
                    {
                        "target_type": "node",
                        "target_id": 1000,
                        "target_uuid": "a5f348bc-ee11-4055-bc9c-599b4da65819",
                        "url": "/node/1000",
                    },
                    {
                        "target_id": 1000,
                        "target_type": "node",
                        "url": "/node/1000",
                        "target_uuid": "a5f348bc-ee11-4055-bc9c-599b4da65819",
                    },
                ],
                "control": [
                    {
                        "target_id": 1000,
                        "target_type": "node",
                        "target_uuid": "a5f348bc-ee11-4055-bc9c-599b4da65819",
                        "url": "/node/1000",
                    }
                ],
            },
        ]

        for fixture in fixtures:
            unique_values = deduplicate_field_values(fixture["input"])
            assert fixture["control"] == unique_values


class TestMimeTypeFunctions:
    def test_mimeypes_from_extensions(self):
        config = dict({"input_dir": "."})
        fixtures = [
            {
                "file_path": "tests/assets/mime_type_test/test2.tXt",
                "mime_type": "text/plain",
            },
            {
                "file_path": "tests/assets/mime_type_test/test2.hocR",
                "mime_type": "text/vnd.hocr+html",
            },
            {
                "file_path": "tests/assets/mime_type_test/test.101910",
                "mime_type": None,
            },
            {
                "file_path": "tests/assets/mime_type_test/testtest",
                "mime_type": None,
            },
            {
                "file_path": "tests/assets/mime_type_test/test.jpg",
                "mime_type": "image/jpeg",
            },
            {
                "file_path": "tests/assets/mime_type_test/test.xml",
                "mime_type": "application/xml",
            },
        ]

        for fixture in fixtures:
            mimetype = get_mimetype_from_extension(
                config, fixture["file_path"]
            )
            assert fixture["mime_type"] == mimetype

    def test_mimeypes_from_extensions_lazy(self):
        config = dict({"input_dir": "."})
        fixtures = [
            {
                "file_path": "tests/assets/mime_type_test/test.txt",
                "mime_type": "application/octet-stream",
            },
            {
                "file_path": "tests/assets/mime_type_test/test.hocr",
                "mime_type": "text/vnd.hocr+html",
            },
            {
                "file_path": "tests/assets/mime_type_test/test.101910",
                "mime_type": "application/octet-stream",
            },
        ]

        for fixture in fixtures:
            mimetype = get_mimetype_from_extension(
                config, fixture["file_path"], lazy=True
            )
            assert fixture["mime_type"] == mimetype

    def test_mimeypes_from_extensions_with_configs(self):
        extensions_to_mimetypes = collections.OrderedDict()
        extensions_to_mimetypes["txt"] = "foo/bar"
        extensions_to_mimetypes[".xml"] = "foo/xml"
        config = {"input_dir": ".", "extensions_to_mimetypes": extensions_to_mimetypes}
        fixtures = [
            {
                "file_path": "tests/assets/mime_type_test/test.txt",
                "mime_type": "foo/bar",
            },
            {
                "file_path": "tests/assets/mime_type_test/test.101910",
                "mime_type": None,
            },
            {
                "file_path": "tests/assets/mime_type_test/test.hocr",
                "mime_type": "text/vnd.hocr+html",
            },
            {
                "file_path": "tests/assets/mime_type_test/test.xml",
                "mime_type": "foo/xml",
            },
        ]

        for fixture in fixtures:
            mimetype = get_mimetype_from_extension(
                config, fixture["file_path"]
            )
            assert fixture["mime_type"] == mimetype


class TestFileIsUtf8:
    def test_file_is_utf8(self):
        current_dir = os.path.dirname(os.path.abspath(__file__))
        input_files_dir = os.path.join(current_dir, "../assets", "file_is_utf8_test")
        with os.scandir(input_files_dir) as files_to_test:
            for file_to_test in files_to_test:
                if file_to_test.name.startswith("true_"):
                    is_utf8 = file_is_utf8(
                        os.path.join(input_files_dir, file_to_test)
                    )
                    assert is_utf8 == True

    def test_file_is_not_utf8(self):
        current_dir = os.path.dirname(os.path.abspath(__file__))
        input_files_dir = os.path.join(current_dir, "../assets", "file_is_utf8_test")
        with os.scandir(input_files_dir) as files_to_test:
            for file_to_test in files_to_test:
                if file_to_test.name.startswith("false_"):
                    is_utf8 = file_is_utf8(
                        os.path.join(input_files_dir, file_to_test)
                    )
                    assert is_utf8 == False



class TestPagedContentIgnoreFile:
    def test_full_filenames(self):
        config = {"paged_content_ignore_files": ["Thumbs.db", "foo.bar"]}
        res = paged_content_ignore_file(config, "thumbs.db")
        assert res == True

        res = paged_content_ignore_file(config, "Pagefile-001.tif")
        assert res == False

    def test_extension_is_wildcard(self):
        config = {
            "paged_content_ignore_files": [
                "Thumbs.db",
                "foo.bar",
                "manifest.part.*",
                "cache.*",
            ]
        }
        res = paged_content_ignore_file(config, "manifest.part.xml")
        assert res == True

        res = paged_content_ignore_file(config, "manifest.part")
        assert res == False

        res = paged_content_ignore_file(config, "foo.xml")
        assert res == False

    def test_filename_is_wildcard(self):
        config = {
            "paged_content_ignore_files": [
                "Thumbs.db",
                "foo.bar",
                "manifest.*",
                "cache.*",
                "*.txt",
                "*.cache",
            ]
        }
        res = paged_content_ignore_file(config, "xxx.tXt")
        assert res == True

        res = paged_content_ignore_file(config, "xxx.foo.txt")
        assert res == True

        res = paged_content_ignore_file(config, "xxx.cache")
        assert res == True

        res = paged_content_ignore_file(config, "xxx.fcache")
        assert res == False

        res = paged_content_ignore_file(config, "xxx.xt")
        assert res == False

        res = paged_content_ignore_file(config, "foo.xml")
        assert res == False


def mocked_requests_get(*args, **kwargs):
    # To handle both requests.get(url) and requests.sessions.Session.get(self, url)
    if "url" in kwargs:
        url = kwargs["url"]
    elif args:
        url = args[-1]
    else:
        url = None

    class MockResponse:
        def __init__(self, json_data, status_code):
            self.json_data = json_data
            self.status_code = status_code
            self.elapsed = timedelta(seconds=0.1)

        def json(self):
            return self.json_data

        def text(self):
            return str(self.json_data)

        def raise_for_status(self):
            if self.status_code >= 400:
                raise requests.HTTPError(f"Received status code {self.status_code}")

    if url == "https://example.com/test_file.txt":
        return MockResponse(None, 200)
    elif (
        url
        == "https://example.com/entity/entity_form_display/node.islandora_object.default?_format=json"
    ):
        return MockResponse(
            {
                "type": "islandora_object",
                "name": "Islandora Object",
                "dependencies": {
                    "config": ["field.field.node.islandora_object.field_file"]
                },
            },
            200,
        )
    elif url == "https://example.com/islandora_workbench_integration/version":
        return MockResponse({"integration_module_version": "1.0.0"}, 200)
    elif url == "https://example.com/node/123?_format=json":
        return MockResponse(
            {},
            200,
        )
    else:
        return MockResponse(None, 404)


class TestGeneralTests:

    base_config = {}
    base_config_object = None
    config_file_name = ""

    @pytest.fixture(scope="class")
    def setup_class(self):
        """Sets up a WorkbenchConfig object with a temporary config file for testing and a patch to
        handle calls to verify the 'host' URL."""
        #cls.get_patcher = mock.patch(
        #    "islandora_workbench.config.WorkbenchConfig.requests.sessions.Session.request",
        #    side_effect=mocked_requests_get,
        #)
        #cls.get_patcher.start()

        with tempfile.NamedTemporaryFile(
            mode="w+", delete=False, suffix=".yml"
        ) as temp_file:
            temp_file.write(
                "username: user\npassword: secret\ntask: create\nfield_file: file\nhost: https://example.com\n"
            )
            temp_file.flush()
            config_file_name = temp_file.name
        base_config_object = WorkbenchConfig(
            argparse.Namespace(
                config=config_file_name, check=False, get_csv_template=False
            )
        )

        yield {
            "base_config_object": base_config_object,
            "config_file_name": config_file_name,
        }

        """Stops the patcher and removes the temporary config file."""
        # cls.get_patcher.stop()
        if os.path.exists(config_file_name):
            os.remove(config_file_name)

    @pytest.fixture
    def setup(self, setup_class):
        """Sets up a fresh base config dictionary for each test."""
        self.ctx = dict()
        self.config_file_name = setup_class["config_file_name"]
        self.ctx["config"] = setup_class["base_config_object"].get_config()
        self.ctx["log"] = TestReporter()
        self.ctx["INTEGRATION_MODULE_VERSION"] = "1.0.0"
        self.ctx["response_time_tracker"] = ResponseTimeTracker(self.ctx)

    def test_node_only(self, setup):
        """Tests that create_file returns None if nodes_only is set in config."""
        self.ctx["config"]["nodes_only"] = True
        res = file.create_file(
            self.ctx,
            "/some/filename.txt",
            "field_file",
            {},
            "123",
        )
        assert res is None

    def test_field_field_is_zero_length_string(self, setup):
        """Tests that create_file returns None if the file field is a zero-length string."""
        csv_record = dict()
        csv_record["field_file"] = ""
        res = file.create_file(
            self.ctx,
            "/some/filename.txt",
            "field_file",
            csv_record,
            "123",
        )
        assert res is None

    @mock.patch("islandora_workbench.drupal.file.issue_request", side_effect=mocked_requests_get)
    @mock.patch("islandora_workbench.drupal.file.ping_remote_file", side_effect=mocked_requests_get)
    def test_file_field_remote_404(self, mock_issue_request, mock_ping_remote_file, setup):
        """Tests that create_file returns False if the remote file returns 404."""
        csv_record = dict()
        csv_record["field_file"] = "test_file_missing.txt"
        csv_record["id"] = "123"
        res = file.create_file(
            self.ctx,
            "https://example.com/test_file_missing.txt",
            "field_file",
            csv_record,
            "123",
        )
        assert res is False

    def test_file_field_isabs_not_exist(self, setup):
        """Tests that create_file returns False if the file does not exist with absolute filename."""
        csv_record = dict()
        csv_record["field_file"] = "/some/nonexistent/filename.txt"
        csv_record["id"] = "123"
        res = file.create_file(
            self.ctx,
            "/some/nonexistent/filename.txt",
            "field_file",
            csv_record,
            "123",
        )
        assert res is False

    def test_file_field_file_not_exists(self, setup):
        """Tests that create_file returns False if the file does not exist with relative filename."""
        csv_record = dict()
        csv_record["field_file"] = "relative/nonexistent/filename.txt"
        csv_record["id"] = "123"
        res = file.create_file(
            self.ctx,
            "relative/nonexistent/filename.txt",
            "field_file",
            csv_record,
            "123",
        )
        assert res is False

    def test_set_media_type_defined(self, setup):
        """Tests that set_media_type returns the media_type defined in config."""
        csv_record = dict()
        csv_record["id"] = "123"
        self.ctx["config"]["media_type"] = "json"
        res = utils.set_media_type(
            self.ctx,
            self.config_file_name,
            "field_file",
            csv_record,
        )
        assert res == "json"

    def test_set_media_type_undefined(self, setup):
        """Tests that set_media_type returns 'file' if media_type is not defined in config."""
        csv_record = dict()
        res = utils.set_media_type(
            self.ctx,
            self.config_file_name,
            "field_file",
            csv_record,
        )
        assert res == "file"

    def test_get_file_hash(self, setup):
        """Tests that get_file_hash_from_local works for various hash types."""
        expected_hashes = {
            "md5": "a63affe75ea11c2a0380b0939201eed8",
            "sha1": "ccdaf7c53048f7a5f92750df299d72f7441e7b90",
            "sha256": "754785199b6753d45a212877e065fc648ccfcbdb88117655962c8d2365f2075c",
        }
        test_file_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "../assets",
            "user-role-permissions.txt",
        )
        for hash_type, expected_hash in expected_hashes.items():
            file_hash = get_file_hash_from_local(test_file_path, hash_type)
            assert expected_hash == file_hash

        with pytest.raises(ValueError):
            get_file_hash_from_local(test_file_path, "sha512")


    def test_get_config(self, setup):
        """Tests that the override loop in get_config works for things previously checked individually."""
        config_file_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "../assets",
            "config_test",
            "test_complex_override.yml",
        )
        args = argparse.Namespace(
            config=config_file_path,
            check=False,
            get_csv_template=False,
        )
        config_object = WorkbenchConfig(args)
        config = config_object.get_config()
        expected_config = {
            "username": "test_user",
            "password": "test_password",
            "host": "https://example.com",
            "preprocessors": [
                {
                    "field_abstract": "/some/path/to/abstract_script.py",
                },
                {
                    "field_notes": "/some/path/to/notes_script.py",
                },
            ],
            "csv_id_to_node_id_map_allowed_hosts": ["test.instance.url"],
            "csv_id_to_node_id_map_dir": "/some/path/test",
            "csv_id_to_node_id_map_filename": "allowed_hosts.db",
            "csv_id_to_node_id_map_path": "/some/path/test/allowed_hosts.db",
            "path_to_python": "/some/path/bin/python3",
            "page_files_source_dir_field": "pages_directory",
            "paged_content_page_content_type": "some_paged_content_type",
        }
        for key, value in expected_config.items():
            if isinstance(value, dict):
                assert value == config[key]
            else:
                assert value == config[key]

    def test_get_config_no_paged_content_type(self, setup):
        """Tests that the paged_content_page_content_type defaults to 'islandora_object' if not set in config."""
        config_file_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "../assets",
            "config_test",
            "test_minimal_config.yml",
        )
        args = argparse.Namespace(
            config=config_file_path,
            check=False,
            get_csv_template=False,
        )
        config_object = WorkbenchConfig(args)
        config = config_object.get_config()
        assert config["paged_content_page_content_type"] == "islandora_object"

    # --- New tests replacing the removed WorkbenchConfig-level tests
    # (test_init_validate_valid / test_init_validate_invalid_content_type),
    # which tested behavior that no longer lives in WorkbenchConfig.__init__().
    # That behavior is actually two separate things, tested separately here:
    # ping_content_type()'s own URL-construction/status-code behavior, and
    # get_entity_fields()'s reaction (sys.exit) when ping_content_type()
    # reports a 404. Split this way because get_entity_fields()'s error path
    # short-circuits before ever building/fetching the actual field-config
    # response, so testing that path doesn't require mocking a realistic
    # field-JSON payload at all -- only the success path would, and that's
    # not what the original two removed tests were actually checking (their
    # own assertions matched ping_content_type()'s URL exactly, not
    # get_entity_fields()'s separate field-fetching call).

    @mock.patch("islandora_workbench.drupal.node.issue_request")
    def test_ping_content_type_valid(self, mock_issue_request, setup):
        """Tests that ping_content_type() returns 200 and requests the
        correct URL for a content type that exists.
        """
        fake_response = mock.Mock()
        fake_response.status_code = 200
        mock_issue_request.return_value = fake_response

        result = node.ping_content_type(self.ctx)

        assert result == 200
        expected_url = (
            f"{self.ctx['config']['host']}/entity/entity_form_display/"
            f"node.{self.ctx['config']['content_type']}.default?_format=json"
        )
        mock_issue_request.assert_called_with(self.ctx, "GET", expected_url)

    @mock.patch("islandora_workbench.drupal.node.issue_request")
    def test_ping_content_type_invalid(self, mock_issue_request, setup):
        """Tests that ping_content_type() returns 404 for a content type
        that doesn't exist. ping_content_type() itself does not raise
        SystemExit -- that's get_entity_fields()'s responsibility, tested
        separately below.
        """
        fake_response = mock.Mock()
        fake_response.status_code = 404
        mock_issue_request.return_value = fake_response

        result = node.ping_content_type(self.ctx)

        assert result == 404

    @mock.patch("islandora_workbench.drupal.node.ping_content_type")
    def test_get_entity_fields_invalid_content_type(self, mock_ping_content_type, setup):
        """Tests that get_entity_fields() exits with the correct error
        message when ping_content_type() reports the configured content
        type doesn't exist (404). Mocks ping_content_type() directly
        rather than issue_request, since that's the specific collaborator
        get_entity_fields() reacts to -- this test is only about that
        reaction, not about ping_content_type()'s own correctness (covered
        by the two tests above).
        """
        mock_ping_content_type.return_value = 404
        self.ctx["config"]["content_type"] = "invalid_content_type"

        with pytest.raises(WorkbenchException) as exit_return:
            client.get_entity_fields(
                self.ctx, "node", "invalid_content_type"
            )

            expected_message = (
                "Error: Content type 'invalid_content_type' does not exist on "
                f"{self.ctx['config']['host']}."
            )
            assert exit_return.code == 1
            assert str(exit_return.value) == expected_message


class TestExpandUserInUtils:
    def test_check_file_exists_expands_tilde(self):
        with mock.patch(
            "islandora_workbench.utils.os.path.isfile", return_value=True
        ) as mock_isfile:
            check_file_exists({}, "~/test_file.txt")
        called_path = mock_isfile.call_args[0][0]
        assert called_path.startswith("~") is False
        assert called_path == os.path.expanduser("~/test_file.txt")


class TestDownloadFileFromDrupal:

    @mock.patch("islandora_workbench.drupal.file.issue_request")
    @mock.patch(
        "islandora_workbench.drupal.file.find_file_url_in_media",
        return_value="https://example.com/system/files/2026-10/file.jpg",
    )
    @mock.patch("islandora_workbench.drupal.file.resolve_media_use_term_id", return_value="17")
    @mock.patch("islandora_workbench.drupal.file.get_media_list", return_value=[{}])
    def test_download_sends_user_agent(
        self,
        mock_get_media_list,
        mock_resolve_media_use_term_id,
        mock_find_file_url_in_media,
        mock_issue_request,
    ):
        export_dir = tempfile.mkdtemp()
        ctx = {
            "log": TestReporter(),
            "config": {
                "export_file_directory": export_dir,
                "secure_ssl_only": True,
                "user_agent": "Islandora Workbench",
            }
        }

        """Sites that allow Workbench by its User-Agent must see the
        configured user_agent on file downloads, as on every other request.
        """
        fake_response = mock.Mock()
        fake_response.status_code = 200
        fake_response.content = b"file content"
        mock_issue_request.return_value = fake_response

        result = file.download_file_from_drupal(ctx, "1")

        expected_result = os.path.join(export_dir, "file.jpg")
        try:
            assert result == expected_result
            assert mock_issue_request.call_args.kwargs["headers"] == {"User-Agent": "Islandora Workbench"}
        finally:
            for filename in os.listdir(export_dir):
                os.remove(os.path.join(export_dir, filename))
            os.rmdir(export_dir)


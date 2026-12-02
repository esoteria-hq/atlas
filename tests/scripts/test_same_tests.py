"""Splitting a test file loses no test: a test that moved files is the same test, and one lost or
added on the way is named."""

import same_tests


def test_a_test_that_moved_to_another_file_is_the_same_test() -> None:
    before = ["tests/api/test_a.py::test_one[x]", "tests/api/test_a.py::test_two"]
    after = ["tests/api/test_a_x.py::test_one[x]", "tests/api/test_a_y.py::test_two"]

    assert same_tests.difference(before, after) == ([], [])


def test_a_test_lost_or_added_on_the_way_is_named() -> None:
    before = ["tests/test_a.py::test_one[x]", "tests/test_a.py::test_one[y]"]
    after = ["tests/test_b.py::test_one[x]", "tests/test_b.py::test_three"]

    assert same_tests.difference(before, after) == (["test_one[y]"], ["test_three"])


def test_a_test_collected_twice_where_it_was_once_is_new() -> None:
    before = ["tests/test_a.py::test_one"]
    after = ["tests/test_b.py::test_one", "tests/test_c.py::test_one"]

    assert same_tests.difference(before, after) == ([], ["test_one"])


def test_lines_that_name_no_test_are_not_counted() -> None:
    before = ["tests/test_a.py::test_one", "", "15975 tests collected in 20.1s"]

    assert same_tests.names(before) == {"test_one": 1}

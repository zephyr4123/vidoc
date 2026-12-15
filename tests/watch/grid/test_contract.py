from vidoc.watch.grid.contract import minute_file, second_file


def test_second_sheet_name_shows_its_minute_sheet_and_second() -> None:
    assert minute_file(1) == "m0001.jpg"
    assert second_file(74) == "m0001-s14.jpg"  # 主图 m0001 里的 1:14
    assert second_file(5) == "m0000-s05.jpg"
    assert second_file(3725) == "m0062-s05.jpg"  # 1:02:05

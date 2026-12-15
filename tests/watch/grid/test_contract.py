from vidoc.watch.grid.contract import extra_file, main_file


def test_main_sheets_are_named_by_minute_and_page() -> None:
    assert main_file(0, page=1) == "main/m0000-p1.jpg"
    assert main_file(1, page=2) == "main/m0001-p2.jpg"  # 第 1 分钟主线图的第 2 张


def test_extra_sheets_live_in_their_minute_folder_named_by_second() -> None:
    assert extra_file(5) == "extra/m0000/s05.jpg"
    assert extra_file(74) == "extra/m0001/s14.jpg"  # 1:14
    assert extra_file(3725) == "extra/m0062/s05.jpg"  # 1:02:05

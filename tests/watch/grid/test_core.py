import pytest

from vidoc.watch.grid.core import Limits, fit, positions, tokens

LIMITS = Limits(max_edge=1568, max_pixels=1_150_000)


@pytest.mark.parametrize("aspect", [16 / 9, 9 / 16, 1.0, 21 / 9 / 2])
def test_a_minute_of_sixty_cells_fits_one_image(aspect: float) -> None:
    layout = fit(60, aspect, LIMITS)
    assert layout.cols * layout.rows >= 60
    assert layout.width <= LIMITS.max_edge
    assert layout.height <= LIMITS.max_edge
    assert layout.width * layout.height <= LIMITS.max_pixels
    assert abs(layout.cell_h / layout.cell_w - aspect) < 0.05


def test_portrait_minute_grid_is_not_needlessly_small() -> None:
    layout = fit(60, 16 / 9, LIMITS)
    # 面积上限下，60 格竖屏每格约 100 像素宽；明显更小说明排版浪费了面积
    assert layout.cell_w >= 95


def test_cell_size_can_be_capped_to_match_the_main_grid() -> None:
    main = fit(60, 16 / 9, LIMITS)
    small = fit(3, 16 / 9, LIMITS, max_cell_w=main.cell_w)
    assert small.cell_w == main.cell_w
    assert small.cols * small.rows >= 3
    assert small.width * small.height < main.width * main.height


def test_many_cells_shrink_instead_of_overflowing() -> None:
    layout = fit(119, 9 / 16, LIMITS, max_cell_w=200)
    assert layout.cols * layout.rows >= 119
    assert layout.width * layout.height <= LIMITS.max_pixels


def test_positions_are_row_major_and_do_not_overlap() -> None:
    layout = fit(7, 1.0, LIMITS, max_cell_w=100)
    pos = positions(layout, 7)
    assert pos[0] == (0, 0)
    assert len(set(pos)) == 7
    assert all(0 <= x < layout.width and 0 <= y < layout.height for x, y in pos)
    assert pos[1][1] == 0 or layout.cols == 1


def test_tokens_follow_pixel_area() -> None:
    assert tokens(750, 1) == 1
    assert tokens(1000, 1000) == 1334


def test_invalid_counts_are_rejected() -> None:
    with pytest.raises(ValueError):
        fit(0, 1.0, LIMITS)


@pytest.mark.parametrize("aspect", [16 / 9, 9 / 16])
def test_label_strip_sits_above_the_picture_without_squashing_it(aspect: float) -> None:
    layout = fit(60, aspect, LIMITS, label_h=16)
    assert layout.label_h == 16
    assert layout.cell_h == layout.image_h + 16
    assert abs(layout.image_h / layout.cell_w - aspect) < 0.05
    assert layout.height <= LIMITS.max_edge
    assert layout.width * layout.height <= LIMITS.max_pixels

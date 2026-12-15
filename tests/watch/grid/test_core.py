import math

import pytest

from vidoc.watch.grid.core import Limits, fit, paginate, positions, tokens

LIMITS = Limits(max_edge=1568, max_pixels=1_150_000)


@pytest.mark.parametrize("aspect", [16 / 9, 9 / 16, 1.0, 21 / 9 / 2])
def test_sixty_cells_shrink_into_one_image(aspect: float) -> None:
    layout = fit(60, aspect, LIMITS)
    assert layout.cols * layout.rows >= 60
    assert layout.width <= LIMITS.max_edge
    assert layout.height <= LIMITS.max_edge
    assert layout.width * layout.height <= LIMITS.max_pixels
    assert abs(layout.cell_h / layout.cell_w - aspect) < 0.05


def test_shrunk_portrait_cells_are_not_needlessly_small() -> None:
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


@pytest.mark.parametrize("aspect", [16 / 9, 9 / 16, 1.0])
def test_a_minute_at_fixed_cell_width_spreads_over_the_fewest_pages(aspect: float) -> None:
    per, layout = paginate(60, aspect, LIMITS, cell_w=200, label_h=17)
    assert layout.cell_w == 200
    assert layout.cols * layout.rows >= per
    assert layout.width <= LIMITS.max_edge and layout.height <= LIMITS.max_edge
    assert layout.width * layout.height <= LIMITS.max_pixels
    pages = math.ceil(60 / per)
    assert per == math.ceil(60 / pages), "每页格数应当平均，最后一页不只剩零头"
    if pages > 1:
        fewer = fit(math.ceil(60 / (pages - 1)), aspect, LIMITS, 200, 17)
        assert fewer.cell_w < 200, "少一页就放不下，说明页数已经最少"


def test_portrait_minute_at_200px_needs_several_pages() -> None:
    per, _ = paginate(60, 16 / 9, LIMITS, cell_w=200, label_h=17)
    assert 1 < -(-60 // per) <= 5


def test_few_cells_stay_on_one_page() -> None:
    per, layout = paginate(3, 16 / 9, LIMITS, cell_w=200, label_h=17)
    assert per == 3 and layout.cell_w == 200


def test_cell_wider_than_one_image_allows_shrinks_to_fit() -> None:
    """极端瘦长的画面，一格 200 宽就超出长边上限：退到单格能放下的最大宽度，而不是报错。"""
    per, layout = paginate(10, 12.0, LIMITS, cell_w=200, label_h=17)
    assert 1 <= per < 10
    assert layout.height <= LIMITS.max_edge
    assert layout.width * layout.height <= LIMITS.max_pixels
    assert layout.cell_w == fit(1, 12.0, LIMITS, label_h=17).cell_w

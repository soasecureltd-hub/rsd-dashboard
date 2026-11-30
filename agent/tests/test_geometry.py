from agent.geometry import anchor, point_in_polygon, side_of_line

SQUARE = [(0.2, 0.2), (0.6, 0.2), (0.6, 0.6), (0.2, 0.6)]
L_SHAPE = [(0, 0), (1, 0), (1, 0.3), (0.3, 0.3), (0.3, 1), (0, 1)]


def test_anchor_is_bottom_centre_normalised():
    assert anchor((100, 200, 300, 600), (1000, 800)) == (0.2, 0.75)


def test_point_in_square():
    assert point_in_polygon((0.4, 0.4), SQUARE)
    assert not point_in_polygon((0.7, 0.4), SQUARE)


def test_point_in_concave_l_shape():
    assert point_in_polygon((0.1, 0.9), L_SHAPE)
    assert not point_in_polygon((0.8, 0.8), L_SHAPE)   # the notch


def test_point_on_edge_does_not_crash():
    assert point_in_polygon((0.2, 0.4), SQUARE) in (True, False)


def test_side_of_line_sign():
    a, b = (0.5, 0.0), (0.5, 1.0)          # vertical line drawn downwards
    assert side_of_line((0.4, 0.5), a, b) * side_of_line((0.6, 0.5), a, b) < 0

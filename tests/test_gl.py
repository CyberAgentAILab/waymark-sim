# SPDX-License-Identifier: Apache-2.0
"""GL bootstrap logic that needs no GL context, so CI runs it."""

import pytest

from waymark_sim.render._gl import _first_working_device


@pytest.mark.parametrize(
    ("working", "expected"),
    [
        ([True, True], 0),  # the usual host: pyrender's device 0
        ([False, True], 1),  # WSL2: /dev/dri/card0 refused, the D3D12 device works
    ],
)
def test_first_working_device_stops_at_the_first_that_renders(working, expected):
    tried = []

    def try_device(index):
        tried.append(index)
        if not working[index]:
            raise AssertionError(f"device {index} failed")

    assert _first_working_device(len(working), try_device) == expected
    assert tried == list(range(expected + 1))


def test_first_working_device_reports_every_failure():
    def try_device(index):
        raise AssertionError(f"boom {index}")

    with pytest.raises(RuntimeError, match=r"device 0: .*boom 0.*; device 1: .*boom 1"):
        _first_working_device(2, try_device)


def test_no_devices_is_a_clear_error():
    with pytest.raises(RuntimeError, match="EGL reports no devices"):
        _first_working_device(0, lambda index: None)

#!/usr/bin/env python3
"""
The cases for `_utc_stamp.py` - the one spelling of "this moment" the writers share.

WHAT IS PINNED, and why each one is here rather than trusted:

- **The spelling, at a known instant.** The expected text is a literal, so a
  helper that formatted local time, dropped the `Z`, or used a space for the `T`
  each fails.
- **Zero is a moment, not "now".** `epoch=0` is the guard against `epoch or now`.
- **No epoch means the clock**, within a small tolerance of a reading beside it
  (a wall clock may step between two readings, so the stamp is not bracketed).
- **The same text the writers wrote before they shared one**, checked against the
  two idioms they used (gmtime and the aware datetime) at the same instant.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import calendar
import datetime
import re
import sys
import time

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _utc_stamp as M                             # noqa: E402

CLOCK_TOLERANCE = 5     # seconds between the stamp and the reading beside it


def _bracketed_stamp():
    """`(low, stamp, high)`: a no-epoch stamp between two readings of the clock it reads."""
    # Both bounds come from the argument-less gmtime() the helper reads, not from
    # time.time(): the two clocks can sit on either side of a second boundary.
    low = calendar.timegm(time.gmtime())
    got = M.utc_stamp()
    high = calendar.timegm(time.gmtime())
    return low, got, high


def _cases(check):
    check("us1 a fixed epoch gives the plan's one UTC spelling, read off a "
          "literal: %r" % (M.utc_stamp(1700000000),),
          M.utc_stamp(1700000000) == "2023-11-14T22:13:20Z")

    check("us2 epoch zero is the Unix epoch and not 'now' - the guard against "
          "`epoch or time.time()`, whose falsy zero would read the clock: %r"
          % (M.utc_stamp(0),),
          M.utc_stamp(0) == "1970-01-01T00:00:00Z")

    # A wall clock can step between two readings, so the stamp is held to a
    # reading beside it with a tolerance, in both directions, not bracketed.
    got = M.utc_stamp()
    beside = time.time()
    shaped = re.match(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$", got) is not None
    offset = (calendar.timegm(time.strptime(got, M.STAMP_FORMAT)) - beside
              if shaped else None)
    check("us3 no epoch reads the clock: the stamp has the shape and lies within "
          "%ds either side of a reading taken beside it: %r (%s s off)"
          % (CLOCK_TOLERANCE, got, offset),
          shaped and -CLOCK_TOLERANCE <= offset <= CLOCK_TOLERANCE)

    # time.time() one second ahead of the argument-less gmtime(), as across a
    # second boundary: the bounds must follow gmtime().
    instant = 1700000000
    real_time = time.time
    real_gmtime = time.gmtime
    time.gmtime = lambda *args: real_gmtime(*(args or (instant,)))
    time.time = lambda: float(instant + 1)
    try:
        low, stubbed, high = _bracketed_stamp()
        wall_clock_bound = int(time.time())
    finally:
        time.time = real_time
        time.gmtime = real_gmtime
    check("us6 a clock one second ahead of the one the helper reads cannot fail "
          "the bracket: low %r, stamp %r, high %r" % (low, stubbed, high),
          low == high == instant and stubbed == "2023-11-14T22:13:20Z"
          and M.utc_stamp(low) <= stubbed <= M.utc_stamp(high))
    check("us6b the fixture tells the clocks apart: a bound read from time.time() "
          "would be %r, past the stamp" % (wall_clock_bound,),
          wall_clock_bound == instant + 1
          and M.utc_stamp(wall_clock_bound) > stubbed)

    instant = 1234567890
    aware = (datetime.datetime.fromtimestamp(instant, datetime.timezone.utc)
             .strftime("%Y-%m-%dT%H:%M:%SZ"))
    check("us4 the same text the datetime idiom wrote before the writers shared "
          "one, so moving to this helper changes no stamp already on disk: %r"
          % (aware,),
          M.utc_stamp(instant) == aware == "2009-02-13T23:31:30Z")

    seen = []
    real_gmtime = time.gmtime

    def spy(*args):
        seen.append(args)
        return real_gmtime(0)

    time.gmtime = spy
    try:
        none_stamp = M.utc_stamp()
        pinned_stamp = M.utc_stamp(1700000000)
    finally:
        time.gmtime = real_gmtime
    check("us5 no epoch asks the clock with an argument-less time.gmtime(), the "
          "seam a test pins a child's clock through, and an epoch is passed "
          "through: %r" % (seen,),
          seen == [(), (1700000000,)]
          and none_stamp == pinned_stamp == "1970-01-01T00:00:00Z")


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__utc_stamp.py --selftest\n")
    raise SystemExit(2)

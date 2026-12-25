"""eBay Dropshipping Tracking Guard.

Validate supplier tracking numbers before uploading them to eBay, catch
Excel-damaged / placeholder / duplicate numbers, check handling deadlines,
project the valid-tracking rate against the 95% Top Rated threshold, and
build the eBay bulk tracking-upload CSV locally.  Python 3 standard
library only.
"""

__version__ = "1.0.0"

"""Business rules shared by the API and the background mail sender."""

from __future__ import annotations

from datetime import timedelta

# Orders can be cancelled for a full refund until this long before their
# earliest event.
CANCEL_WINDOW = timedelta(hours=24)

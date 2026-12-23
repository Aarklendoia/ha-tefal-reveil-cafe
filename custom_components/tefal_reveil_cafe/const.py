"""Constants for the Tefal Réveil Café integration."""

from datetime import timedelta

DOMAIN = "tefal_reveil_cafe"
POLL_INTERVAL = timedelta(seconds=60)
DESCALING_AFTER_CYCLES = 40  # Default threshold of the original app.
MAX_CLOCK_DRIFT_SECONDS = 120  # The original app resyncs on any minute gap.

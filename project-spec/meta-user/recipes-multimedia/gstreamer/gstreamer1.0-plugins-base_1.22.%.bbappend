
# Force-enable ALSA plugin support in GStreamer Base Plugins
PACKAGECONFIG:append = " alsa"

# Optional — make absolutely sure Meson is told explicitly
EXTRA_OEMESON += " -Dalsa=enabled "

# Bit-perfect playback: the audio sink plays out its
# ringbuffer before a caps change instead of dropping it (gmrender switching
# from a 44.1 kHz track to a 96 kHz one lost the first track's last ~25 ms),
# and keeps the first sample of a FLAC stream (a rounding error clipped it).
FILESEXTRAPATHS:prepend := "${THISDIR}/files:"
SRC_URI:append = " file://0001-audiobasesink-keep-every-sample.patch \
                   file://0002-audiobasesink-hold-the-clock-during-a-format-change.patch"
